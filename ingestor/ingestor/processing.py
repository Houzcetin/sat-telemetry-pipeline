import json

from pydantic import ValidationError

from sat_schema.telemetry import TelemetryPacket


class InvalidMessage(Exception):
    """Raised when a raw message cannot be decoded as UTF-8 JSON or fails schema validation."""


def parse_message(body: bytes) -> TelemetryPacket:
    """Decode raw UTF-8 JSON bytes and validate them against TelemetryPacket."""
    try:
        text = body.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise InvalidMessage(f"invalid UTF-8: {exc.reason}") from exc

    try:
        payload = json.loads(text)
    except json.JSONDecodeError as exc:
        raise InvalidMessage(f"invalid JSON: {exc.msg}") from exc

    try:
        return TelemetryPacket.model_validate(payload)
    except ValidationError as exc:
        first_error = exc.errors()[0]
        location = ".".join(str(part) for part in first_error.get("loc", ()))
        message = first_error.get("msg", "validation failed")
        detail = f"{location}: {message}" if location else message
        raise InvalidMessage(f"schema validation failed ({detail})") from exc
