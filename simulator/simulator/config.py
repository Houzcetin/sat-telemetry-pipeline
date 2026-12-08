import os
from dataclasses import dataclass


def _parse_bool(value: str) -> bool:
    return value.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    """Runtime configuration for the telemetry simulator, loaded from environment variables."""

    rabbitmq_host: str = "rabbitmq"
    rabbitmq_port: int = 5672
    rabbitmq_user: str = "guest"
    rabbitmq_password: str = "guest"
    rabbitmq_exchange: str = "telemetry"
    sim_satellites: int = 3
    sim_interval_seconds: float = 1.0
    sim_anomaly_probability: float = 0.01
    sim_debug_queue: bool = True
    log_level: str = "INFO"


def load_settings() -> Settings:
    """Read simulator settings from environment variables with sensible defaults."""
    return Settings(
        rabbitmq_host=os.getenv("RABBITMQ_HOST", "rabbitmq"),
        rabbitmq_port=int(os.getenv("RABBITMQ_PORT", "5672")),
        rabbitmq_user=os.getenv("RABBITMQ_USER", "guest"),
        rabbitmq_password=os.getenv("RABBITMQ_PASSWORD", "guest"),
        rabbitmq_exchange=os.getenv("RABBITMQ_EXCHANGE", "telemetry"),
        sim_satellites=int(os.getenv("SIM_SATELLITES", "3")),
        sim_interval_seconds=float(os.getenv("SIM_INTERVAL_SECONDS", "1.0")),
        sim_anomaly_probability=float(os.getenv("SIM_ANOMALY_PROBABILITY", "0.01")),
        sim_debug_queue=_parse_bool(os.getenv("SIM_DEBUG_QUEUE", "true")),
        log_level=os.getenv("LOG_LEVEL", "INFO"),
    )
