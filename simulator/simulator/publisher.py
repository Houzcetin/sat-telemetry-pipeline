import contextlib
import logging
import threading
import time

import pika
from pika.adapters.blocking_connection import BlockingChannel

from sat_schema.telemetry import TelemetryPacket, routing_key
from simulator.config import Settings

logger = logging.getLogger(__name__)

DEBUG_QUEUE_NAME = "telemetry.debug"
DEBUG_QUEUE_MAX_LENGTH = 1000
INITIAL_BACKOFF_S = 1.0
MAX_BACKOFF_S = 30.0


class TelemetryPublisher:
    """Publishes JSON telemetry packets to a RabbitMQ topic exchange with reconnection."""

    def __init__(self, settings: Settings, max_backoff_s: float = MAX_BACKOFF_S) -> None:
        self._settings = settings
        self._max_backoff_s = max_backoff_s
        self._connection: pika.BlockingConnection | None = None
        self._channel: BlockingChannel | None = None

    def connect(self) -> None:
        """Open a RabbitMQ connection and declare the exchange and optional debug queue."""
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

        # A topic exchange lets downstream consumers bind selectively by routing key
        # pattern (e.g., "telemetry.sat-1" for one satellite or "telemetry.#" for all)
        # without any changes to the publisher.
        self._channel.exchange_declare(
            exchange=self._settings.rabbitmq_exchange,
            exchange_type="topic",
            durable=True,
        )

        if self._settings.sim_debug_queue:
            # Phase 1 only: bind a bounded debug queue so messages are visible in the
            # RabbitMQ Management UI before the Phase 2 ingestor consumer exists.
            # x-max-length drops the oldest messages once 1000 accumulate so an
            # unconsumed debug queue cannot grow without bound.
            self._channel.queue_declare(
                queue=DEBUG_QUEUE_NAME,
                durable=True,
                arguments={"x-max-length": DEBUG_QUEUE_MAX_LENGTH},
            )
            self._channel.queue_bind(
                queue=DEBUG_QUEUE_NAME,
                exchange=self._settings.rabbitmq_exchange,
                routing_key="telemetry.#",
            )

        logger.info(
            "Connected to RabbitMQ",
            extra={
                "fields": {
                    "host": self._settings.rabbitmq_host,
                    "port": self._settings.rabbitmq_port,
                    "exchange": self._settings.rabbitmq_exchange,
                    "debug_queue": self._settings.sim_debug_queue,
                }
            },
        )

    def connect_with_backoff(self, stop_event: threading.Event | None = None) -> None:
        """Connect to RabbitMQ, retrying with exponential backoff (1s, 2s, 4s... max 30s).

        Exponential backoff prevents tight retry loops from hammering the broker during
        startup or restarts while still recovering quickly once RabbitMQ comes back.
        """
        delay_s = INITIAL_BACKOFF_S
        attempt = 0

        while True:
            if stop_event is not None and stop_event.is_set():
                return
            attempt += 1
            try:
                self.connect()
                return
            except (pika.exceptions.AMQPError, OSError) as exc:
                self.close()
                logger.warning(
                    "RabbitMQ connection attempt failed; backing off",
                    extra={
                        "fields": {
                            "attempt": attempt,
                            "retry_in_s": delay_s,
                            "error": f"{type(exc).__name__}: {exc}",
                        }
                    },
                )
                if stop_event is None:
                    time.sleep(delay_s)
                elif stop_event.wait(delay_s):
                    return
                delay_s = min(delay_s * 2.0, self._max_backoff_s)

    def _publish_once(self, packet: TelemetryPacket) -> None:
        if self._channel is None or self._channel.is_closed:
            raise pika.exceptions.AMQPChannelError("RabbitMQ channel is not open")

        self._channel.basic_publish(
            exchange=self._settings.rabbitmq_exchange,
            routing_key=routing_key(packet.satellite_id),
            body=packet.model_dump_json(),
            properties=pika.BasicProperties(
                content_type="application/json",
                # delivery_mode=2 marks messages as persistent so RabbitMQ writes them
                # to disk when routed to durable queues, surviving broker restarts.
                delivery_mode=2,
            ),
        )

    def publish(
        self,
        packet: TelemetryPacket,
        stop_event: threading.Event | None = None,
    ) -> None:
        """Publish a packet; on AMQP failure, reconnect with backoff and retry once."""
        try:
            self._publish_once(packet)
        except (pika.exceptions.AMQPError, OSError) as exc:
            logger.warning(
                "Publish failed; closing connection and reconnecting",
                extra={
                    "fields": {
                        "satellite_id": packet.satellite_id,
                        "sequence": packet.sequence,
                        "error": f"{type(exc).__name__}: {exc}",
                    }
                },
            )
            self.close()
            self.connect_with_backoff(stop_event=stop_event)
            if stop_event is not None and stop_event.is_set():
                return
            self._publish_once(packet)

    def close(self) -> None:
        """Cleanly close the RabbitMQ connection if it is open."""
        connection = self._connection
        self._connection = None
        self._channel = None
        if connection is not None and connection.is_open:
            with contextlib.suppress(pika.exceptions.AMQPError, OSError):
                connection.close()
