from datetime import UTC, datetime, timedelta, timezone
from typing import Any

import pytest
from pydantic import ValidationError

from sat_schema.telemetry import SCHEMA_VERSION, Mode, TelemetryPacket, routing_key


def _valid_payload() -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "satellite_id": "SAT-1",
        "timestamp": datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC),
        "sequence": 0,
        "battery_voltage_v": 8.1,
        "battery_temp_c": 22.5,
        "solar_current_a": 2.0,
        "cpu_temp_c": 44.0,
        "position": {
            "lat_deg": 12.34,
            "lon_deg": -56.78,
            "alt_km": 520.0,
        },
        "mode": Mode.NOMINAL,
        "anomalies": [],
    }


def test_valid_packet_passes() -> None:
    packet = TelemetryPacket.model_validate(_valid_payload())
    assert packet.schema_version == 1
    assert packet.satellite_id == "SAT-1"
    assert packet.mode is Mode.NOMINAL
    assert packet.timestamp.tzinfo == UTC

    round_tripped = TelemetryPacket.model_validate_json(packet.model_dump_json())
    assert round_tripped == packet


def test_invalid_schema_version_fails() -> None:
    payload = _valid_payload()
    payload["schema_version"] = 2

    with pytest.raises(ValidationError):
        TelemetryPacket.model_validate(payload)


def test_battery_voltage_out_of_range_fails() -> None:
    payload = _valid_payload()
    payload["battery_voltage_v"] = 50.0

    with pytest.raises(ValidationError):
        TelemetryPacket.model_validate(payload)


def test_invalid_satellite_id_fails() -> None:
    payload = _valid_payload()
    payload["satellite_id"] = "sat1"

    with pytest.raises(ValidationError):
        TelemetryPacket.model_validate(payload)


def test_extra_field_fails() -> None:
    payload = _valid_payload()
    payload["unexpected_field"] = "boom"

    with pytest.raises(ValidationError):
        TelemetryPacket.model_validate(payload)


def test_naive_datetime_fails() -> None:
    payload = _valid_payload()
    payload["timestamp"] = datetime(2026, 1, 1, 12, 0, 0)

    with pytest.raises(ValidationError):
        TelemetryPacket.model_validate(payload)


def test_non_utc_aware_datetime_normalizes_to_utc() -> None:
    payload = _valid_payload()
    payload["timestamp"] = datetime(2026, 1, 1, 14, 0, 0, tzinfo=timezone(timedelta(hours=2)))

    packet = TelemetryPacket.model_validate(payload)
    assert packet.timestamp == datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC)


def test_routing_key() -> None:
    assert routing_key("SAT-1") == "telemetry.sat-1"
