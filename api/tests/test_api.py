import os
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import psycopg
import pytest
from fastapi.testclient import TestClient

from api.main import create_app

TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL")
if not TEST_DATABASE_URL:
    pytest.skip("TEST_DATABASE_URL is not set", allow_module_level=True)

SCHEMA_PATH = Path(__file__).resolve().parents[2] / "db" / "init" / "001_schema.sql"


def _seed_database(conn: psycopg.Connection) -> None:
    t0 = datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC)
    t1 = datetime(2026, 1, 1, 12, 1, 0, tzinfo=UTC)
    t2 = datetime(2026, 1, 1, 12, 2, 0, tzinfo=UTC)
    t3 = datetime(2026, 1, 1, 12, 5, 0, tzinfo=UTC)

    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO satellites (id, first_seen, last_seen) VALUES (%s, %s, %s), (%s, %s, %s)",
            ("SAT-1", t0, t3, "SAT-2", t0, t0),
        )
        rows = [
            (t0, "SAT-1", 0, 1, 8.1, 22.0, 2.0, 44.0, 10.0, -20.0, 520.0, "NOMINAL", []),
            (t1, "SAT-1", 1, 1, 8.0, 21.5, 2.1, 45.0, 11.0, -19.0, 520.0, "NOMINAL", []),
            (t2, "SAT-1", 2, 1, 7.8, 18.0, 0.0, 38.0, 12.0, -18.0, 520.0, "ECLIPSE", []),
            (
                t3,
                "SAT-1",
                3,
                1,
                7.9,
                20.0,
                1.9,
                84.0,
                13.0,
                -17.0,
                520.0,
                "NOMINAL",
                ["overheating"],
            ),
            (t0, "SAT-2", 0, 1, 8.2, 23.0, 2.0, 43.0, -15.0, 40.0, 535.0, "NOMINAL", []),
        ]
        cur.executemany(
            """
            INSERT INTO telemetry (
                time, satellite_id, sequence, schema_version,
                battery_voltage_v, battery_temp_c, solar_current_a, cpu_temp_c,
                lat_deg, lon_deg, alt_km, mode, anomalies
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            rows,
        )


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    assert TEST_DATABASE_URL is not None
    with psycopg.connect(TEST_DATABASE_URL, autocommit=False) as conn:
        conn.execute("DROP TABLE IF EXISTS telemetry, satellites CASCADE")
        conn.execute(SCHEMA_PATH.read_text(encoding="utf-8"))
        _seed_database(conn)
        conn.commit()

    monkeypatch.setenv("DATABASE_URL", TEST_DATABASE_URL)
    with TestClient(create_app()) as test_client:
        yield test_client


def test_health_ok(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}


def test_list_satellites(client: TestClient) -> None:
    response = client.get("/satellites")
    assert response.status_code == 200
    body = response.json()
    assert [sat["id"] for sat in body] == ["SAT-1", "SAT-2"]


def test_latest_telemetry_returns_newest_row(client: TestClient) -> None:
    response = client.get("/satellites/SAT-1/telemetry/latest")
    assert response.status_code == 200
    body = response.json()
    assert body["satellite_id"] == "SAT-1"
    assert body["sequence"] == 3
    assert body["anomalies"] == ["overheating"]
    assert body["position"] == {"lat_deg": 13.0, "lon_deg": -17.0, "alt_km": 520.0}


def test_unknown_satellite_returns_404(client: TestClient) -> None:
    assert client.get("/satellites/SAT-99/telemetry/latest").status_code == 404
    assert client.get("/satellites/SAT-99/telemetry").status_code == 404


def test_invalid_satellite_id_returns_422(client: TestClient) -> None:
    assert client.get("/satellites/foo/telemetry/latest").status_code == 422
    assert client.get("/satellites/foo/telemetry").status_code == 422


def test_telemetry_range_filters_window_newest_first(client: TestClient) -> None:
    response = client.get(
        "/satellites/SAT-1/telemetry",
        params={
            "from": "2026-01-01T12:01:00Z",
            "to": "2026-01-01T12:05:00Z",
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert [row["sequence"] for row in body] == [2, 1]


def test_telemetry_range_respects_limit(client: TestClient) -> None:
    response = client.get(
        "/satellites/SAT-1/telemetry",
        params={
            "from": "2026-01-01T12:00:00Z",
            "to": "2026-01-01T12:06:00Z",
            "limit": 2,
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert [row["sequence"] for row in body] == [3, 2]


def test_telemetry_range_from_gte_to_returns_422(client: TestClient) -> None:
    equal = client.get(
        "/satellites/SAT-1/telemetry",
        params={
            "from": "2026-01-01T12:01:00Z",
            "to": "2026-01-01T12:01:00Z",
        },
    )
    inverted = client.get(
        "/satellites/SAT-1/telemetry",
        params={
            "from": "2026-01-01T12:05:00Z",
            "to": "2026-01-01T12:01:00Z",
        },
    )
    assert equal.status_code == 422
    assert inverted.status_code == 422


def test_telemetry_range_limit_zero_returns_422(client: TestClient) -> None:
    response = client.get("/satellites/SAT-1/telemetry", params={"limit": 0})
    assert response.status_code == 422


def test_telemetry_range_naive_datetime_returns_422(client: TestClient) -> None:
    response = client.get(
        "/satellites/SAT-1/telemetry",
        params={"from": "2026-01-01T12:00:00"},
    )
    assert response.status_code == 422
