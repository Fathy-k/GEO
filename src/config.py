"""
Typed configuration objects for the scraper.

Keeping all tunables in one place (rather than scattered magic numbers) makes
the system easy to read, test and extend. Everything is a plain dataclass so it
can be constructed from CLI args, a JSON file, or directly in code.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional

# ---------------------------------------------------------------------------
# Default rotating User-Agent pool. Using realistic, current desktop UAs helps
# the headless browser blend in with normal traffic.
# ---------------------------------------------------------------------------
DEFAULT_USER_AGENTS: List[str] = [
    (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
    (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
    (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36"
    ),
]


@dataclass
class SearchConfig:
    """Everything that describes *what* and *where* to search."""

    # What kind of business to look for, e.g. "restaurants", "dentists".
    query: str

    # Location targeting (any one of these strategies may be used):
    city: Optional[str] = None          # e.g. "Austin"
    area: Optional[str] = None          # e.g. "Downtown" / a neighbourhood
    latitude: Optional[float] = None    # explicit GPS center
    longitude: Optional[float] = None   # explicit GPS center
    radius_km: float = 5.0              # search radius (drives map zoom + filter)

    # Hard cap on how many place detail pages to visit.
    max_results: int = 60

    # When True, drop every business that already has a website.
    only_without_website: bool = True

    # When True, drop businesses that have no phone number.
    require_phone: bool = False


@dataclass
class BrowserConfig:
    """Everything that controls the headless browser + anti-bot behaviour."""

    headless: bool = True
    locale: str = "en-US"

    # Random viewport jitter range (width, height base + jitter handled later).
    viewport_width: int = 1366
    viewport_height: int = 900

    # Anti-bot timing: random sleep is drawn uniformly from [min, max] seconds.
    min_delay: float = 1.2
    max_delay: float = 3.5

    # Retry policy for flaky network / navigation steps.
    max_retries: int = 3
    retry_backoff: float = 2.0  # exponential backoff base (seconds)

    # Per-navigation timeout (milliseconds).
    nav_timeout_ms: int = 60_000

    # Rotating identity pool.
    user_agents: List[str] = field(default_factory=lambda: list(DEFAULT_USER_AGENTS))


@dataclass
class OutputConfig:
    """Where and how results are written to disk."""

    output_dir: str = "output"
    basename: str = "leads"   # final files: leads.csv / leads.xlsx
    write_csv: bool = True
    write_xlsx: bool = True
