"""
Duplicate removal.

Google Maps frequently surfaces the same business under slightly different URLs
or repeated cards while scrolling. We dedupe with a layered key:

1. The Maps place identity (the ``/place/.../data=...`` segment) when available.
2. Otherwise a normalized ``name|address`` fingerprint.

Order is preserved (first occurrence wins) so the highest-ranked result stays.
"""

from __future__ import annotations

import re
from typing import Iterable, List

from .parser import Business
from .utils import get_logger

log = get_logger()

_WHITESPACE_RE = re.compile(r"\s+")


def _normalize(text: str | None) -> str:
    """Lowercase, collapse whitespace and strip punctuation for fuzzy matching."""
    if not text:
        return ""
    text = text.lower().strip()
    text = re.sub(r"[^\w\s]", "", text)        # drop punctuation
    return _WHITESPACE_RE.sub(" ", text)


def _identity_key(business: Business) -> str:
    """Best available stable key for a business."""
    # Prefer the place id embedded in the Maps URL ("...!1s0x...:0x...").
    if business.maps_link:
        match = re.search(r"!1s([^!?]+)", business.maps_link)
        if match:
            return f"placeid::{match.group(1)}"
    # Fallback fingerprint.
    return f"fp::{_normalize(business.name)}|{_normalize(business.address)}"


def remove_duplicates(businesses: Iterable[Business]) -> List[Business]:
    """Return a de-duplicated list, preserving first-seen order."""
    seen: set[str] = set()
    unique: List[Business] = []
    for business in businesses:
        key = _identity_key(business)
        if key in seen:
            continue
        seen.add(key)
        unique.append(business)

    removed = 0
    if isinstance(businesses, list):
        removed = len(businesses) - len(unique)
    log.info("Deduplicated: kept %d unique records (removed %d).", len(unique), removed)
    return unique
