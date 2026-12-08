import contextlib
import logging
import signal
import threading

import psycopg
from pika.exceptions import (
    AMQPConnectionError,
    AMQPError,
    ConnectionClosedByBroker,
    StreamLostError,
)

from ingestor.backoff import retry_with_backoff
from ingestor.config import load_settings
from ingestor.consumer import DatabaseUnavailable, TelemetryConsumer
from ingestor.db import connect as connect_db
from sat_schema.logging import configure_logging

logger = logging.getLogger(__name__)


def _close_db(conn: psycopg.Connection | None) -> None:
    if conn is not None and not conn.closed:
        with contextlib.suppress(psycopg.Error, OSError):
            conn.close()


def main() -> None:
    """Entry point for the telemetry ingestor service."""
    settings = load_settings()
    configure_logging(service="ingestor", level=settings.log_level)

    stop_event = threading.Event()
    consumer = TelemetryConsumer(settings)
    db_conn: psycopg.Connection | None = None

    def _handle_sigterm(_signum: int, _frame: object) -> None:
        stop_event.set()
        consumer.stop()

    signal.signal(signal.SIGTERM, _handle_sigterm)

    logger.info(
        "Starting telemetry ingestor",
        extra={
            "fields": {
                "queue": settings.ingest_queue,
                "dead_letter_queue": settings.dead_letter_queue,
                "prefetch_count": settings.prefetch_count,
            }
        },
    )

    def _connect_rabbitmq() -> bool:
        try:
            consumer.connect()
            return True
        except (AMQPError, OSError):
            consumer.close()
            raise

    try:
        while not stop_event.is_set():
            if db_conn is None or db_conn.closed:
                db_conn = retry_with_backoff(
                    lambda: connect_db(settings.database_url),
                    what="postgres",
                    stop_event=stop_event,
                    retry_on=(psycopg.Error, OSError),
                )
                if db_conn is None or stop_event.is_set():
                    break
                logger.info("Connected to PostgreSQL")

            connected = retry_with_backoff(
                _connect_rabbitmq,
                what="rabbitmq",
                stop_event=stop_event,
                retry_on=(AMQPError, OSError),
            )
            if not connected or stop_event.is_set():
                break

            try:
                consumer.consume(db_conn)
            except (
                AMQPConnectionError,
                StreamLostError,
                ConnectionClosedByBroker,
                OSError,
            ) as exc:
                logger.warning(
                    "RabbitMQ connection lost; reconnecting",
                    extra={"fields": {"error": f"{type(exc).__name__}: {exc}"}},
                )
                consumer.close()
            except DatabaseUnavailable as exc:
                logger.warning(
                    "Database unavailable; closing connections and reconnecting",
                    extra={"fields": {"error": f"{type(exc).__name__}: {exc}"}},
                )
                # Closing AMQP first makes RabbitMQ requeue any unacked messages immediately.
                consumer.close()
                _close_db(db_conn)
                db_conn = None
    except KeyboardInterrupt:
        logger.info("Ingestor interrupted; shutting down")
    finally:
        consumer.close()
        _close_db(db_conn)
        logger.info("Ingestor stopped")


if __name__ == "__main__":
    main()
