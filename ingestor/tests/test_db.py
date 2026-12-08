import os
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from pathlib import Path

import psycopg
import pytest

from ingestor.db import connect, insert_packet
from sat_schema.telemetry import TelemetryPacket

TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL")
if not TEST_DATABASE_URL:
    pytest.skip("TEST_DATABASE_URL is not set", allow_module_level=True)

SCHEMA_PATH = Path(__file__).resolve().parents[2] / "db" / "init" / "001_schema.sql"


@pytest.fixture
def db_conn() -> Iterator[psycopg.Connection]:
    assert TEST_DATABASE_URL is not None
    conn = connect(TEST_DATABASE_URL)
    try:
        conn.execute("DROP TABLE IF EXISTS telemetry, satellites CASCADE")
        conn.execute(SCHEMA_PATH.read_text(encoding="utf-8"))
        conn.commit()
        yield conn
    finally:
        conn.close()


def test_insert_packet_creates_row(
    db_conn: psycopg.Connection,
    make_packet: Callable[..., TelemetryPacket],
) -> None:
    packet = make_packet(satellite_id="SAT-1", sequence=1)

    assert insert_packet(db_conn, packet) is True

    row = db_conn.execute(
        "SELECT satellite_id, sequence, mode, battery_voltage_v FROM telemetry",
    ).fetchone()
    assert row == ("SAT-1", 1, packet.mode.value, packet.battery_voltage_v)


def test_duplicate_packet_returns_false_and_keeps_single_row(
    db_conn: psycopg.Connection,
    make_packet: Callable[..., TelemetryPacket],
) -> None:
    packet = make_packet(satellite_id="SAT-2", sequence=42)

    assert insert_packet(db_conn, packet) is True
    assert insert_packet(db_conn, packet) is False

    count_row = db_conn.execute("SELECT count(*) FROM telemetry").fetchone()
    assert count_row == (1,)


def test_satellite_last_seen_moves_forward_with_later_packet(
    db_conn: psycopg.Connection,
    make_packet: Callable[..., TelemetryPacket],
) -> None:
    t1 = datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC)
    t2 = datetime(2026, 1, 1, 12, 5, 0, tzinfo=UTC)
    t_earlier = datetime(2026, 1, 1, 11, 55, 0, tzinfo=UTC)

    assert insert_packet(db_conn, make_packet(satellite_id="SAT-3", timestamp=t1, sequence=0))
    assert insert_packet(db_conn, make_packet(satellite_id="SAT-3", timestamp=t2, sequence=1))
    # Out-of-order older packet must not regress last_seen.
    assert insert_packet(
        db_conn,
        make_packet(satellite_id="SAT-3", timestamp=t_earlier, sequence=2),
    )

    row = db_conn.execute(
        "SELECT first_seen, last_seen FROM satellites WHERE id = %s",
        ("SAT-3",),
    ).fetchone()
    assert row == (t1, t2)


def test_anomalies_array_is_stored(
    db_conn: psycopg.Connection,
    make_packet: Callable[..., TelemetryPacket],
) -> None:
    packet = make_packet(
        satellite_id="SAT-1",
        sequence=9,
        anomalies=["overheating", "battery_undervoltage"],
    )

    assert insert_packet(db_conn, packet) is True

    row = db_conn.execute(
        "SELECT anomalies FROM telemetry WHERE satellite_id = %s AND sequence = %s",
        ("SAT-1", 9),
    ).fetchone()
    assert row == (["overheating", "battery_undervoltage"],)
