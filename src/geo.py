"""
Geo helpers: turn a human location (City / Area) into GPS coordinates, convert a
radius in kilometres into a sensible Google Maps zoom level, and build the
search URL that centers the map exactly where we want it.

Geocoding uses OpenStreetMap's free Nominatim service (no API key). It is rate
limited, so we keep a polite delay and a descriptive User-Agent as required by
their usage policy.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Optional, Tuple
from urllib.parse import quote_plus

from geopy.extra.rate_limiter import RateLimiter
from geopy.geocoders import Nominatim

from .utils import get_logger

log = get_logger()

# A coordinate pattern like "@40.7128,-74.0060,14z" found inside Maps URLs.
_COORD_RE = re.compile(r"@(-?\d+\.\d+),(-?\d+\.\d+)")


@dataclass
class GeoPoint:
    """A resolved location with a human-readable label."""

    latitude: float
    longitude: float
    label: str = ""


def geocode_location(
    city: Optional[str] = None,
    area: Optional[str] = None,
    user_agent: str = "gmaps-no-website-scraper",
) -> GeoPoint:
    """Resolve a City and/or Area string to a :class:`GeoPoint`.

    The ``area`` and ``city`` are combined (``"Downtown, Austin"``) to improve
    geocoding precision. Raises ``ValueError`` if nothing resolves.
    """
    parts = [p for p in (area, city) if p]
    if not parts:
        raise ValueError("Provide at least a city or an area to geocode.")
    query = ", ".join(parts)

    geolocator = Nominatim(user_agent=user_agent, timeout=10)
    # RateLimiter enforces Nominatim's 1 request/second courtesy limit.
    geocode = RateLimiter(geolocator.geocode, min_delay_seconds=1.0, max_retries=2)

    log.info("Geocoding location: %s", query)
    location = geocode(query)
    if location is None:
        raise ValueError(f"Could not geocode location: {query!r}")

    log.info("Resolved %r -> (%.5f, %.5f)", query, location.latitude, location.longitude)
    return GeoPoint(location.latitude, location.longitude, label=location.address or query)


def resolve_center(
    *,
    latitude: Optional[float],
    longitude: Optional[float],
    city: Optional[str],
    area: Optional[str],
) -> GeoPoint:
    """Decide the map center from whatever the user supplied.

    Priority: explicit GPS coordinates win; otherwise we geocode city/area.
    """
    if latitude is not None and longitude is not None:
        return GeoPoint(latitude, longitude, label=f"{latitude:.5f},{longitude:.5f}")
    return geocode_location(city=city, area=area)


def radius_to_zoom(radius_km: float) -> int:
    """Map a search radius (km) to a Google Maps integer zoom level.

    Each doubling of the radius roughly drops the zoom by one. Empirically:
        ~0.5km -> 16, 1km -> 15, 2km -> 14, 5km -> ~13, 10km -> ~12, 50km -> ~9.
    Clamped to the range Maps actually supports.
    """
    radius_km = max(radius_km, 0.1)
    zoom = round(15 - math.log2(radius_km))
    return max(3, min(18, zoom))


def build_search_url(query: str, center: GeoPoint, radius_km: float) -> str:
    """Construct the Google Maps search URL centered on ``center``.

    Format: ``/maps/search/<query>/@<lat>,<lng>,<zoom>z`` plus an English/hl
    hint. The map viewport (driven by zoom) is what scopes the results area.
    """
    zoom = radius_to_zoom(radius_km)
    encoded = quote_plus(query.strip())
    return (
        f"https://www.google.com/maps/search/{encoded}/"
        f"@{center.latitude},{center.longitude},{zoom}z?hl=en"
    )


def parse_coords_from_url(url: str) -> Optional[Tuple[float, float]]:
    """Extract the first ``@lat,lng`` pair from a Google Maps place URL.

    Returns ``None`` if the URL has no embedded coordinates. Used for radius
    filtering of individual places via the haversine distance.
    """
    match = _COORD_RE.search(url or "")
    if not match:
        return None
    return float(match.group(1)), float(match.group(2))
