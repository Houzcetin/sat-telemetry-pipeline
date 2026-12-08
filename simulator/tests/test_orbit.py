import pytest

from simulator.orbit import CircularOrbit, is_in_eclipse, orbital_period_s, position_at

TEST_ORBIT = CircularOrbit(
    alt_km=500.0,
    inclination_deg=51.6,
    raan_deg=0.0,
    phase_deg=0.0,
)


def test_orbital_period_at_500km() -> None:
    period_minutes = orbital_period_s(500.0) / 60.0
    assert 94.0 < period_minutes < 95.0


def test_altitude_stays_constant_over_a_day() -> None:
    for t_s in range(0, 86401, 600):
        _, _, alt_km = position_at(TEST_ORBIT, float(t_s))
        assert alt_km == pytest.approx(TEST_ORBIT.alt_km)


def test_latitude_never_exceeds_inclination() -> None:
    for step in range(500):
        t_s = step * (86400.0 / 500.0)
        lat_deg, _, _ = position_at(TEST_ORBIT, t_s)
        assert abs(lat_deg) <= TEST_ORBIT.inclination_deg + 1e-9


def test_longitude_always_in_half_open_range() -> None:
    for step in range(500):
        t_s = step * (86400.0 / 500.0)
        _, lon_deg, _ = position_at(TEST_ORBIT, t_s)
        assert -180.0 <= lon_deg < 180.0


def test_orbit_experiences_both_eclipse_and_sunlight_in_one_period() -> None:
    period_s = orbital_period_s(TEST_ORBIT.alt_km)
    samples = [is_in_eclipse(TEST_ORBIT, period_s * i / 200.0) for i in range(200)]

    assert any(samples)
    assert not all(samples)
