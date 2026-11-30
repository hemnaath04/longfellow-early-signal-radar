"""Paths, HTTP client, and the license registry every enrichment fact points back to."""
from __future__ import annotations

import os
from pathlib import Path

import httpx
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"
RAW = DATA / "raw"
CACHE = DATA / "cache"
DB_PATH = DATA / "wlq.db"
for p in (DATA, RAW, CACHE):
    p.mkdir(parents=True, exist_ok=True)

load_dotenv(ROOT / ".env")

UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15"


def client(timeout: float = 60) -> httpx.Client:
    return httpx.Client(headers={"User-Agent": UA}, timeout=timeout, follow_redirects=True)


# One entry per external source. Every fact the app shows carries one of these keys.
SOURCES: dict[str, dict] = {
    "massgis_parcels": {
        "name": "MassGIS Property Tax Parcels (assessor records)",
        "url": "https://www.mass.gov/info-details/massgis-data-property-tax-parcels",
        "license": "Public domain per MassGIS FAQ; credit required: "
        "MassGIS (Bureau of Geographic Information), Commonwealth of Massachusetts EOTSS",
        "license_url": "https://www.mass.gov/info-details/massgis-frequently-asked-questions",
        "note": "Owner name fields are never requested.",
    },
    "fema_nfhl": {
        "name": "FEMA National Flood Hazard Layer",
        "url": "https://hazards.fema.gov/arcgis/rest/services/public/NFHL/MapServer",
        "license": "U.S. federal government data",
        "license_url": "https://catalog.data.gov/dataset/national-flood-hazard-layer-nfhl",
        "note": "",
    },
    "census_geocoder": {
        "name": "U.S. Census Bureau Geocoder",
        "url": "https://geocoding.geo.census.gov/geocoder/",
        "license": "U.S. federal government service",
        "license_url": "https://www.census.gov/data/developers/about/terms-of-service.html",
        "note": "",
    },
    "falmouth_concom": {
        "name": "Town of Falmouth Conservation Commission agendas",
        "url": "https://www.falmouthma.gov/AgendaCenter",
        "license": "Posted public records; no license stated. Fetched slowly (1 req/s) and cached.",
        "license_url": "https://www.falmouthma.gov/robots.txt",
        "note": "Applicant names are stripped at ingest.",
    },
}

# Registry fields every source must carry before anything is ingested from it (see require_licensed).
SOURCES["boston_permits"] = {
    "name": "City of Boston Approved Building Permits",
    "url": "https://data.boston.gov/dataset/approved-building-permits",
    "license": "Open Data Commons Public Domain Dedication and License (PDDL)",
    "license_url": "https://opendatacommons.org/licenses/pddl/",
    "note": "Published CSV download only (robots.txt disallows /api/ and /datastore/). Applicant column dropped at ingest.",
}
SOURCES["longfellow_site"] = {
    "name": "Longfellow Design Build project pages (longfellowdb.com)",
    "url": "https://www.longfellowdb.com/",
    "license": "Company's own public marketing pages; robots.txt allows all but /admin and /api. Read by hand, 13 facts recorded with URLs.",
    "license_url": "https://www.longfellowdb.com/robots.txt",
    "note": "No client names or street numbers recorded.",
}
SOURCES["census_zcta"] = {
    "name": "US Census Bureau Gazetteer: ZIP Code Tabulation Areas (2025)",
    "url": "https://www.census.gov/geographies/reference-files/time-series/geo/gazetteer-files.html",
    "license": "U.S. federal government data",
    "license_url": "https://www.census.gov/data/developers/about/terms-of-service.html",
    "note": "Only the 33 Boston ZIP internal points are kept, to place ZIP totals on the map.",
}
SOURCES["census_zcta_shapes"] = {
    "name": "US Census Bureau TIGERweb: 2020 ZIP Code Tabulation Area boundaries",
    "url": "https://tigerweb.geo.census.gov/arcgis/rest/services/TIGERweb/PUMA_TAD_TAZ_UGA_ZCTA/MapServer/1",
    "license": "U.S. federal government data",
    "license_url": "https://www.census.gov/data/developers/about/terms-of-service.html",
    "note": "Boundaries of the 30 Boston ZIPs with $250K+ permits, simplified (~40 m) and cached in data/zcta_boston.geojson. A ZCTA can cross the city line (02467 Chestnut Hill); its height counts Boston permits only.",
}
REGISTRY_EXTRA = {
    "census_zcta_shapes": {"publisher": "US Census Bureau", "robots": "Public ArcGIS REST service, one query, cached", "personal_data": "None", "vintage": "2020 ZCTA, fetched 2026-11-28", "allowed_use": "Public domain (US federal)"},
    "census_zcta": {"publisher": "US Census Bureau", "robots": "Public file download", "personal_data": "None", "vintage": "2025 Gazetteer", "allowed_use": "Public domain (US federal)"},
    "massgis_parcels": {"publisher": "Commonwealth of Massachusetts (MassGIS)", "robots": "ArcGIS REST service, public", "personal_data": "Owner name and mailing address exist in the layer: never requested (column whitelist)", "vintage": "Varies by town: Falmouth FY2022, Barnstable FY2026", "allowed_use": "Any purpose, with credit"},
    "fema_nfhl": {"publisher": "FEMA", "robots": "Public ArcGIS REST service", "personal_data": "None", "vintage": "Effective FIRM panels", "allowed_use": "Public domain (US federal)"},
    "census_geocoder": {"publisher": "US Census Bureau", "robots": "Public API", "personal_data": "None stored beyond the address typed", "vintage": "Current benchmark", "allowed_use": "Public domain (US federal)"},
    "falmouth_concom": {"publisher": "Town of Falmouth", "robots": "AgendaCenter allowed; fetched at 1 request/s and cached", "personal_data": "Applicant names cut at ingest and again at read (first-sentence rule)", "vintage": "Agendas 2025-01 to 2026-12", "allowed_use": "Posted public records; no license stated, so used for research and cited, not republished in bulk"},
    "boston_permits": {"publisher": "City of Boston", "robots": "Download link allowed; /api/ and /datastore/ disallowed and not used", "personal_data": "Applicant column dropped; scope text kept (shown truncated)", "vintage": "Last 24 months, refreshed daily upstream", "allowed_use": "Any purpose (PDDL)"},
    "longfellow_site": {"publisher": "Longfellow Design Build (Waterside Group)", "robots": "Allowed", "personal_data": "None recorded", "vintage": "Read 2026-11-28", "allowed_use": "Reference to the company's own published work"},
}
for _k, _v in REGISTRY_EXTRA.items():
    SOURCES[_k].update(_v)


def require_licensed(key: str) -> dict:
    """Ingestion gate: a source without a recorded license, robots status and personal-data class cannot load."""
    s = SOURCES.get(key)
    missing = [f for f in ("license", "license_url", "robots", "personal_data", "allowed_use") if not (s or {}).get(f)]
    if s is None or missing:
        raise PermissionError(f"source {key!r} is not cleared for ingest; missing: {missing or 'registry entry'}")
    return s


ANTHROPIC_MODEL_FAST = os.getenv("WLQ_MODEL_FAST", "claude-haiku-5-5")
ANTHROPIC_MODEL_STRONG = os.getenv("WLQ_MODEL_STRONG", "claude-sonnet-5-5")
