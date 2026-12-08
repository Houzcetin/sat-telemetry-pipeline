import contextlib

import psycopg

from sat_schema.telemetry import TelemetryPacket

_UPSERT_SATELLITE_SQL = """
INSERT INTO satellites (id, first_seen, last_seen)
VALUES (%s, %s, %s)
ON CONFLICT (id) DO UPDATE
SET last_seen = GREATEST(satellites.last_seen, EXCLUDED.last_seen)
"""

_INSERT_TELEMETRY_SQL = """
INSERT INTO telemetry (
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
    anomalies
)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
ON CONFLICT (satellite_id, time, sequence) DO NOTHING
"""


def connect(url: str) -> psycopg.Connection:
    """Open a PostgreSQL/TimescaleDB connection with explicit transaction commits."""
    return psycopg.connect(url, autocommit=False, connect_timeout=10)


def insert_packet(conn: psycopg.Connection, packet: TelemetryPacket) -> bool:
    """Upsert the satellite and insert one telemetry packet in a single transaction.

    Returns True if a new telemetry row was inserted, or False if the packet was already
    stored (duplicate suppressed by UNIQUE (satellite_id, time, sequence)).
    """
    try:
        with conn.cursor() as cur:
            cur.execute(
                _UPSERT_SATELLITE_SQL,
                (packet.satellite_id, packet.timestamp, packet.timestamp),
            )
            cur.execute(
                _INSERT_TELEMETRY_SQL,
                (
                    packet.timestamp,
                    packet.satellite_id,
                    packet.sequence,
                    packet.schema_version,
                    packet.battery_voltage_v,
                    packet.battery_temp_c,
                    packet.solar_current_a,
                    packet.cpu_temp_c,
                    packet.position.lat_deg,
                    packet.position.lon_deg,
                    packet.position.alt_km,
                    packet.mode.value,
                    packet.anomalies,
                ),
            )
            inserted = cur.rowcount == 1
        conn.commit()
        return inserted
    except Exception:
        # Suppress rollback errors so a dropped DB connection does not mask the original error.
        with contextlib.suppress(psycopg.Error):
            conn.rollback()
        raise
