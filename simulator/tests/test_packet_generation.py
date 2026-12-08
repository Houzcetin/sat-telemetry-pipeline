import random
from datetime import UTC, datetime

from sat_schema.telemetry import TelemetryPacket
from simulator.orbit import CircularOrbit, is_in_eclipse
from simulator.satellite import SatelliteSimulator, build_fleet

FIXED_NOW = datetime(2026, 1, 1, 0, 0, 0, tzinfo=UTC)


def test_build_fleet_satellite_ids() -> None:
    fleet = build_fleet(3)
    assert [sat.satellite_id for sat in fleet] == ["SAT-1", "SAT-2", "SAT-3"]


def test_fleet_packets_validate_json_round_trip() -> None:
    fleet = build_fleet(3)
    rng = random.Random(42)

    for tick in range(5):
        for sat in fleet:
            packet = sat.next_packet(now=FIXED_NOW, t_s=float(tick * 60), rng=rng)
            raw_json = packet.model_dump_json()
            parsed = TelemetryPacket.model_validate_json(raw_json)
            assert parsed == packet


def test_solar_current_is_zero_in_eclipse() -> None:
    # Phase 180 deg with RAAN 0 places the satellite directly behind Earth along -X at t = 0.
    eclipse_orbit = CircularOrbit(
        alt_km=500.0,
        inclination_deg=51.6,
        raan_deg=0.0,
        phase_deg=180.0,
    )
    assert is_in_eclipse(eclipse_orbit, 0.0)

    sat = SatelliteSimulator(
        satellite_id="SAT-1",
        orbit=eclipse_orbit,
        anomaly_probability=0.0,
    )
    packet = sat.next_packet(now=FIXED_NOW, t_s=0.0, rng=random.Random(7))
    assert packet.solar_current_a == 0.0


def test_sequence_increases() -> None:
    sat = build_fleet(1)[0]
    rng = random.Random(123)

    sequences = [sat.next_packet(now=FIXED_NOW, t_s=float(i), rng=rng).sequence for i in range(5)]
    assert sequences == [0, 1, 2, 3, 4]


def test_anomaly_appears_when_probability_is_one() -> None:
    sat = build_fleet(1, anomaly_probability=1.0)[0]
    packet = sat.next_packet(now=FIXED_NOW, t_s=0.0, rng=random.Random(99))

    assert len(packet.anomalies) == 1
    assert packet.anomalies[0] in {"overheating", "battery_undervoltage"}
