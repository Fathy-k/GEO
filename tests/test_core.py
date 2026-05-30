"""
Unit tests for the pure (no browser / no network) logic:
geo math, URL building, dedupe and export.

Run with:  pytest -q
"""

from __future__ import annotations

import os

import pandas as pd

from src.dedupe import remove_duplicates
from src.exporter import COLUMNS, export, to_dataframe
from src.geo import GeoPoint, build_search_url, parse_coords_from_url, radius_to_zoom
from src.parser import Business
from src.utils import haversine_km


# --------------------------- geo ---------------------------
def test_radius_to_zoom_monotonic_and_clamped():
    # Smaller radius => larger (more zoomed in) value; clamped to [3, 18].
    assert radius_to_zoom(1) > radius_to_zoom(10)
    assert 3 <= radius_to_zoom(0.01) <= 18
    assert 3 <= radius_to_zoom(99999) <= 18
    assert radius_to_zoom(1) == 15


def test_build_search_url_contains_center_and_query():
    center = GeoPoint(40.7128, -74.0060, "NYC")
    url = build_search_url("coffee shops", center, radius_km=2)
    assert "coffee+shops" in url
    assert "@40.7128,-74.006" in url
    assert url.startswith("https://www.google.com/maps/search/")


def test_parse_coords_from_url():
    url = "https://www.google.com/maps/place/Foo/@40.5,-73.9,17z/data=!3m1"
    assert parse_coords_from_url(url) == (40.5, -73.9)
    assert parse_coords_from_url("https://example.com") is None


def test_haversine_known_distance():
    # NYC -> LA is ~3936 km; allow generous tolerance.
    d = haversine_km(40.7128, -74.0060, 34.0522, -118.2437)
    assert 3900 < d < 4000


# --------------------------- dedupe ---------------------------
def test_remove_duplicates_by_placeid_and_fingerprint():
    a = Business(name="Joe's Cafe", address="1 Main St",
                 maps_link="https://maps.google.com/?q=x!1sABC:0x1")
    a_dup = Business(name="Joe's Cafe", address="1 Main St",
                     maps_link="https://maps.google.com/?q=y!1sABC:0x1")  # same place id
    b = Business(name="Tea House", address="2 Oak Ave", maps_link="https://m/none")
    b_dup = Business(name="tea house", address="2 oak ave!", maps_link="https://m/none2")  # same fingerprint

    unique = remove_duplicates([a, a_dup, b, b_dup])
    assert len(unique) == 2


# --------------------------- exporter ---------------------------
def test_to_dataframe_schema_and_website_flag():
    records = [
        Business(name="No Site Clinic", category="Clinic", phone="+1 555",
                 address="3 Elm", website=None, maps_link="https://m/1"),
        Business(name="Has Site Gym", category="Gym", phone=None,
                 address="4 Fir", website="https://gym.example", maps_link="https://m/2"),
    ]
    df = to_dataframe(records)
    assert list(df.columns) == COLUMNS
    assert df.loc[0, "Website Exists"] == "No"
    assert df.loc[1, "Website Exists"] == "Yes"
    assert df.loc[1, "Phone Number"] == ""  # missing phone -> blank, not crash


def test_export_writes_files(tmp_path):
    records = [Business(name="X", category="Cafe", address="5 St", maps_link="https://m/x")]
    paths = export(records, output_dir=str(tmp_path), basename="t", write_csv=True, write_xlsx=True)
    assert len(paths) == 2
    assert all(os.path.exists(p) for p in paths)
    # CSV round-trips with the canonical header.
    df = pd.read_csv(os.path.join(str(tmp_path), "t.csv"))
    assert list(df.columns) == COLUMNS
