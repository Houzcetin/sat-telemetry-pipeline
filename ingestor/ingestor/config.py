import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    """Runtime configuration for the telemetry ingestor, loaded from environment variables."""

    database_url: str
    rabbitmq_host: str = "rabbitmq"
    rabbitmq_port: int = 5672
    rabbitmq_user: str = "guest"
    rabbitmq_password: str = "guest"
    rabbitmq_exchange: str = "telemetry"
    ingest_queue: str = "telemetry.ingest"
    dead_letter_exchange: str = "telemetry.dlx"
    dead_letter_queue: str = "telemetry.dead"
    prefetch_count: int = 50
    log_level: str = "INFO"


def load_settings() -> Settings:
    """Read ingestor settings from environment variables."""
    database_url = os.getenv("DATABASE_URL", "").strip()
    if not database_url:
        raise ValueError("DATABASE_URL environment variable is required")

    return Settings(
        database_url=database_url,
        rabbitmq_host=os.getenv("RABBITMQ_HOST", "rabbitmq"),
        rabbitmq_port=int(os.getenv("RABBITMQ_PORT", "5672")),
        rabbitmq_user=os.getenv("RABBITMQ_USER", "guest"),
        rabbitmq_password=os.getenv("RABBITMQ_PASSWORD", "guest"),
        rabbitmq_exchange=os.getenv("RABBITMQ_EXCHANGE", "telemetry"),
        ingest_queue=os.getenv("INGEST_QUEUE", "telemetry.ingest"),
        dead_letter_exchange=os.getenv("DEAD_LETTER_EXCHANGE", "telemetry.dlx"),
        dead_letter_queue=os.getenv("DEAD_LETTER_QUEUE", "telemetry.dead"),
        prefetch_count=int(os.getenv("PREFETCH_COUNT", "50")),
        log_level=os.getenv("LOG_LEVEL", "INFO"),
    )
