import json
from collections.abc import Callable

import pytest

from ingestor.processing import InvalidMessage, parse_message
from sat_schema.telemetry import TelemetryPacket


def test_valid_packet_bytes_parse(make_packet: Callable[..., TelemetryPacket]) -> None:
    expected = make_packet(sequence=7, anomalies=["overheating"])
    raw = expected.model_dump_json().encode("utf-8")

    parsed = parse_message(raw)
    assert parsed == expected


def test_invalid_json_raises_invalid_message() -> None:
    with pytest.raises(InvalidMessage, match="invalid JSON"):
        parse_message(b"{not valid json")


def test_non_utf8_bytes_raise_invalid_message() -> None:
    with pytest.raises(InvalidMessage, match="invalid UTF-8"):
        parse_message(b"\xff\xfe\x00")


def test_wrong_schema_version_raises_invalid_message(
    make_packet: Callable[..., TelemetryPacket],
) -> None:
    payload = make_packet().model_dump(mode="json")
    payload["schema_version"] = 2

    with pytest.raises(InvalidMessage, match="schema validation failed"):
        parse_message(json.dumps(payload).encode("utf-8"))


def test_missing_required_field_raises_invalid_message(
    make_packet: Callable[..., TelemetryPacket],
) -> None:
    payload = make_packet().model_dump(mode="json")
    del payload["battery_voltage_v"]

    with pytest.raises(InvalidMessage, match="schema validation failed"):
        parse_message(json.dumps(payload).encode("utf-8"))


def test_extra_field_raises_invalid_message(
    make_packet: Callable[..., TelemetryPacket],
) -> None:
    payload = make_packet().model_dump(mode="json")
    payload["unexpected_field"] = "boom"

    with pytest.raises(InvalidMessage, match="schema validation failed"):
        parse_message(json.dumps(payload).encode("utf-8"))
