from datetime import datetime

from pydantic import BaseModel

from sat_schema.telemetry import Mode


class SatelliteOut(BaseModel):
    id: str
    first_seen: datetime
    last_seen: datetime


class PositionOut(BaseModel):
    lat_deg: float
    lon_deg: float
    alt_km: float


class TelemetryOut(BaseModel):
    satellite_id: str
    timestamp: datetime
    sequence: int
    schema_version: int
    battery_voltage_v: float
    battery_temp_c: float
    solar_current_a: float
    cpu_temp_c: float
    position: PositionOut
    mode: Mode
    anomalies: list[str]
    received_at: datetime


class HealthOut(BaseModel):
    status: str
    database: str
