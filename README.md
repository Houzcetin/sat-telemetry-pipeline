# sat-telemetry-pipeline

A portfolio telemetry pipeline simulating a small fleet of Low Earth Orbit (LEO) satellites publishing structured telemetry packets to RabbitMQ for downstream ingestion, storage, and monitoring.

## Status: Phase 1

What currently exists:
- **`shared/` (`sat-schema`)**: Pydantic v2 `TelemetryPacket` schema (`schema_version = 1`), routing key helper, and stdlib JSON structured logging.
- **`simulator/`**: Circular LEO orbit and cylindrical eclipse simulator, stateful satellite telemetry and anomaly generator, and a resilient RabbitMQ topic publisher with exponential backoff reconnection.
- **Docker Compose stack**: RabbitMQ 4 (with Management UI), TimescaleDB/PostgreSQL 17 (provisioned for Phase 2), and the containerized simulator service.
- **Tests**: Unit tests for schema validation, orbital mechanics, and deterministic telemetry packet generation.

*Note: The full project README (architecture diagram, Phase 2 ingestor/storage, and Phase 3 API/UI) will be completed in Phase 3.*

## Quick start

1. Create a `.env` file from the example:
   ```bash
   cp .env.example .env
   ```
2. Start the stack:
   ```bash
   docker compose up -d --build
   ```
3. Open the RabbitMQ Management UI at `http://localhost:15672` and log in with `RABBITMQ_USER` / `RABBITMQ_PASSWORD` from `.env` (default `telemetry` / `change-me`).
4. Inspect the **`telemetry`** topic exchange under **Exchanges**, then open the **`telemetry.debug`** queue under **Queues and Streams** and click **Get messages** to view live JSON telemetry packets.

## Run tests locally

```bash
python -m venv .venv
# Activate the virtual environment (.venv/bin/activate on Linux/macOS or .venv\Scripts\activate on Windows)
pip install -e shared -e simulator pytest ruff
pytest
ruff check .
```
