"""
Google Maps "No-Website" lead scraper.

A modular, production-oriented scraping toolkit that searches a geographic
area on Google Maps and extracts local businesses that do **not** have a
website (a common lead-generation use case for web/marketing agencies).

Modules
-------
- ``config``   : Typed configuration (search params, browser, anti-bot).
- ``utils``    : Logging, retry decorator, random delays, haversine distance.
- ``geo``      : Geocoding (City/Area -> GPS), radius->zoom, URL builder.
- ``parser``   : Pure DOM-extraction helpers for a single place page.
- ``scraper``  : Playwright driver (launch, consent, infinite scroll).
- ``dedupe``   : Duplicate removal across collected records.
- ``exporter`` : CSV / XLSX export via pandas.
"""

__version__ = "1.0.0"
