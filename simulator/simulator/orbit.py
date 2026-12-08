"""Pure orbital-mechanics helpers for simplified circular LEO orbits.

Model simplifications (kept intentionally simple for telemetry simulation):
- Spherical Earth with mean radius 6371 km (no WGS84 oblateness or J2 precession).
- Ideal circular two-body Keplerian orbits (no eccentricity or atmospheric drag).
- Prime meridian is aligned with the ECI +X axis at t = 0 and rotates at constant
  sidereal rate EARTH_ROTATION_RAD_S.
- Cylindrical Earth shadow with the Sun fixed along the ECI +X axis (no penumbra
  or seasonal Earth-Sun geometry).
"""

import math
from dataclasses import dataclass

EARTH_RADIUS_KM = 6371.0
MU_EARTH = 398600.4418  # km^3 / s^2
EARTH_ROTATION_RAD_S = 7.2921159e-5  # rad / s


@dataclass(frozen=True)
class CircularOrbit:
    """Parameters defining a circular Earth orbit."""

    alt_km: float
    inclination_deg: float
    raan_deg: float
    phase_deg: float


def orbital_period_s(alt_km: float) -> float:
    """Compute Keplerian orbital period (seconds) for a circular orbit at alt_km."""
    semi_major_axis_km = EARTH_RADIUS_KM + alt_km
    return 2.0 * math.pi * math.sqrt((semi_major_axis_km**3) / MU_EARTH)


def eci_position_km(orbit: CircularOrbit, t_s: float) -> tuple[float, float, float]:
    """Compute Earth-Centered Inertial (ECI) coordinates (x, y, z) in km at time t_s.

    Rotates a circular orbit vector in the orbital plane by inclination around X and
    then by RAAN around Z. Assumes a spherical Earth and unperturbed circular motion.
    """
    radius_km = EARTH_RADIUS_KM + orbit.alt_km
    period_s = orbital_period_s(orbit.alt_km)

    # Argument of latitude u = initial phase + mean motion * t
    u = math.radians(orbit.phase_deg) + 2.0 * math.pi * (t_s / period_s)
    inc = math.radians(orbit.inclination_deg)
    raan = math.radians(orbit.raan_deg)

    cos_u = math.cos(u)
    sin_u = math.sin(u)
    cos_inc = math.cos(inc)
    sin_inc = math.sin(inc)
    cos_raan = math.cos(raan)
    sin_raan = math.sin(raan)

    x = radius_km * (cos_raan * cos_u - sin_raan * sin_u * cos_inc)
    y = radius_km * (sin_raan * cos_u + cos_raan * sin_u * cos_inc)
    z = radius_km * (sin_u * sin_inc)
    return (x, y, z)


def position_at(orbit: CircularOrbit, t_s: float) -> tuple[float, float, float]:
    """Return geocentric (lat_deg, lon_deg, alt_km) at time t_s with lon in [-180, 180).

    Converts ECI coordinates to geocentric latitude/longitude by subtracting Earth's
    sidereal rotation angle (theta = EARTH_ROTATION_RAD_S * t_s). Assumes spherical
    Earth and Greenwich aligned with ECI +X at t = 0.
    """
    x, y, z = eci_position_km(orbit, t_s)
    radius_km = EARTH_RADIUS_KM + orbit.alt_km

    # Clamp z / r to [-1, 1] to avoid domain errors from floating-point rounding near poles.
    sin_lat = max(-1.0, min(1.0, z / radius_km))
    lat_deg = math.degrees(math.asin(sin_lat))

    # Subtract Earth's rotation from ECI right ascension to obtain ground-track longitude.
    lon_rad = math.atan2(y, x) - EARTH_ROTATION_RAD_S * t_s
    lon_deg = (math.degrees(lon_rad) + 180.0) % 360.0 - 180.0
    # Guard against float rounding where (-tiny) % 360.0 evaluates to 360.0 -> +180.0.
    if lon_deg >= 180.0:
        lon_deg -= 360.0

    return (lat_deg, lon_deg, orbit.alt_km)


def is_in_eclipse(orbit: CircularOrbit, t_s: float) -> bool:
    """Return True if the satellite is inside Earth's shadow cylinder at time t_s.

    Uses a cylindrical shadow model with the Sun fixed in the +X ECI direction:
    the satellite is in shadow when it is behind Earth (x < 0) and closer to the
    Earth-Sun axis than Earth's radius (sqrt(y^2 + z^2) < EARTH_RADIUS_KM).
    Ignores penumbra and seasonal Sun movement.
    """
    x, y, z = eci_position_km(orbit, t_s)
    return x < 0.0 and math.hypot(y, z) < EARTH_RADIUS_KM
