"""
Cross-cutting helpers: logging, retry-with-backoff, randomized delays and the
haversine great-circle distance used for radius filtering.

These are intentionally dependency-free (pure stdlib) so they are trivial to
unit test without a browser or the network.
"""

from __future__ import annotations

import functools
import logging
import math
import random
import time
from typing import Callable, Tuple, TypeVar

T = TypeVar("T")

# Earth's mean radius in kilometres (used by the haversine formula).
EARTH_RADIUS_KM = 6371.0088


# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
def get_logger(name: str = "gmaps_scraper", level: int = logging.INFO) -> logging.Logger:
    """Return a configured, idempotent module logger.

    Re-calling this never attaches duplicate handlers, so it is safe to call
    from every module.
    """
    logger = logging.getLogger(name)
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(
            logging.Formatter(
                fmt="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
                datefmt="%H:%M:%S",
            )
        )
        logger.addHandler(handler)
        logger.setLevel(level)
        logger.propagate = False
    return logger


# ---------------------------------------------------------------------------
# Anti-bot timing
# ---------------------------------------------------------------------------
def random_delay(min_seconds: float = 1.0, max_seconds: float = 3.0) -> float:
    """Sleep a random amount in ``[min_seconds, max_seconds]``.

    Randomized pacing makes the automation traffic look less robotic and helps
    avoid rate-limiting. Returns the slept duration (handy for logging/tests).
    """
    if max_seconds < min_seconds:
        min_seconds, max_seconds = max_seconds, min_seconds
    duration = random.uniform(min_seconds, max_seconds)
    time.sleep(duration)
    return duration


def jitter(base: int, spread: int = 60) -> int:
    """Return ``base`` plus a small random integer jitter (e.g. viewport size)."""
    return base + random.randint(0, max(0, spread))


# ---------------------------------------------------------------------------
# Retry with exponential backoff
# ---------------------------------------------------------------------------
def retry(
    max_attempts: int = 3,
    backoff: float = 2.0,
    exceptions: Tuple[type[BaseException], ...] = (Exception,),
    logger: logging.Logger | None = None,
) -> Callable[[Callable[..., T]], Callable[..., T]]:
    """Decorator that retries a callable with exponential backoff + jitter.

    Parameters
    ----------
    max_attempts: total tries before giving up (>=1).
    backoff:      base in seconds; attempt *n* waits ``backoff ** (n-1)`` + jitter.
    exceptions:   exception types that should trigger a retry.
    logger:       optional logger for warnings.
    """
    log = logger or get_logger()

    def decorator(func: Callable[..., T]) -> Callable[..., T]:
        @functools.wraps(func)
        def wrapper(*args, **kwargs) -> T:
            last_exc: BaseException | None = None
            for attempt in range(1, max_attempts + 1):
                try:
                    return func(*args, **kwargs)
                except exceptions as exc:  # noqa: PERF203 - readability over micro-perf
                    last_exc = exc
                    if attempt == max_attempts:
                        break
                    wait = backoff ** (attempt - 1) + random.uniform(0, 1)
                    log.warning(
                        "%s failed (attempt %d/%d): %s -> retrying in %.1fs",
                        func.__name__,
                        attempt,
                        max_attempts,
                        exc,
                        wait,
                    )
                    time.sleep(wait)
            # Exhausted all attempts.
            assert last_exc is not None
            raise last_exc

        return wrapper

    return decorator


# ---------------------------------------------------------------------------
# Geospatial math
# ---------------------------------------------------------------------------
def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance (km) between two WGS-84 points.

    Used to keep only the places that actually fall inside the requested
    radius, since Google Maps' viewport-based results can spill outside it.
    """
    rlat1, rlon1, rlat2, rlon2 = map(math.radians, (lat1, lon1, lat2, lon2))
    dlat = rlat2 - rlat1
    dlon = rlon2 - rlon1
    a = math.sin(dlat / 2) ** 2 + math.cos(rlat1) * math.cos(rlat2) * math.sin(dlon / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(a))
