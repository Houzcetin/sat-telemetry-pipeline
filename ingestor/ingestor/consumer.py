import contextlib
import logging

import pika
import psycopg
from pika.adapters.blocking_connection import BlockingChannel
from pika.spec import Basic, BasicProperties

from ingestor.config import Settings
from ingestor.db import insert_packet
from ingestor.processing import InvalidMessage, parse_message

logger = logging.getLogger(__name__)

SUMMARY_INTERVAL = 100


class DatabaseUnavailable(Exception):
    """Raised from the consumer callback when PostgreSQL cannot be reached."""


class TelemetryConsumer:
    """Consumes telemetry packets from RabbitMQ and writes them to TimescaleDB."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._connection: pika.BlockingConnection | None = None
        self._channel: BlockingChannel | None = None
        self._db_conn: psycopg.Connection | None = None

        self._inserted = 0
        self._duplicates = 0
        self._dead_lettered = 0

    def setup_topology(self, channel: BlockingChannel) -> None:
        """Declare exchanges, dead-letter queue, ingest queue, bindings, and QoS."""
        # Main durable topic exchange matching the simulator publisher.
        channel.exchange_declare(
            exchange=self._settings.rabbitmq_exchange,
            exchange_type="topic",
            durable=True,
        )

        # Fanout dead-letter exchange routes every rejected message straight into the DLQ.
        channel.exchange_declare(
            exchange=self._settings.dead_letter_exchange,
            exchange_type="fanout",
            durable=True,
        )
        channel.queue_declare(
            queue=self._settings.dead_letter_queue,
            durable=True,
        )
        channel.queue_bind(
            queue=self._settings.dead_letter_queue,
            exchange=self._settings.dead_letter_exchange,
            routing_key="",
        )

        # Ingest queue dead-letters rejected messages (basic_nack with requeue=False)
        # to telemetry.dlx so malformed payloads do not block healthy telemetry.
        channel.queue_declare(
            queue=self._settings.ingest_queue,
            durable=True,
            arguments={"x-dead-letter-exchange": self._settings.dead_letter_exchange},
        )
        channel.queue_bind(
            queue=self._settings.ingest_queue,
            exchange=self._settings.rabbitmq_exchange,
            routing_key="telemetry.#",
        )

        channel.basic_qos(prefetch_count=self._settings.prefetch_count)

    def connect(self) -> None:
        """Open a RabbitMQ connection, create a channel, and declare the topology."""
        credentials = pika.PlainCredentials(
            self._settings.rabbitmq_user,
            self._settings.rabbitmq_password,
        )
        params = pika.ConnectionParameters(
            host=self._settings.rabbitmq_host,
            port=self._settings.rabbitmq_port,
            credentials=credentials,
            heartbeat=30,
            blocked_connection_timeout=30,
        )
        self._connection = pika.BlockingConnection(params)
        self._channel = self._connection.channel()
        self.setup_topology(self._channel)

        logger.info(
            "Connected to RabbitMQ",
            extra={
                "fields": {
                    "host": self._settings.rabbitmq_host,
                    "port": self._settings.rabbitmq_port,
                    "queue": self._settings.ingest_queue,
                    "dead_letter_queue": self._settings.dead_letter_queue,
                    "prefetch_count": self._settings.prefetch_count,
                }
            },
        )

    def consume(self, db_conn: psycopg.Connection) -> None:
        """Start blocking consumption using db_conn for packet persistence."""
        if self._channel is None or self._channel.is_closed:
            raise pika.exceptions.AMQPChannelError("RabbitMQ channel is not open")

        self._db_conn = db_conn
        self._channel.basic_consume(
            queue=self._settings.ingest_queue,
            on_message_callback=self._on_message,
            auto_ack=False,
        )
        self._channel.start_consuming()

    def _on_message(
        self,
        channel: BlockingChannel,
        method: Basic.Deliver,
        _properties: BasicProperties,
        body: bytes,
    ) -> None:
        delivery_tag = method.delivery_tag

        try:
            packet = parse_message(body)
        except InvalidMessage as exc:
            logger.warning(
                "Rejecting invalid telemetry message to dead-letter queue",
                extra={
                    "fields": {
                        "reason": str(exc),
                        "routing_key": method.routing_key,
                        "delivery_tag": delivery_tag,
                    }
                },
            )
            # Nack with requeue=False sends the message to telemetry.dead via the DLX;
            # requeuing a poison message would cause it to fail and loop forever.
            channel.basic_nack(delivery_tag=delivery_tag, requeue=False)
            self._dead_lettered += 1
            self._maybe_log_summary()
            return

        if self._db_conn is None:
            raise RuntimeError("Database connection is not initialized")
        try:
            inserted = insert_packet(self._db_conn, packet)
        except (psycopg.OperationalError, psycopg.InterfaceError) as exc:
            logger.error(
                "Database unavailable while inserting telemetry packet",
                extra={
                    "fields": {
                        "satellite_id": packet.satellite_id,
                        "sequence": packet.sequence,
                        "error": f"{type(exc).__name__}: {exc}",
                    }
                },
            )
            # Do NOT ack: raising out of the callback lets the outer supervision loop
            # close the channel/connection, and RabbitMQ automatically requeues any
            # unacked messages so no telemetry is lost during a database outage.
            raise DatabaseUnavailable(f"{type(exc).__name__}: {exc}") from exc
        except psycopg.Error as exc:
            # Any other DB error (e.g. DataError) is caused by this specific message, not by
            # the database being down. Retrying would fail the same way, crash the ingestor
            # and loop forever, so treat it like a poison message and dead-letter it.
            logger.error(
                "Database rejected telemetry packet; dead-lettering",
                extra={
                    "fields": {
                        "satellite_id": packet.satellite_id,
                        "sequence": packet.sequence,
                        "error": f"{type(exc).__name__}: {exc}",
                    }
                },
            )
            channel.basic_nack(delivery_tag=delivery_tag, requeue=False)
            self._dead_lettered += 1
            self._maybe_log_summary()
            return

        # At-least-once delivery: ack only after the PostgreSQL transaction commits.
        # If we crash between commit and ack, RabbitMQ redelivers the message and the
        # UNIQUE (satellite_id, time, sequence) constraint turns the duplicate into a no-op.
        channel.basic_ack(delivery_tag=delivery_tag)

        if inserted:
            self._inserted += 1
        else:
            self._duplicates += 1

        self._maybe_log_summary()

    def _maybe_log_summary(self) -> None:
        total = self._inserted + self._duplicates + self._dead_lettered
        if total % SUMMARY_INTERVAL == 0:
            logger.info(
                "Ingestor summary",
                extra={
                    "fields": {
                        "processed": total,
                        "inserted": self._inserted,
                        "duplicates": self._duplicates,
                        "dead_lettered": self._dead_lettered,
                    }
                },
            )

    def stop(self) -> None:
        """Ask the blocking consumer loop to stop cleanly (safe from a signal handler)."""
        connection = self._connection
        if connection is None or not connection.is_open:
            return
        with contextlib.suppress(pika.exceptions.AMQPError, OSError):
            connection.add_callback_threadsafe(self._stop_channel)

    def _stop_channel(self) -> None:
        if self._channel is not None and self._channel.is_open:
            with contextlib.suppress(pika.exceptions.AMQPError, OSError):
                self._channel.stop_consuming()

    def close(self) -> None:
        """Close the RabbitMQ connection cleanly if it is open."""
        connection = self._connection
        self._connection = None
        self._channel = None
        if connection is not None and connection.is_open:
            with contextlib.suppress(pika.exceptions.AMQPError, OSError):
                connection.close()
