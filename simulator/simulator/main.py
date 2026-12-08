import logging
import random
import signal
import threading
import time
from datetime import UTC, datetime

from pika.exceptions import AMQPError

from sat_schema.logging import configure_logging
from simulator.config import load_settings
from simulator.publisher import TelemetryPublisher
from simulator.satellite import build_fleet

logger = logging.getLogger(__name__)


def main() -> None:
    """Entry point for the satellite telemetry simulator."""
    settings = load_settings()
    configure_logging(service="simulator", level=settings.log_level)

    stop_event = threading.Event()

    def _handle_sigterm(_signum: int, _frame: object) -> None:
        stop_event.set()

    signal.signal(signal.SIGTERM, _handle_sigterm)

    fleet = build_fleet(
        settings.sim_satellites,
        anomaly_probability=settings.sim_anomaly_probability,
    )
    rng = random.Random()
    publisher = TelemetryPublisher(settings)

    logger.info(
        "Starting telemetry simulator",
        extra={
            "fields": {
                "satellites": len(fleet),
                "interval_seconds": settings.sim_interval_seconds,
                "anomaly_probability": settings.sim_anomaly_probability,
            }
        },
    )

    try:
        publisher.connect_with_backoff(stop_event=stop_event)

        start_monotonic = time.monotonic()
        tick = 0
        total_published = 0

        while not stop_event.is_set():
            tick_start = time.monotonic()
            t_s = tick_start - start_monotonic
            now = datetime.now(UTC)
            tick += 1

            for satellite in fleet:
                if stop_event.is_set():
                    break

                packet = satellite.next_packet(now=now, t_s=t_s, rng=rng)
                try:
                    publisher.publish(packet, stop_event=stop_event)
                except (AMQPError, OSError) as exc:
                    logger.error(
                        "Failed to publish packet after reconnect retry",
                        extra={
                            "fields": {
                                "satellite_id": packet.satellite_id,
                                "sequence": packet.sequence,
                                "error": f"{type(exc).__name__}: {exc}",
                            }
                        },
                    )
                    continue

                if stop_event.is_set():
                    break

                total_published += 1
                logger.debug(
                    "Published telemetry packet",
                    extra={
                        "fields": {
                            "satellite_id": packet.satellite_id,
                            "sequence": packet.sequence,
                            "mode": packet.mode.value,
                            "anomalies": packet.anomalies,
                        }
                    },
                )

            if tick % 10 == 0 and not stop_event.is_set():
                logger.info(
                    "Simulator summary",
                    extra={
                        "fields": {
                            "tick": tick,
                            "satellites": len(fleet),
                            "packets_published": total_published,
                            "elapsed_s": round(t_s, 1),
                        }
                    },
                )

            # Sleep only the remainder of the tick interval so publish time does not cause drift.
            elapsed = time.monotonic() - tick_start
            remaining = settings.sim_interval_seconds - elapsed
            if remaining > 0.0:
                stop_event.wait(remaining)
    except KeyboardInterrupt:
        logger.info("Simulator interrupted; shutting down")
    finally:
        publisher.close()
        logger.info("Simulator stopped")


if __name__ == "__main__":
    main()
