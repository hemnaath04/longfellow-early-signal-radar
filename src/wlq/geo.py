"""Address -> coordinates -> parcel facts + flood zone. All live public services, cached in SQLite."""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone

from .config import client
from .db import connect

CENSUS = "https://geocoding.geo.census.gov/geocoder/locations/onelineaddress"
PARCELS = "https://services1.arcgis.com/hGdibHYSPO59RG1h/arcgis/rest/services/Massachusetts_Property_Tax_Parcels/FeatureServer/0/query"
NFHL = "https://hazards.fema.gov/arcgis/rest/services/public/NFHL/MapServer/28/query"

# OWNER1 / OWN_* are deliberately NOT requested (no personal data in this demo).
PARCEL_FIELDS = (
    "MAP_PAR_ID,LOC_ID,PROP_ID,BLDG_VAL,LAND_VAL,TOTAL_VAL,FY,LOT_SIZE,LOT_UNITS,LS_DATE,LS_PRICE,"
    "USE_CODE,USE_DESC,SITE_ADDR,CITY,ZIP,ZONING,YEAR_BUILT,BLD_AREA,RES_AREA,STYLE,STORIES,TOWN_ID"
)

SUFFIX = {
    "STREET": "ST", "ST": "ST", "ROAD": "RD", "RD": "RD", "AVENUE": "AVE", "AVE": "AVE", "LANE": "LN", "LN": "LN",
    "DRIVE": "DR", "DR": "DR", "WAY": "WAY", "COURT": "CT", "CT": "CT", "CIRCLE": "CIR", "CIR": "CIR",
    "PLACE": "PL", "PL": "PL", "TERRACE": "TER", "TER": "TER", "BOULEVARD": "BLVD", "BLVD": "BLVD",
    "PATH": "PATH", "POINT": "PT", "PT": "PT", "HIGHWAY": "HWY", "HWY": "HWY",
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _cached_get(url: str, params: dict) -> dict:
    key = hashlib.sha256((url + json.dumps(params, sort_keys=True)).encode()).hexdigest()
    conn = connect()
    row = conn.execute("SELECT body FROM http_cache WHERE key=?", (key,)).fetchone()
    if row:
        return json.loads(row["body"])
    with client() as c:
        r = c.get(url, params=params)
        r.raise_for_status()
        body = r.json()
    conn.execute("INSERT OR REPLACE INTO http_cache(key, body) VALUES(?,?)", (key, json.dumps(body)))
    conn.commit()
    return body


@dataclass
class Geocode:
    matched: str
    lon: float
    lat: float
    number: str
    street: str
    city: str
    zip: str


ABBR_DIR = {"E": "EAST", "W": "WEST", "N": "NORTH", "S": "SOUTH"}


def geocode(address: str) -> Geocode | None:
    d = _cached_get(CENSUS, {"address": address, "benchmark": "Public_AR_Current", "format": "json"})
    m = d.get("result", {}).get("addressMatches", [])
    if not m:
        return None
    a = m[0]
    comp = a.get("addressComponents", {})
    street = " ".join(
        x for x in [comp.get("preDirection"), comp.get("streetName"), comp.get("suffixType"), comp.get("suffixDirection")] if x
    )
    # fromAddress is the start of the street segment's number range, not the house number: take it from the matched text.
    num = re.match(r"\s*(\d+[A-Z]?)", a["matchedAddress"]) or re.match(r"\s*(\d+[A-Za-z]?)", address)
    city_words = (comp.get("city") or "").upper().split()
    if city_words and city_words[0] in ABBR_DIR:
        city_words[0] = ABBR_DIR[city_words[0]]
    return Geocode(
        matched=a["matchedAddress"],
        lon=a["coordinates"]["x"],
        lat=a["coordinates"]["y"],
        number=num.group(1).upper() if num else "",
        street=street.upper(),
        city=" ".join(city_words),
        zip=comp.get("zip") or "",
    )


DIRS = {"EAST": "E", "WEST": "W", "NORTH": "N", "SOUTH": "S"}


def _norm_street(s: str) -> str:
    """'Edgewater Drive East' and 'EDGEWATER DR E' both -> 'EDGEWATER DR E'."""
    words = re.sub(r"[^\w ]", " ", s.upper()).split()
    out = []
    for i, w in enumerate(words):
        if i > 0 and w in SUFFIX:
            w = SUFFIX[w]
        elif i > 0 and w in DIRS:
            w = DIRS[w]
        out.append(w)
    return " ".join(out)


def split_typed(address: str) -> tuple[str, str, str]:
    """'28 Oak Grove Street, Falmouth, MA' -> ('28', 'OAK GROVE ST', 'FALMOUTH')."""
    parts = [p.strip() for p in address.split(",")]
    m = re.match(r"\s*(\d+[A-Za-z]?)\s+(.+)", parts[0]) if parts else None
    if not m:
        return "", "", ""
    town = parts[1].upper() if len(parts) > 1 else ""
    return m.group(1).upper(), _norm_street(m.group(2)), town


@dataclass
class Fact:
    label: str
    value: object
    source: str  # key into config.SOURCES
    fetched_at: str = field(default_factory=_now)


def _site_matches(site: str, number: str, street: str) -> bool:
    first = (site or "").upper().split(",")[0]
    m = re.match(r"\s*(\d+[A-Z]?)(?:\s*-\s*\d+[A-Z]?)?\s+(.*)", first)
    if not m:
        return False
    return m.group(1) == number.upper() and _norm_street(m.group(2)) == _norm_street(street)


def parcel_lookup(number: str, street: str, lon: float, lat: float) -> dict | None:
    """Assessor record near the geocoded point whose site address matches number + street.

    A tiny envelope query is ~0.2 s; a statewide text search on SITE_ADDR takes ~50 s. The Census point sits on the
    street centerline, so search a small box and pick the parcel whose address matches; never guess a neighbor.
    """
    for half in (0.0006, 0.002):  # roughly 60 m, then 200 m
        d = _cached_get(
            PARCELS,
            {"geometry": f"{lon - half},{lat - half},{lon + half},{lat + half}", "geometryType": "esriGeometryEnvelope",
             "inSR": 4326, "spatialRel": "esriSpatialRelIntersects", "outFields": PARCEL_FIELDS,
             "returnGeometry": "false", "f": "json", "resultRecordCount": 400},
        )
        hits = [f["attributes"] for f in d.get("features", []) if _site_matches(f["attributes"].get("SITE_ADDR"), number, street)]
        if hits:
            hits.sort(key=lambda a: (a.get("FY") or 0, a.get("TOTAL_VAL") or 0), reverse=True)
            return hits[0]
    return None


def flood_zone(lon: float, lat: float) -> dict | None:
    d = _cached_get(
        NFHL,
        {
            "geometry": f"{lon},{lat}", "geometryType": "esriGeometryPoint", "inSR": 4326,
            "spatialRel": "esriSpatialRelIntersects", "outFields": "FLD_ZONE,ZONE_SUBTY,STATIC_BFE,SFHA_TF",
            "returnGeometry": "false", "f": "json",
        },
    )
    feats = d.get("features", [])
    return feats[0]["attributes"] if feats else None


def lot_acres(p: dict) -> float | None:
    size, units = p.get("LOT_SIZE"), (p.get("LOT_UNITS") or "").upper()
    if size is None:
        return None
    if units.startswith("S") or size > 500:  # square feet
        return round(size / 43560, 2)
    return round(float(size), 2)
