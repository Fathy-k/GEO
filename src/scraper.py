"""
The Playwright driver: launches a stealth-tuned headless Chromium, opens the
Google Maps search for a geo-targeted query, exhausts the infinite-scroll
results feed, then visits each place to extract its details.

Design notes
------------
* Uses the **sync** Playwright API for linear, easy-to-follow scraping logic.
* Anti-bot: rotating User-Agent, automation flags masked, randomized delays,
  human-like viewport, and retry-with-backoff on navigation.
* Two-phase strategy (collect links -> visit each) is more robust than clicking
  cards in place, and lets us dedupe URLs before doing expensive detail visits.
* The class is a context manager so the browser is always cleaned up.
"""

from __future__ import annotations

import random
from typing import List, Optional, Set

from playwright.sync_api import Browser, BrowserContext, Page, sync_playwright
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

from .config import BrowserConfig, SearchConfig
from .geo import GeoPoint, build_search_url, parse_coords_from_url
from .parser import Business, extract_business
from .utils import get_logger, haversine_km, jitter, random_delay

log = get_logger()

# Selector for the scrollable results list and the individual result links.
FEED_SELECTOR = 'div[role="feed"]'
RESULT_LINK_SELECTOR = "a.hfpxzc"
# Text that Google appends once the result list is fully loaded.
END_OF_LIST_TEXT = "You've reached the end of the list"

# Init script that hides the most obvious "I am automation" tells.
STEALTH_INIT_SCRIPT = """
Object.defineProperty(navigator, 'webdriver', {get: () => undefined});
Object.defineProperty(navigator, 'languages', {get: () => ['en-US', 'en']});
Object.defineProperty(navigator, 'plugins', {get: () => [1, 2, 3, 4, 5]});
window.chrome = { runtime: {} };
"""


class GoogleMapsScraper:
    """High-level scraper. Use as a context manager.

    Example
    -------
    >>> with GoogleMapsScraper(browser_cfg) as scraper:
    ...     results = scraper.scrape(search_cfg, center)
    """

    def __init__(self, browser_config: Optional[BrowserConfig] = None) -> None:
        self.cfg = browser_config or BrowserConfig()
        self._pw = None
        self._browser: Optional[Browser] = None
        self._context: Optional[BrowserContext] = None
        self._page: Optional[Page] = None

    # ------------------------------------------------------------------ #
    # Context-manager lifecycle
    # ------------------------------------------------------------------ #
    def __enter__(self) -> "GoogleMapsScraper":
        self.start()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

    def start(self) -> None:
        """Launch Chromium and open a configured, stealthy browser context."""
        self._pw = sync_playwright().start()
        self._browser = self._pw.chromium.launch(
            headless=self.cfg.headless,
            args=[
                "--disable-blink-features=AutomationControlled",
                "--no-sandbox",
                "--disable-dev-shm-usage",
                "--disable-gpu",
                "--start-maximized",
            ],
        )
        user_agent = random.choice(self.cfg.user_agents)
        self._context = self._browser.new_context(
            user_agent=user_agent,
            locale=self.cfg.locale,
            viewport={
                "width": jitter(self.cfg.viewport_width, 80),
                "height": jitter(self.cfg.viewport_height, 80),
            },
            # A sane timezone/permission profile looks more human.
            timezone_id="America/Chicago",
        )
        self._context.add_init_script(STEALTH_INIT_SCRIPT)
        self._page = self._context.new_page()
        self._page.set_default_timeout(self.cfg.nav_timeout_ms)
        log.info("Browser started (headless=%s, ua=%s...)", self.cfg.headless, user_agent[:30])

    def close(self) -> None:
        """Tear down browser resources, swallowing shutdown noise."""
        for closer in (self._context, self._browser):
            try:
                if closer:
                    closer.close()
            except Exception:  # noqa: BLE001
                pass
        try:
            if self._pw:
                self._pw.stop()
        except Exception:  # noqa: BLE001
            pass
        log.info("Browser closed.")

    # ------------------------------------------------------------------ #
    # Navigation helpers
    # ------------------------------------------------------------------ #
    def _goto(self, url: str) -> None:
        """Navigate with retry/backoff (wraps page.goto)."""
        assert self._page is not None
        attempts = self.cfg.max_retries
        for attempt in range(1, attempts + 1):
            try:
                self._page.goto(url, wait_until="domcontentloaded")
                return
            except PlaywrightTimeoutError as exc:
                if attempt == attempts:
                    raise
                wait = self.cfg.retry_backoff ** (attempt - 1) + random.uniform(0, 1)
                log.warning("goto failed (%d/%d): %s -> retry in %.1fs", attempt, attempts, exc, wait)
                random_delay(wait, wait + 1)

    def _handle_consent(self) -> None:
        """Accept Google's cookie/consent interstitial if it appears.

        Google shows this in many regions; clicking through it is required
        before the map will render.
        """
        assert self._page is not None
        consent_selectors = [
            "button[aria-label='Accept all']",
            "button[aria-label='Reject all']",
            "form[action*='consent'] button",
            "button:has-text('Accept all')",
            "button:has-text('I agree')",
        ]
        for selector in consent_selectors:
            try:
                button = self._page.query_selector(selector)
                if button:
                    button.click()
                    log.info("Dismissed consent dialog via %s", selector)
                    random_delay(1.0, 2.0)
                    return
            except Exception:  # noqa: BLE001
                continue

    # ------------------------------------------------------------------ #
    # Phase 1: collect result links via infinite scroll
    # ------------------------------------------------------------------ #
    def _collect_result_links(self, max_results: int) -> List[str]:
        """Scroll the results feed until exhausted or ``max_results`` links found.

        Stops when either the end-of-list sentinel appears, the link count stops
        growing across several attempts, or we hit the cap.
        """
        assert self._page is not None
        try:
            self._page.wait_for_selector(FEED_SELECTOR, timeout=self.cfg.nav_timeout_ms)
        except PlaywrightTimeoutError:
            log.error("Results feed never appeared - query may have no results or a CAPTCHA blocked us.")
            return []

        seen: Set[str] = set()
        ordered: List[str] = []
        stable_rounds = 0
        max_stable = 6  # consecutive no-growth scrolls before we give up

        while len(ordered) < max_results and stable_rounds < max_stable:
            # Grab whatever links are currently rendered.
            for anchor in self._page.query_selector_all(RESULT_LINK_SELECTOR):
                href = anchor.get_attribute("href")
                if href and href not in seen:
                    seen.add(href)
                    ordered.append(href)

            # Reached the natural end of the list?
            if self._page.locator(f"text={END_OF_LIST_TEXT}").count() > 0:
                log.info("Reached end of results list.")
                break

            before = len(ordered)
            # Scroll the feed container to its bottom to trigger lazy loading.
            self._page.eval_on_selector(
                FEED_SELECTOR, "el => el.scrollTo(0, el.scrollHeight)"
            )
            random_delay(self.cfg.min_delay, self.cfg.max_delay)

            # Re-collect to measure growth.
            for anchor in self._page.query_selector_all(RESULT_LINK_SELECTOR):
                href = anchor.get_attribute("href")
                if href and href not in seen:
                    seen.add(href)
                    ordered.append(href)

            stable_rounds = stable_rounds + 1 if len(ordered) == before else 0
            log.info("Collected %d result links so far...", len(ordered))

        return ordered[:max_results]

    # ------------------------------------------------------------------ #
    # Phase 2: visit each place and extract details
    # ------------------------------------------------------------------ #
    def _scrape_place(self, url: str) -> Optional[Business]:
        """Open a single place URL and extract its business record."""
        assert self._page is not None
        try:
            self._goto(url)
            # Wait for the detail panel's name to render.
            self._page.wait_for_selector("h1", timeout=self.cfg.nav_timeout_ms)
            random_delay(self.cfg.min_delay, self.cfg.max_delay)
        except PlaywrightTimeoutError:
            log.warning("Timed out loading place: %s", url)
            return None

        business = extract_business(self._page, maps_link=self._page.url)
        coords = parse_coords_from_url(self._page.url)
        if coords:
            business.latitude, business.longitude = coords
        return business if business.is_valid() else None

    # ------------------------------------------------------------------ #
    # Public API
    # ------------------------------------------------------------------ #
    def scrape(self, search: SearchConfig, center: GeoPoint) -> List[Business]:
        """Run a full search and return the list of extracted businesses.

        Radius filtering (via haversine) is applied when a place exposes
        coordinates, keeping results inside the requested ``radius_km``.
        """
        if self._page is None:
            raise RuntimeError("Scraper not started. Use 'with GoogleMapsScraper() as s:'.")

        url = build_search_url(search.query, center, search.radius_km)
        log.info("Opening search: %s", url)
        self._goto(url)
        self._handle_consent()
        random_delay(self.cfg.min_delay, self.cfg.max_delay)

        links = self._collect_result_links(search.max_results)
        log.info("Visiting %d place pages...", len(links))

        results: List[Business] = []
        for index, link in enumerate(links, start=1):
            business = self._scrape_place(link)
            if business is None:
                continue

            # Keep only places within the requested radius (best-effort).
            if business.latitude is not None and business.longitude is not None:
                distance = haversine_km(
                    center.latitude, center.longitude,
                    business.latitude, business.longitude,
                )
                if distance > search.radius_km * 1.1:  # 10% tolerance for viewport spill
                    log.debug("Dropping %s (%.1f km > radius)", business.name, distance)
                    continue

            results.append(business)
            log.info("[%d/%d] %s (website=%s)", index, len(links), business.name, business.has_website)

        return results
