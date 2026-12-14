import logging
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

import psycopg
from fastapi import Depends, FastAPI, HTTPException, Path, Query, Request
from fastapi.responses import JSONResponse
from psycopg_pool import ConnectionPool, PoolTimeout
from pydantic import AwareDatetime

from api import repository
from api.config import Settings, load_settings
from api.models import HealthOut, PositionOut, SatelliteOut, TelemetryOut
from sat_schema.logging import configure_logging
from sat_schema.telemetry import Mode

logger = logging.getLogger(__name__)

SATELLITE_ID_PATTERN = r"^SAT-\d+$"


def _row_to_telemetry(row: dict[str, Any]) -> TelemetryOut:
    return TelemetryOut(
        satellite_id=row["satellite_id"],
        timestamp=row["time"],
        sequence=row["sequence"],
        schema_version=row["schema_version"],
        battery_voltage_v=row["battery_voltage_v"],
        battery_temp_c=row["battery_temp_c"],
        solar_current_a=row["solar_current_a"],
        cpu_temp_c=row["cpu_temp_c"],
        position=PositionOut(
            lat_deg=row["lat_deg"],
            lon_deg=row["lon_deg"],
            alt_km=row["alt_km"],
        ),
        mode=Mode(row["mode"]),
        anomalies=list(row["anomalies"]),
        received_at=row["received_at"],
    )


def get_conn(request: Request) -> Iterator[psycopg.Connection]:
    """Yield a pooled PostgreSQL connection for the duration of a single request."""
    pool: ConnectionPool = request.app.state.pool
    with pool.connection() as conn:
        yield conn


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    # Load settings inside lifespan so importing api.main does not require DATABASE_URL.
    settings = load_settings()
    configure_logging(service="api", level=settings.log_level)

    # autocommit=True avoids redundant BEGIN/ROLLBACK round-trips on read-only queries.
    pool = ConnectionPool(
        conninfo=settings.database_url,
        min_size=1,
        max_size=5,
        timeout=5.0,
        open=False,
        kwargs={"autocommit": True, "connect_timeout": 5},
    )
    pool.open()
    app.state.settings = settings
    app.state.pool = pool

    logger.info(
        "Started telemetry API",
        extra={
            "fields": {
                "default_limit": settings.api_default_limit,
                "max_limit": settings.api_max_limit,
            }
        },
    )
    try:
        yield
    finally:
        pool.close()
        logger.info("Stopped telemetry API")


def create_app() -> FastAPI:
    """Construct and configure the FastAPI application."""
    app = FastAPI(
        title="Satellite Telemetry API",
        version="0.3.0",
        description="Read-only REST API for querying satellite metadata and telemetry history.",
        lifespan=_lifespan,
    )

    # Plain def (not async def) endpoints let FastAPI run blocking psycopg calls in its threadpool.
    @app.get(
        "/health",
        response_model=HealthOut,
        tags=["health"],
        responses={503: {"model": HealthOut}},
    )
    def health(request: Request) -> HealthOut | JSONResponse:
        pool: ConnectionPool = request.app.state.pool
        try:
            with pool.connection(timeout=3.0) as conn:
                repository.ping(conn)
        except (psycopg.Error, PoolTimeout, OSError) as exc:
            logger.warning(
                "Health check database ping failed",
                extra={"fields": {"error": f"{type(exc).__name__}: {exc}"}},
            )
            return JSONResponse(
                status_code=503,
                content=HealthOut(status="degraded", database="unavailable").model_dump(),
            )
        return HealthOut(status="ok", database="ok")

    @app.get("/satellites", response_model=list[SatelliteOut], tags=["satellites"])
    def list_satellites(
        conn: Annotated[psycopg.Connection, Depends(get_conn)],
    ) -> list[SatelliteOut]:
        rows = repository.list_satellites(conn)
        return [SatelliteOut.model_validate(row) for row in rows]

    @app.get(
        "/satellites/{satellite_id}/telemetry/latest",
        response_model=TelemetryOut,
        tags=["telemetry"],
    )
    def get_latest_telemetry(
        satellite_id: Annotated[str, Path(pattern=SATELLITE_ID_PATTERN)],
        conn: Annotated[psycopg.Connection, Depends(get_conn)],
    ) -> TelemetryOut:
        row = repository.latest_telemetry(conn, satellite_id)
        if row is None:
            raise HTTPException(
                status_code=404,
                detail=f"No telemetry found for satellite {satellite_id!r}",
            )
        return _row_to_telemetry(row)

    @app.get(
        "/satellites/{satellite_id}/telemetry",
        response_model=list[TelemetryOut],
        tags=["telemetry"],
    )
    def get_telemetry_range(
        request: Request,
        satellite_id: Annotated[str, Path(pattern=SATELLITE_ID_PATTERN)],
        conn: Annotated[psycopg.Connection, Depends(get_conn)],
        start: Annotated[
            AwareDatetime | None,
            Query(
                alias="from",
                description="Inclusive window start (ISO-8601 timestamp with timezone).",
            ),
        ] = None,
        end: Annotated[
            AwareDatetime | None,
            Query(
                alias="to",
                description="Exclusive window end (ISO-8601 timestamp with timezone).",
            ),
        ] = None,
        limit: Annotated[
            int | None,
            Query(ge=1, description="Maximum number of telemetry rows to return."),
        ] = None,
    ) -> list[TelemetryOut]:
        settings: Settings = request.app.state.settings
        effective_limit = settings.api_default_limit if limit is None else limit
        if effective_limit > settings.api_max_limit:
            raise HTTPException(
                status_code=422,
                detail=f"limit must be <= {settings.api_max_limit}",
            )

        window_end = datetime.now(UTC) if end is None else end.astimezone(UTC)
        window_start = window_end - timedelta(hours=1) if start is None else start.astimezone(UTC)
        if window_start >= window_end:
            raise HTTPException(
                status_code=422,
                detail="'from' must be strictly earlier than 'to'",
            )

        if not repository.satellite_exists(conn, satellite_id):
            raise HTTPException(
                status_code=404,
                detail=f"Satellite {satellite_id!r} not found",
            )

        rows = repository.telemetry_range(
            conn,
            satellite_id,
            window_start,
            window_end,
            effective_limit,
        )
        return [_row_to_telemetry(row) for row in rows]

    return app


app = create_app()
