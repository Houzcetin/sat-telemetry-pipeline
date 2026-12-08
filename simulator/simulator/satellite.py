import random
from datetime import datetime

from sat_schema.telemetry import Mode, Position, TelemetryPacket
from simulator.orbit import CircularOrbit, is_in_eclipse, position_at

ANOMALY_TYPES: tuple[str, ...] = ("overheating", "battery_undervoltage")


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


class SatelliteSimulator:
    """Stateful telemetry generator for a single simulated LEO satellite."""

    def __init__(
        self,
        satellite_id: str,
        orbit: CircularOrbit,
        anomaly_probability: float = 0.01,
        initial_soc: float = 0.85,
        initial_battery_temp_c: float = 20.0,
        initial_cpu_temp_c: float = 42.0,
    ) -> None:
        self.satellite_id = satellite_id
        self.orbit = orbit
        self.anomaly_probability = anomaly_probability

        self._battery_soc = _clamp(initial_soc, 0.0, 1.0)
        self._battery_temp_c = initial_battery_temp_c
        self._cpu_temp_c = initial_cpu_temp_c
        self._sequence = 0
        self._active_anomaly: str | None = None
        self._anomaly_ticks_remaining = 0

    def next_packet(self, now: datetime, t_s: float, rng: random.Random) -> TelemetryPacket:
        """Advance internal spacecraft state by one tick and return a validated TelemetryPacket."""
        lat_deg, lon_deg, alt_km = position_at(self.orbit, t_s)
        in_eclipse = is_in_eclipse(self.orbit, t_s)

        # Solar panels produce ~2 A with small sensor/attitude noise in sunlight, 0 A in shadow.
        if in_eclipse:
            solar_current_a = 0.0
            self._battery_soc = _clamp(self._battery_soc - 0.00025, 0.0, 1.0)
        else:
            solar_current_a = _clamp(2.0 + rng.gauss(0.0, 0.1), 0.0, 10.0)
            self._battery_soc = _clamp(self._battery_soc + 0.0004, 0.0, 1.0)

        # Simple 2S Li-ion pack model: ~6.6 V empty to ~8.4 V full.
        battery_voltage_v = 6.6 + 1.8 * self._battery_soc + rng.gauss(0.0, 0.03)

        # Relax temperatures toward cooler eclipse or warmer sunlit equilibrium.
        target_battery_temp_c = 5.0 if in_eclipse else 25.0
        target_cpu_temp_c = 30.0 if in_eclipse else 45.0
        self._battery_temp_c = _clamp(
            self._battery_temp_c
            + (target_battery_temp_c - self._battery_temp_c) * 0.02
            + rng.gauss(0.0, 0.15),
            -60.0,
            120.0,
        )
        self._cpu_temp_c = _clamp(
            self._cpu_temp_c + (target_cpu_temp_c - self._cpu_temp_c) * 0.03 + rng.gauss(0.0, 0.25),
            -60.0,
            150.0,
        )

        # Start a new multi-tick anomaly when none is active.
        if self._anomaly_ticks_remaining == 0 and rng.random() < self.anomaly_probability:
            self._active_anomaly = rng.choice(ANOMALY_TYPES)
            self._anomaly_ticks_remaining = rng.randint(5, 15)

        cpu_temp_c = self._cpu_temp_c
        anomalies: list[str] = []
        if self._anomaly_ticks_remaining > 0 and self._active_anomaly is not None:
            anomalies.append(self._active_anomaly)
            if self._active_anomaly == "overheating":
                cpu_temp_c += 40.0
            elif self._active_anomaly == "battery_undervoltage":
                battery_voltage_v -= 1.0 + rng.uniform(-0.1, 0.1)

            self._anomaly_ticks_remaining -= 1
            if self._anomaly_ticks_remaining == 0:
                self._active_anomaly = None

        # Clamp every sensor reading to the schema bounds before packet construction.
        battery_voltage_v = round(_clamp(battery_voltage_v, 0.0, 20.0), 3)
        battery_temp_c = round(_clamp(self._battery_temp_c, -60.0, 120.0), 2)
        solar_current_a = round(_clamp(solar_current_a, 0.0, 10.0), 3)
        cpu_temp_c = round(_clamp(cpu_temp_c, -60.0, 150.0), 2)

        if battery_voltage_v < 7.0:
            mode = Mode.SAFE
        elif in_eclipse:
            mode = Mode.ECLIPSE
        else:
            mode = Mode.NOMINAL

        sequence = self._sequence
        self._sequence += 1

        return TelemetryPacket(
            satellite_id=self.satellite_id,
            timestamp=now,
            sequence=sequence,
            battery_voltage_v=battery_voltage_v,
            battery_temp_c=battery_temp_c,
            solar_current_a=solar_current_a,
            cpu_temp_c=cpu_temp_c,
            position=Position(
                lat_deg=round(_clamp(lat_deg, -90.0, 90.0), 5),
                lon_deg=round(_clamp(lon_deg, -180.0, 180.0), 5),
                alt_km=round(_clamp(alt_km, 100.0, 2000.0), 3),
            ),
            mode=mode,
            anomalies=anomalies,
        )


def build_fleet(n: int, anomaly_probability: float = 0.01) -> list[SatelliteSimulator]:
    """Create n simulated satellites (SAT-1..SAT-N) distributed across distinct LEO orbits."""
    fleet: list[SatelliteSimulator] = []
    for index in range(n):
        satellite_id = f"SAT-{index + 1}"
        # Keep altitudes in 500..550 km and inclinations in 48..63 deg so every satellite
        # experiences both sunlight and eclipse on each orbit regardless of RAAN.
        orbit = CircularOrbit(
            alt_km=500.0 + (index * 15.0) % 51.0,
            inclination_deg=48.0 + (index * 5.0) % 16.0,
            raan_deg=(index * (360.0 / max(n, 1))) % 360.0,
            phase_deg=(index * 110.0) % 360.0,
        )
        fleet.append(
            SatelliteSimulator(
                satellite_id=satellite_id,
                orbit=orbit,
                anomaly_probability=anomaly_probability,
            )
        )
    return fleet
