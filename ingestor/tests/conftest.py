from collections.abc import Callable
from datetime import UTC, datetime

import pytest

from sat_schema.telemetry import Mode, Position, TelemetryPacket


@pytest.fixture
def make_packet() -> Callable[..., TelemetryPacket]:
    """Factory fixture returning valid TelemetryPacket instances with optional overrides."""

    def _make(
        *,
        satellite_id: str = "SAT-1",
        timestamp: datetime | None = None,
        sequence: int = 0,
        battery_voltage_v: float = 8.1,
        battery_temp_c: float = 22.0,
        solar_current_a: float = 2.0,
        cpu_temp_c: float = 44.0,
        lat_deg: float = 12.34,
        lon_deg: float = -56.78,
        alt_km: float = 520.0,
        mode: Mode = Mode.NOMINAL,
        anomalies: list[str] | None = None,
    ) -> TelemetryPacket:
        return TelemetryPacket(
            satellite_id=satellite_id,
            timestamp=timestamp or datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC),
            sequence=sequence,
            battery_voltage_v=battery_voltage_v,
            battery_temp_c=battery_temp_c,
            solar_current_a=solar_current_a,
            cpu_temp_c=cpu_temp_c,
            position=Position(lat_deg=lat_deg, lon_deg=lon_deg, alt_km=alt_km),
            mode=mode,
            anomalies=anomalies if anomalies is not None else [],
        )

    return _make
