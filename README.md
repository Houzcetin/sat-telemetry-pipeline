# sat-telemetry-pipeline

![CI](https://github.com/Houzcetin/sat-telemetry-pipeline/actions/workflows/ci.yml/badge.svg)

An end-to-end spacecraft telemetry pipeline inspired by satellite ground-segment platforms. Built with Python 3.12, RabbitMQ, TimescaleDB, FastAPI, Grafana, Docker Compose, and GitHub Actions CI, it simulates a fleet of Low Earth Orbit (LEO) satellites streaming orbital, power, thermal, and anomaly telemetry through a durable message broker into a time-series database with a REST API and live dashboards.

## Architecture

```mermaid
flowchart LR
    sim["Simulator (SAT-1..3)"] -- "routing key: telemetry.sat-N" --> ex["RabbitMQ Topic Exchange (telemetry)"]
    ex -- "telemetry.#" --> q_in["Queue (telemetry.ingest)"]
    q_in --> ing["Ingestor"]
    ing -- "valid (ack after commit)" --> db["TimescaleDB (PostgreSQL 17)"]
    ing -. "invalid (nack, requeue=False)" .-> dlx["Dead-Letter Exchange (telemetry.dlx)"]
    dlx --> dlq["Dead-Letter Queue (telemetry.dead)"]
    db --> api["FastAPI Service"]
    db --> graf["Grafana"]
```

## Services

| Service | Tech | Port | Purpose |
| --- | --- | --- | --- |
| `simulator` | Python 3.12, pika, Pydantic v2 | — | Simulates circular LEO orbits, eclipse cycles, power/thermal drift, and fault injection for `SAT-1`..`SAT-3`, publishing persistent JSON packets to RabbitMQ. |
| `rabbitmq` | RabbitMQ 4 (management) | `5672`, `15672` | Routes telemetry via the durable `telemetry` topic exchange, buffers packets in `telemetry.ingest`, and isolates malformed messages in `telemetry.dead`. |
| `ingestor` | Python 3.12, pika, psycopg 3 | — | Validates packets against `sat-schema`, upserts satellite metadata, and stores telemetry idempotently in TimescaleDB with ack-after-commit semantics. |
| `postgres` | TimescaleDB (PostgreSQL 17) | `5432` | Stores satellite metadata and time-partitioned telemetry in a hypertable indexed by `(satellite_id, time DESC)`. |
| `api` | FastAPI, Uvicorn, psycopg-pool | `8000` | Read-only REST API serving health status, known satellites, latest packets, and time-windowed telemetry queries. |
| `grafana` | Grafana OSS 12.3 | `3000` | Pre-provisioned live dashboard displaying battery voltage, temperatures, operating mode timelines, anomaly counts, and ingest volume. |

### Telemetry packet example

```json
{
  "schema_version": 1,
  "satellite_id": "SAT-1",
  "timestamp": "2026-01-01T12:00:00Z",
  "sequence": 42,
  "battery_voltage_v": 8.12,
  "battery_temp_c": 22.4,
  "solar_current_a": 2.01,
  "cpu_temp_c": 44.8,
  "position": {
    "lat_deg": 18.4215,
    "lon_deg": -41.9032,
    "alt_km": 500.0
  },
  "mode": "NOMINAL",
  "anomalies": []
}
```

## Quick start

**Prerequisites:** Docker Desktop (or Docker Engine with Compose v2), and optionally `make`.

1. Copy the environment template:
   ```bash
   cp .env.example .env
   ```
2. Build and start the full stack:
   ```bash
   docker compose up -d --build
   # or, if you have make installed:
   make up
   ```
3. Open the UIs once containers are healthy:
   - **Grafana dashboard:** http://localhost:3000 (anonymous viewer enabled; opens directly to *Satellite Telemetry*)
   - **API interactive docs (Swagger UI):** http://localhost:8000/docs
   - **RabbitMQ Management UI:** http://localhost:15672 (credentials from `.env`, default `telemetry` / `change-me`)

### Example API calls

```bash
# Service and database health
curl -s http://localhost:8000/health

# List known satellites
curl -s http://localhost:8000/satellites

# Latest telemetry packet for SAT-1
curl -s http://localhost:8000/satellites/SAT-1/telemetry/latest

# Time-windowed history (ISO-8601 UTC timestamps, newest first)
curl -s "http://localhost:8000/satellites/SAT-1/telemetry?from=2026-01-01T00:00:00Z&to=2026-12-31T23:59:59Z&limit=10"
```

## Development

### Local environment, tests, and linting

```bash
python -m venv .venv
# Activate the virtual environment (.venv/bin/activate on Linux/macOS or .venv\Scripts\activate on Windows)
pip install -e shared -e simulator -e ingestor -e api pytest httpx ruff

make test   # or: python -m pytest
make lint   # or: ruff check . && ruff format --check .
```

### Database integration tests

`ingestor/tests/test_db.py` and `api/tests/test_api.py` automatically skip when `TEST_DATABASE_URL` is unset. To run them against the local Docker Compose PostgreSQL container:

1. Create a dedicated test database (do not point tests at the main `telemetry` database—the test fixtures drop and recreate tables):
   ```bash
   docker compose exec postgres createdb -U telemetry telemetry_test
   ```
2. Export `TEST_DATABASE_URL` and run `pytest`:
   ```bash
   # Linux/macOS
   TEST_DATABASE_URL=postgresql://telemetry:change-me@127.0.0.1:5432/telemetry_test pytest -v

   # PowerShell (Windows)
   $env:TEST_DATABASE_URL="postgresql://telemetry:change-me@127.0.0.1:5432/telemetry_test"; pytest -v
   ```

> Use `127.0.0.1` rather than `localhost`: on Windows, `localhost` resolves to IPv6 first and each connection waits for a timeout before falling back, making the tests ~60× slower.

## Screenshots

**Grafana dashboard:** battery voltage, temperatures, mode timeline and anomaly counts for SAT-1..SAT-3. The voltage dips and temperature spikes are injected anomalies (`battery_undervoltage`, `overheating`); SAT-3 entering Earth's shadow shows up as `ECLIPSE`.

![Grafana dashboard](docs/screenshots/grafana.png)

**RabbitMQ queues:** `telemetry.ingest` (durable, dead-lettering to `telemetry.dlx`) consumed at ~3 msg/s, and the `telemetry.dead` dead-letter queue.

![RabbitMQ queues](docs/screenshots/rabbitmq.png)

**FastAPI Swagger UI** (`/docs`), generated from the endpoint type hints:

![FastAPI Swagger UI](docs/screenshots/api-docs.png)

## Design decisions

- **Topic exchange (`telemetry`):** Publishing with routing keys of the form `telemetry.sat-1` lets downstream consumers subscribe to the entire constellation (`telemetry.#`) or isolate individual spacecraft (`telemetry.sat-1`) without modifying the publisher.
- **Persistent messages and durable queues:** Exchanges and queues are declared `durable=True` and packets are published with `delivery_mode=2` so in-flight telemetry survives a RabbitMQ restart.
- **Ack after commit + idempotent inserts:** The ingestor commits both the satellite upsert and telemetry insert in a single PostgreSQL transaction and calls `basic_ack` only afterward. That gives at-least-once delivery; if the process crashes between commit and ack, RabbitMQ redelivers the message and `ON CONFLICT (satellite_id, time, sequence) DO NOTHING` (backed by a unique constraint that includes the hypertable time column) makes the duplicate a harmless no-op.
- **Dead-letter queue vs. requeue on outage:** Malformed UTF-8, invalid JSON, or schema violations cannot be fixed by retrying, so the ingestor rejects them with `basic_nack(requeue=False)`, routing them through `telemetry.dlx` into `telemetry.dead` for inspection. By contrast, when PostgreSQL is unreachable (`OperationalError` / `InterfaceError`), the ingestor raises out of the callback without acking and closes the AMQP connection so RabbitMQ automatically requeues unacked messages until the database recovers.
- **Exponential backoff reconnects:** Both simulator and ingestor retry failed RabbitMQ and PostgreSQL connections with exponential backoff (1 s, 2 s, 4 s, … capped at 30 s) to avoid hammering a restarting dependency while recovering promptly once it is healthy.
- **Shared versioned schema (`sat-schema`):** Producer, ingestor, and API share one Pydantic v2 contract pinning `schema_version = 1` and setting `extra="forbid"` so accidental field drift fails fast rather than silently propagating corrupt records.
- **TimescaleDB hypertable and composite index:** Converting `telemetry` into a hypertable partitions data automatically into time chunks, while the composite index on `(satellite_id, time DESC)` serves both `/telemetry/latest` and bounded time-range scans efficiently.
- **Per-service minimal containers:** Each Python service has its own Dockerfile based on `python:3.12-slim`, installs only `./shared` and its own package, and runs as a non-root user (`uid 10001`).

## Known limitations

- **Messages published before the ingest queue exists are dropped.** RabbitMQ discards a message published to an exchange when no queue is bound to its routing key. On a fresh start the simulator can publish its first packet (sequence 0) before the ingestor has declared `telemetry.ingest`. Possible fixes: declare the queue topology from a single place that runs before both services (e.g. a RabbitMQ definitions file), or publish with `mandatory=True` and handle returned messages.
- **Publisher has no confirms.** The simulator does not use publisher confirms, so a packet sent at the exact moment the broker goes down can be lost. Packets that fail visibly are retried once after reconnecting.

## What I would do next

- **OpenSearch for log and telemetry search:** Ship structured JSON service logs (and optionally anomaly events) to OpenSearch for full-text filtering and correlation across services.
- **Commanding / uplink path:** Add a reverse command queue (`commands.sat-N`) and API endpoint to send mode transitions or parameter updates back to simulated spacecraft, closing the ground-segment loop.
- **API authentication and authorization:** Protect API endpoints with OAuth2/JWT or API keys and separate read-only operator roles from admin/commanding roles.
- **RabbitMQ publisher confirms:** Enable broker confirms on the simulator channel so transient broker drops are detected before advancing state.
- **Declarative RabbitMQ topology:** Load exchanges, queues, and DLX bindings from a version-controlled RabbitMQ definitions JSON file at broker startup to eliminate startup race conditions.
- **Prometheus metrics:** Expose `/metrics` endpoints on the simulator, ingestor, and API (ingest latency, queue lag, DLQ rate, DB pool saturation) alongside Grafana alert rules.
- **TimescaleDB retention and compression policies:** Enable columnar compression on older chunks and automated drop-chunk retention policies to bound disk growth.
- **Schema evolution strategy:** Support multi-version packet decoding (`schema_version: 1 | 2` discriminated union in `sat-schema`) and versioned database migrations (e.g., Alembic) for zero-downtime upgrades.

## Project structure

```text
sat-telemetry-pipeline/
├── .github/workflows/
│   └── ci.yml                       # Ruff lint/format, pytest + TimescaleDB, Docker build
├── api/
│   ├── api/
│   │   ├── config.py                # Env-based settings (DATABASE_URL, limits, log level)
│   │   ├── main.py                  # FastAPI app, lifespan connection pool, endpoints
│   │   ├── models.py                # Pydantic response schemas
│   │   └── repository.py            # Parameterized SQL read queries
│   ├── tests/
│   │   └── test_api.py              # API integration tests against TimescaleDB
│   ├── Dockerfile
│   └── pyproject.toml
├── db/init/
│   └── 001_schema.sql               # Idempotent TimescaleDB schema & hypertable setup
├── grafana/
│   ├── dashboards/
│   │   └── telemetry.json           # Pre-provisioned Satellite Telemetry dashboard
│   └── provisioning/
│       ├── dashboards/dashboards.yml
│       └── datasources/postgres.yml
├── ingestor/
│   ├── ingestor/
│   │   ├── backoff.py               # Reusable exponential backoff helper
│   │   ├── config.py                # Env-based settings
│   │   ├── consumer.py              # RabbitMQ consumer, DLQ handling, ack-after-commit
│   │   ├── db.py                    # Transactional upsert + idempotent telemetry insert
│   │   ├── main.py                  # Supervision loop and SIGTERM handling
│   │   └── processing.py            # Pure UTF-8/JSON/Pydantic packet decoder
│   ├── tests/
│   │   ├── conftest.py
│   │   ├── test_db.py               # TimescaleDB integration tests
│   │   └── test_processing.py       # Message decoding & validation unit tests
│   ├── Dockerfile
│   └── pyproject.toml
├── shared/
│   ├── sat_schema/
│   │   ├── logging.py               # Stdlib single-line JSON formatter
│   │   └── telemetry.py             # Versioned TelemetryPacket schema & routing_key()
│   ├── tests/
│   │   └── test_schema.py
│   └── pyproject.toml
├── simulator/
│   ├── simulator/
│   │   ├── config.py                # Env-based settings
│   │   ├── main.py                  # Simulation loop and graceful shutdown
│   │   ├── orbit.py                 # Circular LEO orbit & cylindrical eclipse math
│   │   ├── publisher.py             # RabbitMQ topic publisher with backoff reconnect
│   │   └── satellite.py             # Stateful satellite power, thermal & anomaly model
│   ├── tests/
│   │   ├── test_orbit.py
│   │   └── test_packet_generation.py
│   ├── Dockerfile
│   └── pyproject.toml
├── .dockerignore
├── .env.example
├── .gitattributes
├── .gitignore
├── docker-compose.yml
├── Makefile
├── pyproject.toml                   # Shared Ruff and pytest configuration
└── README.md
```
