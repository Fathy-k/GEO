"""
DOM extraction for a single Google Maps *place* detail panel.

All Google-specific CSS selectors live here so that, when Google tweaks its
markup (it does, periodically), there is exactly one file to update. Each getter
tries several fallback selectors and degrades gracefully to ``None`` instead of
raising, which is what lets us "handle missing phone numbers" cleanly.

The functions take a Playwright ``Page`` but never navigate it - that is the
scraper's job. This separation keeps the parser easy to reason about.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional

from .utils import get_logger

log = get_logger()

# ---------------------------------------------------------------------------
# Selector catalogue. Lists are tried in order until one yields a value.
# ---------------------------------------------------------------------------
SELECTORS = {
    # Business name (the big H1 in the detail panel).
    "name": ["h1.DUwDvf", "h1.fontHeadlineLarge", 'div[role="main"] h1'],
    # Primary category button, e.g. "Coffee shop".
    "category": [
        "button[jsaction*='category']",
        "button.DkEaL",
        "div.fontBodyMedium span.DkEaL",
    ],
    # Address row (icon + text). The aria-label is prefixed with "Address: ".
    "address_button": ['button[data-item-id="address"]'],
    # Phone row. data-item-id looks like "phone:tel:+1 512-555-0100".
    "phone_button": ['button[data-item-id^="phone:tel:"]', "button[data-tooltip='Copy phone number']"],
    # Website link. Presence of this element == business HAS a website.
    "website_link": ['a[data-item-id="authority"]', "a[data-tooltip='Open website']"],
}


@dataclass
class Business:
    """A single harvested business record.

    ``website`` holds the URL when present; ``has_website`` is derived from it.
    The public CSV/XLSX only exposes the Yes/No flag, but we keep the raw URL
    internally for debugging and optional richer exports.
    """

    name: Optional[str] = None
    category: Optional[str] = None
    phone: Optional[str] = None
    address: Optional[str] = None
    website: Optional[str] = None
    maps_link: Optional[str] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None

    @property
    def has_website(self) -> bool:
        return bool(self.website and self.website.strip())

    def is_valid(self) -> bool:
        """A record is usable if we at least captured a name."""
        return bool(self.name and self.name.strip())


# ---------------------------------------------------------------------------
# Low-level helpers
# ---------------------------------------------------------------------------
def _first_text(page, selectors: List[str]) -> Optional[str]:
    """Return trimmed inner text of the first matching selector, else ``None``."""
    for selector in selectors:
        try:
            element = page.query_selector(selector)
            if element:
                text = (element.inner_text() or "").strip()
                if text:
                    return text
        except Exception:  # noqa: BLE001 - selector errors are non-fatal
            continue
    return None


def _first_attr(page, selectors: List[str], attribute: str) -> Optional[str]:
    """Return the given attribute of the first matching selector, else ``None``."""
    for selector in selectors:
        try:
            element = page.query_selector(selector)
            if element:
                value = element.get_attribute(attribute)
                if value:
                    return value.strip()
        except Exception:  # noqa: BLE001
            continue
    return None


def _strip_prefix(value: Optional[str], prefix: str) -> Optional[str]:
    """Remove a leading aria-label prefix such as ``"Address: "``."""
    if not value:
        return None
    if value.lower().startswith(prefix.lower()):
        return value[len(prefix):].strip()
    return value.strip()


# ---------------------------------------------------------------------------
# Field-level extractors
# ---------------------------------------------------------------------------
def extract_name(page) -> Optional[str]:
    return _first_text(page, SELECTORS["name"])


def extract_category(page) -> Optional[str]:
    return _first_text(page, SELECTORS["category"])


def extract_address(page) -> Optional[str]:
    """Prefer the cleaner aria-label value, fall back to inner text."""
    aria = _first_attr(page, SELECTORS["address_button"], "aria-label")
    address = _strip_prefix(aria, "Address: ")
    if address:
        return address
    return _first_text(page, SELECTORS["address_button"])


def extract_phone(page) -> Optional[str]:
    """Pull the phone from data-item-id (most reliable), then aria-label.

    Returns ``None`` when the listing simply has no phone number.
    """
    raw = _first_attr(page, ["button[data-item-id^='phone:tel:']"], "data-item-id")
    if raw and raw.startswith("phone:tel:"):
        return raw.replace("phone:tel:", "", 1).strip()

    aria = _first_attr(page, SELECTORS["phone_button"], "aria-label")
    phone = _strip_prefix(aria, "Phone: ")
    return phone or _first_text(page, SELECTORS["phone_button"])


def extract_website(page) -> Optional[str]:
    """Return the business website URL if the listing exposes one, else ``None``."""
    href = _first_attr(page, SELECTORS["website_link"], "href")
    if href:
        return href
    # Some layouts put the domain in the aria-label of the website button.
    aria = _first_attr(page, SELECTORS["website_link"], "aria-label")
    return _strip_prefix(aria, "Website: ")


def extract_business(page, maps_link: Optional[str] = None) -> Business:
    """Compose a full :class:`Business` record from the current detail page.

    Never raises on a missing field - it simply leaves that attribute ``None``.
    """
    business = Business(
        name=extract_name(page),
        category=extract_category(page),
        phone=extract_phone(page),
        address=extract_address(page),
        website=extract_website(page),
        maps_link=maps_link or page.url,
    )
    if not business.is_valid():
        log.debug("Skipping page with no extractable name: %s", business.maps_link)
    return business
