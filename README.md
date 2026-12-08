# sat-telemetry-pipeline

A portfolio telemetry pipeline simulating a small fleet of Low Earth Orbit (LEO) satellites publishing structured telemetry packets to RabbitMQ and ingesting them into TimescaleDB for downstream querying and monitoring.

## Status: Phase 2

What currently exists:
- **`shared/` (`sat-schema`)**: Pydantic v2 `TelemetryPacket` schema (`schema_version = 1`), routing key helper, and stdlib JSON structured logging.
- **`simulator/`**: Circular LEO orbit and cylindrical eclipse simulator, stateful satellite telemetry and anomaly generator, and a resilient RabbitMQ topic publisher (the Phase 1 debug queue has been removed now that the ingestor exists).
- **`ingestor/`**: Consumes `telemetry.#` from RabbitMQ (`telemetry.ingest`), validates every packet with `sat-schema`, and persists satellite metadata and telemetry into TimescaleDB.
  - **Dead-letter queue (DLQ)**: Invalid UTF-8, malformed JSON, or schema-invalid payloads are rejected (`basic_nack(requeue=False)`) and routed via `telemetry.dlx` to `telemetry.dead` so poison messages never block the pipeline.
  - **At-least-once delivery (ack-after-commit)**: Messages are acknowledged only after the PostgreSQL transaction commits. If the ingestor crashes between commit and ack—or loses database connectivity and closes the AMQP channel—RabbitMQ redelivers the message and the `UNIQUE (satellite_id, time, sequence)` constraint makes duplicates harmless no-ops.
- **`db/init/001_schema.sql`**: Idempotent TimescaleDB schema defining `satellites`, the `telemetry` hypertable, and the `(satellite_id, time DESC)` index.
- **Docker Compose stack**: RabbitMQ 4 (Management UI), TimescaleDB/PostgreSQL 17 (with init SQL mounted), `simulator`, and `ingestor`.

*Note: The full project README (architecture diagram, API, and frontend/monitoring dashboard) will be completed in Phase 3.*

## Quick start

> **Upgrading from Phase 1?** Run `docker compose down -v` once before starting Phase 2. PostgreSQL only runs `/docker-entrypoint-initdb.d` scripts on an empty data volume.

1. Create a `.env` file from the example:
   ```bash
   cp .env.example .env
   ```
2. Start the stack:
   ```bash
   docker compose up -d --build
   ```
3. Inspect stored telemetry in PostgreSQL:
   ```bash
   docker compose exec postgres psql -U telemetry -d telemetry -c "select satellite_id, count(*) from telemetry group by 1"
   ```
4. Optionally open the RabbitMQ Management UI at `http://localhost:15672` (default `telemetry` / `change-me` from `.env`) to inspect the `telemetry` exchange, `telemetry.ingest` queue, and `telemetry.dead` dead-letter queue.

## Run tests locally

### Unit tests and linting

```bash
python -m venv .venv
# Activate the virtual environment (.venv/bin/activate on Linux/macOS or .venv\Scripts\activate on Windows)
pip install -e shared -e simulator -e ingestor pytest ruff
pytest
ruff check .
```

### Database integration tests

`ingestor/tests/test_db.py` is skipped automatically when `TEST_DATABASE_URL` is unset. To run it against the local Docker Compose PostgreSQL instance:

1. Create a separate `telemetry_test` database (do not point tests at the main `telemetry` database—the test fixture drops tables):
   ```bash
   docker compose exec postgres createdb -U telemetry telemetry_test
   ```
2. Set `TEST_DATABASE_URL` and run `pytest`:
   ```bash
   # Linux/macOS
   TEST_DATABASE_URL=postgresql://telemetry:change-me@127.0.0.1:5432/telemetry_test pytest

   # PowerShell (Windows)
   $env:TEST_DATABASE_URL="postgresql://telemetry:change-me@127.0.0.1:5432/telemetry_test"; pytest
   ```

> Use `127.0.0.1` rather than `localhost`: on Windows, `localhost` resolves to IPv6 first and each connection waits for a timeout before falling back, making the tests ~60× slower.

## Known limitations (Phase 2)

- **Messages published before the ingest queue exists are dropped.** RabbitMQ discards a message published to an exchange when no queue is bound to its routing key. On a fresh start the simulator can publish its first packet (sequence 0) before the ingestor has declared `telemetry.ingest`. Possible fixes: declare the queue topology from a single place that runs before both services (e.g. a RabbitMQ definitions file), or publish with `mandatory=True` and handle returned messages.
- **Publisher has no confirms.** The simulator does not use publisher confirms, so a packet sent at the exact moment the broker goes down can be lost. Packets that fail visibly are retried once after reconnecting.
