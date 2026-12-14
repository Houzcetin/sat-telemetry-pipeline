import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    """Runtime configuration for the telemetry API, loaded from environment variables."""

    database_url: str
    api_default_limit: int = 100
    api_max_limit: int = 1000
    log_level: str = "INFO"


def load_settings() -> Settings:
    """Read API settings from environment variables."""
    database_url = os.getenv("DATABASE_URL", "").strip()
    if not database_url:
        raise ValueError("DATABASE_URL environment variable is required")

    return Settings(
        database_url=database_url,
        api_default_limit=int(os.getenv("API_DEFAULT_LIMIT", "100")),
        api_max_limit=int(os.getenv("API_MAX_LIMIT", "1000")),
        log_level=os.getenv("LOG_LEVEL", "INFO"),
    )
