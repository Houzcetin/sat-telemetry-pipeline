from datetime import UTC, datetime
from enum import StrEnum
from typing import Final, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator

SCHEMA_VERSION: Final[Literal[1]] = 1


class Mode(StrEnum):
    NOMINAL = "NOMINAL"
    SAFE = "SAFE"
    ECLIPSE = "ECLIPSE"


class Position(BaseModel):
    model_config = ConfigDict(extra="forbid")

    lat_deg: float = Field(ge=-90.0, le=90.0)
    lon_deg: float = Field(ge=-180.0, le=180.0)
    alt_km: float = Field(ge=100.0, le=2000.0)


class TelemetryPacket(BaseModel):
    """Versioned telemetry packet emitted by a satellite and validated across services."""

    # Reject unknown fields so producer/consumer schema drift fails loudly early.
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal[1] = SCHEMA_VERSION
    satellite_id: str = Field(pattern=r"^SAT-\d+$")
    timestamp: AwareDatetime
    sequence: int = Field(ge=0)
    battery_voltage_v: float = Field(ge=0.0, le=20.0)
    battery_temp_c: float = Field(ge=-60.0, le=120.0)
    solar_current_a: float = Field(ge=0.0, le=10.0)
    cpu_temp_c: float = Field(ge=-60.0, le=150.0)
    position: Position
    mode: Mode
    anomalies: list[str] = Field(default_factory=list)

    @field_validator("timestamp", mode="after")
    @classmethod
    def _normalize_to_utc(cls, value: datetime) -> datetime:
        """Normalize any timezone-aware timestamp to UTC after AwareDatetime validation."""
        return value.astimezone(UTC)


def routing_key(satellite_id: str) -> str:
    """Build the RabbitMQ topic routing key for a satellite (e.g., 'SAT-1' -> 'telemetry.sat-1')."""
    return f"telemetry.{satellite_id.lower()}"
