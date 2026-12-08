-- Phase 2 telemetry storage schema for TimescaleDB (PostgreSQL 17).
-- Idempotent so it can be run both by Docker's initdb hook and by integration tests.

CREATE EXTENSION IF NOT EXISTS timescaledb;

CREATE TABLE IF NOT EXISTS satellites (
    id text PRIMARY KEY,
    first_seen timestamptz NOT NULL,
    last_seen timestamptz NOT NULL
);

-- The UNIQUE constraint on (satellite_id, time, sequence) makes RabbitMQ redeliveries
-- harmless via INSERT ... ON CONFLICT DO NOTHING (at-least-once delivery -> idempotent
-- storage). TimescaleDB requires the hypertable partitioning column (time) to be part
-- of every unique constraint.
CREATE TABLE IF NOT EXISTS telemetry (
    time timestamptz NOT NULL,
    satellite_id text NOT NULL REFERENCES satellites(id),
    sequence bigint NOT NULL,
    schema_version smallint NOT NULL,
    battery_voltage_v double precision NOT NULL,
    battery_temp_c double precision NOT NULL,
    solar_current_a double precision NOT NULL,
    cpu_temp_c double precision NOT NULL,
    lat_deg double precision NOT NULL,
    lon_deg double precision NOT NULL,
    alt_km double precision NOT NULL,
    mode text NOT NULL,
    anomalies text[] NOT NULL DEFAULT '{}',
    received_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (satellite_id, time, sequence)
);

-- Converting telemetry into a hypertable enables automatic time-based partitioning
-- (chunks), keeping inserts fast and time-range queries / retention policies efficient.
SELECT create_hypertable('telemetry', by_range('time'), if_not_exists => TRUE);

-- Composite index serving "latest packet" and time-range queries filtered by satellite_id.
CREATE INDEX IF NOT EXISTS telemetry_satellite_time_idx
    ON telemetry (satellite_id, time DESC);
