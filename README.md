# Google Maps "No-Website" Lead Scraper

A modular, production-oriented Python tool that searches a **geographic area** on
Google Maps and extracts local businesses that **do not have a website** — a
common lead-generation workflow for web design / marketing agencies and
freelancers.

It targets an area by **city**, **neighbourhood/area**, or **GPS coordinates +
radius (km)**, handles **infinite scrolling**, removes **duplicates**, copes with
**missing phone numbers**, applies **anti-bot** timing, and exports clean
**CSV** and **Excel (XLSX)** files.

---

## ⚠️ Responsible use & legal note

Please read before using:

- Scraping Google Maps may conflict with **Google's Terms of Service**. This
  project is provided for **educational purposes** and for use on data you are
  authorised to collect.
- For commercial / high-volume needs, prefer the official, compliant
  [**Google Places API**](https://developers.google.com/maps/documentation/places/web-service/overview).
  The modular design here (see `src/parser.py` / `src/scraper.py`) makes it
  straightforward to swap the scraping backend for the API.
- The geocoding step uses OpenStreetMap **Nominatim**; respect its
  [usage policy](https://operations.osmfoundation.org/policies/nominatim/)
  (keep volume low, identify your app).
- Scrape **business** contact data only, keep request rates polite, and comply
  with local data-protection laws (e.g. GDPR/CCPA) when storing results.

---

## ✨ Features

| Requirement | How it's handled |
|---|---|
| Geo-targeting | City / Area (geocoded) **or** explicit GPS `--lat/--lng` + `--radius` |
| Fields extracted | Name, category, phone, address, website presence, Maps link |
| Website filter | Keeps only businesses **without** a website (toggleable) |
| Infinite scroll | Scrolls the results feed until the end-of-list sentinel |
| Duplicate removal | Maps place-id key, fallback name+address fingerprint |
| Anti-bot | Headless stealth flags, rotating UA, random delays, retries |
| Missing phones | Left blank instead of crashing |
| Exports | `CSV` + `XLSX` via pandas |
| Code quality | Modular `src/` package, typed configs, docstrings, tests |

---

## 📁 Project structure

```
gmaps-no-website-scraper/
├── main.py                 # CLI entry point (argparse) + orchestration
├── requirements.txt        # Runtime dependencies
├── requirements-dev.txt    # + test/lint tooling
├── README.md
├── .gitignore
├── src/
│   ├── __init__.py
│   ├── config.py           # SearchConfig / BrowserConfig / OutputConfig
│   ├── utils.py            # logging, retry+backoff, random delays, haversine
│   ├── geo.py              # geocoding, radius->zoom, search-URL builder
│   ├── parser.py           # DOM extraction (all Google selectors live here)
│   ├── scraper.py          # Playwright driver: scroll + visit + extract
│   ├── dedupe.py           # duplicate removal
│   └── exporter.py         # CSV / XLSX export (pandas)
├── tests/
│   └── test_core.py        # unit tests for the pure logic (no browser)
├── examples/
│   └── example_output.csv  # sample of the output schema
└── output/                 # generated CSV/XLSX land here (git-ignored)
```

---

## 🚀 Run it locally

### 1. Prerequisites
- Python **3.10+**

### 2. Install
```bash
# (recommended) create an isolated environment
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate

# install dependencies
pip install -r requirements.txt

# download the headless Chromium browser used by Playwright
playwright install chromium
```

### 3. Scrape

```bash
# By city + business type
python main.py --query "dentists" --city "Austin" --radius 5

# By neighbourhood/area within a city
python main.py --query "cafes" --area "Soho" --city "London" --radius 2

# By explicit GPS coordinates + radius, capping results
python main.py --query "gyms" --lat 40.7128 --lng -74.0060 --radius 3 --max-results 80

# Watch the browser work (debugging)
python main.py --query "pharmacies" --city "Lisbon" --no-headless
```

Results are written to `output/leads.csv` and `output/leads.xlsx`.

---

## 🧰 CLI options

| Flag | Default | Description |
|---|---|---|
| `--query, -q` | *(required)* | Business type, e.g. `restaurants`, `clinics`, `gyms` |
| `--city` | – | City name (geocoded) |
| `--area` | – | Neighbourhood/area (geocoded, combined with city) |
| `--lat`, `--lng` | – | Explicit GPS center (use both) |
| `--radius, -r` | `5.0` | Search radius in km (sets map zoom + distance filter) |
| `--max-results, -n` | `60` | Max place pages to visit |
| `--include-with-website` | off | Keep **all** businesses (don't drop ones with a site) |
| `--require-phone` | off | Drop businesses without a phone number |
| `--no-headless` | off | Show the browser window |
| `--min-delay` / `--max-delay` | `1.2` / `3.5` | Random delay range (seconds) |
| `--max-retries` | `3` | Navigation retry attempts |
| `--output-dir` | `output` | Output directory |
| `--basename` | `leads` | Output filename (no extension) |
| `--no-csv` / `--no-xlsx` | – | Skip a given export format |

---

## 📊 Output schema

| Column | Notes |
|---|---|
| Business Name | |
| Category | Primary Google category |
| Phone Number | Blank if the listing has none |
| Address | |
| Website Exists | `Yes` / `No` (filtered to `No` by default) |
| Google Maps Link | Canonical place URL |

### Example output (`examples/example_output.csv`)

| Business Name | Category | Phone Number | Address | Website Exists | Google Maps Link |
|---|---|---|---|---|---|
| Sunrise Family Dental | Dentist | +1 512-555-0142 | 812 Cedar St, Austin, TX | No | …place_id:EXAMPLE001 |
| Bean & Brew Coffee | Coffee shop | +1 512-555-0188 | 45 Congress Ave, Austin, TX | No | …place_id:EXAMPLE002 |
| IronCore Fitness Studio | Gym | *(none)* | 2210 Lamar Blvd, Austin, TX | No | …place_id:EXAMPLE003 |

---

## 🧠 How it works

1. **Resolve center** (`geo.py`) — explicit GPS wins; otherwise City/Area is
   geocoded via Nominatim. `radius_km` is converted to a Maps zoom level.
2. **Search** (`scraper.py`) — opens `/maps/search/<query>/@lat,lng,zoomz`,
   dismisses the consent dialog, and scrolls `div[role="feed"]` until the
   end-of-list sentinel or `--max-results` is reached.
3. **Extract** (`parser.py`) — visits each place URL and reads name, category,
   phone, address and website-presence using a fallback selector catalogue.
4. **Filter** — `haversine` keeps places inside the radius; records with a
   website are dropped (default).
5. **Dedupe & export** (`dedupe.py`, `exporter.py`) — removes repeats, then
   writes CSV + XLSX with a fixed column schema.

---

## 🧪 Development & tests

```bash
pip install -r requirements-dev.txt
pytest -q            # unit tests for pure logic (no browser needed)
ruff check . && black --check .
```

---

## 🛠️ Troubleshooting

- **Empty results / "feed never appeared"** — Google may have shown a CAPTCHA,
  or the query returned nothing. Try `--no-headless`, a larger `--radius`, a
  broader `--query`, or run again after a pause.
- **Selectors return blank** — Google updates its DOM periodically. Update the
  CSS selectors in `src/parser.py` (`SELECTORS`) and
  `src/scraper.py` (`RESULT_LINK_SELECTOR`, `FEED_SELECTOR`).
- **Geocoding fails** — make `--city`/`--area` more specific, or pass explicit
  `--lat/--lng`.
- **Blocked frequently** — increase `--min-delay`/`--max-delay`, lower
  `--max-results`, and avoid running many searches back-to-back.

---

## 📜 License

MIT — see notes above on responsible/legal use.
