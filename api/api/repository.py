from datetime import datetime
from typing import Any

import psycopg
from psycopg.rows import dict_row

_TELEMETRY_COLUMNS = """
    time,
    satellite_id,
    sequence,
    schema_version,
    battery_voltage_v,
    battery_temp_c,
    solar_current_a,
    cpu_temp_c,
    lat_deg,
    lon_deg,
    alt_km,
    mode,
    anomalies,
    received_at
"""


def ping(conn: psycopg.Connection) -> None:
    """Verify database connectivity with a minimal round-trip query."""
    with conn.cursor() as cur:
        cur.execute("SELECT 1")
        cur.fetchone()


def list_satellites(conn: psycopg.Connection) -> list[dict[str, Any]]:
    """Return all known satellites ordered by satellite ID."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute("SELECT id, first_seen, last_seen FROM satellites ORDER BY id")
        return list(cur.fetchall())


def satellite_exists(conn: psycopg.Connection, sat_id: str) -> bool:
    """Return True if a satellite with sat_id has been recorded."""
    with conn.cursor() as cur:
        cur.execute("SELECT 1 FROM satellites WHERE id = %s", (sat_id,))
        return cur.fetchone() is not None


def latest_telemetry(conn: psycopg.Connection, sat_id: str) -> dict[str, Any] | None:
    """Return the most recent telemetry row for sat_id, or None if none exists.

    Served by the composite index telemetry_satellite_time_idx on (satellite_id, time DESC).
    """
    sql = f"""
        SELECT {_TELEMETRY_COLUMNS}
        FROM telemetry
        WHERE satellite_id = %s
        ORDER BY time DESC
        LIMIT 1
    """
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, (sat_id,))
        return cur.fetchone()


def telemetry_range(
    conn: psycopg.Connection,
    sat_id: str,
    start: datetime,
    end: datetime,
    limit: int,
) -> list[dict[str, Any]]:
    """Return telemetry rows in [start, end) for sat_id, ordered newest first.

    Served by the composite index telemetry_satellite_time_idx on (satellite_id, time DESC)
    together with TimescaleDB chunk exclusion on time.
    """
    sql = f"""
        SELECT {_TELEMETRY_COLUMNS}
        FROM telemetry
        WHERE satellite_id = %s AND time >= %s AND time < %s
        ORDER BY time DESC
        LIMIT %s
    """
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, (sat_id, start, end, limit))
        return list(cur.fetchall())
