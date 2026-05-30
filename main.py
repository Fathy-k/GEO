#!/usr/bin/env python3
"""
Command-line entry point for the Google Maps "No-Website" lead scraper.

Pipeline
--------
1. Parse CLI arguments into typed config objects.
2. Resolve the search center (explicit GPS, or geocode City/Area).
3. Drive the headless browser to scrape the area.
4. Deduplicate, then filter to businesses without a website.
5. Export the results to CSV / XLSX and print a summary.

Examples
--------
# By city + business type:
python main.py --query "dentists" --city "Austin" --radius 5

# By neighbourhood/area within a city:
python main.py --query "cafes" --area "Soho" --city "London" --radius 2

# By explicit GPS coordinates + radius:
python main.py --query "gyms" --lat 40.7128 --lng -74.0060 --radius 3 --max-results 80

# Show the browser window (debugging):
python main.py --query "pharmacies" --city "Lisbon" --no-headless
"""

from __future__ import annotations

import argparse
import sys

from src.config import BrowserConfig, OutputConfig, SearchConfig
from src.dedupe import remove_duplicates
from src.exporter import export
from src.geo import resolve_center
from src.parser import Business
from src.scraper import GoogleMapsScraper
from src.utils import get_logger

log = get_logger()


def build_arg_parser() -> argparse.ArgumentParser:
    """Define the CLI surface. Grouped for readability in --help output."""
    parser = argparse.ArgumentParser(
        prog="gmaps-no-website-scraper",
        description="Scrape Google Maps for local businesses that do NOT have a website.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )

    # --- What to search ---------------------------------------------------
    what = parser.add_argument_group("search")
    what.add_argument(
        "--query", "-q", required=True,
        help="Business type to search, e.g. 'restaurants', 'clinics', 'gyms'.",
    )
    what.add_argument(
        "--max-results", "-n", type=int, default=60,
        help="Maximum number of place pages to visit.",
    )

    # --- Where to search (location targeting) ----------------------------
    where = parser.add_argument_group("location (use City/Area OR GPS)")
    where.add_argument("--city", help="City name, e.g. 'Austin'.")
    where.add_argument("--area", help="Neighbourhood/area, e.g. 'Downtown'.")
    where.add_argument("--lat", type=float, help="Latitude of the search center.")
    where.add_argument("--lng", type=float, help="Longitude of the search center.")
    where.add_argument(
        "--radius", "-r", type=float, default=5.0,
        help="Search radius in kilometres (drives map zoom + distance filter).",
    )

    # --- Filtering --------------------------------------------------------
    flt = parser.add_argument_group("filtering")
    flt.add_argument(
        "--include-with-website", action="store_true",
        help="Keep ALL businesses (do not drop ones that have a website).",
    )
    flt.add_argument(
        "--require-phone", action="store_true",
        help="Drop businesses that have no phone number.",
    )

    # --- Browser / anti-bot ----------------------------------------------
    browser = parser.add_argument_group("browser")
    browser.add_argument(
        "--no-headless", dest="headless", action="store_false",
        help="Show the browser window (useful for debugging).",
    )
    browser.set_defaults(headless=True)
    browser.add_argument("--min-delay", type=float, default=1.2, help="Min random delay (s).")
    browser.add_argument("--max-delay", type=float, default=3.5, help="Max random delay (s).")
    browser.add_argument("--max-retries", type=int, default=3, help="Navigation retry attempts.")

    # --- Output -----------------------------------------------------------
    out = parser.add_argument_group("output")
    out.add_argument("--output-dir", default="output", help="Directory for result files.")
    out.add_argument("--basename", default="leads", help="Output filename (without extension).")
    out.add_argument("--no-csv", dest="write_csv", action="store_false", help="Skip CSV export.")
    out.add_argument("--no-xlsx", dest="write_xlsx", action="store_false", help="Skip XLSX export.")
    out.set_defaults(write_csv=True, write_xlsx=True)

    return parser


def validate_location(args: argparse.Namespace, parser: argparse.ArgumentParser) -> None:
    """Ensure the user gave a usable location target."""
    has_gps = args.lat is not None and args.lng is not None
    has_named = bool(args.city or args.area)
    if not (has_gps or has_named):
        parser.error("Provide a location: either --city/--area OR both --lat and --lng.")
    if (args.lat is None) ^ (args.lng is None):
        parser.error("--lat and --lng must be supplied together.")


def filter_results(businesses: list[Business], search: SearchConfig) -> list[Business]:
    """Apply website / phone filters according to the search config."""
    filtered = businesses
    if search.only_without_website:
        filtered = [b for b in filtered if not b.has_website]
    if search.require_phone:
        filtered = [b for b in filtered if b.phone]
    return filtered


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    validate_location(args, parser)

    # Assemble typed configs from CLI args.
    search = SearchConfig(
        query=args.query,
        city=args.city,
        area=args.area,
        latitude=args.lat,
        longitude=args.lng,
        radius_km=args.radius,
        max_results=args.max_results,
        only_without_website=not args.include_with_website,
        require_phone=args.require_phone,
    )
    browser_cfg = BrowserConfig(
        headless=args.headless,
        min_delay=args.min_delay,
        max_delay=args.max_delay,
        max_retries=args.max_retries,
    )
    output_cfg = OutputConfig(
        output_dir=args.output_dir,
        basename=args.basename,
        write_csv=args.write_csv,
        write_xlsx=args.write_xlsx,
    )

    # 1) Resolve the geographic center.
    try:
        center = resolve_center(
            latitude=search.latitude,
            longitude=search.longitude,
            city=search.city,
            area=search.area,
        )
    except Exception as exc:  # noqa: BLE001
        log.error("Failed to resolve location: %s", exc)
        return 2

    log.info("Search center: %s (%.5f, %.5f)", center.label, center.latitude, center.longitude)

    # 2) Scrape.
    try:
        with GoogleMapsScraper(browser_cfg) as scraper:
            raw = scraper.scrape(search, center)
    except Exception as exc:  # noqa: BLE001
        log.error("Scraping failed: %s", exc)
        return 1

    # 3) Dedupe -> 4) filter.
    unique = remove_duplicates(raw)
    final = filter_results(unique, search)

    log.info(
        "Summary: scraped=%d, unique=%d, kept=%d (%s)",
        len(raw), len(unique), len(final),
        "no-website only" if search.only_without_website else "all",
    )

    if not final:
        log.warning("No matching businesses found. Try a larger --radius or different --query.")
        return 0

    # 5) Export.
    paths = export(
        final,
        output_dir=output_cfg.output_dir,
        basename=output_cfg.basename,
        write_csv=output_cfg.write_csv,
        write_xlsx=output_cfg.write_xlsx,
    )
    print("\nDone. Files written:")
    for path in paths:
        print(f"  - {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
