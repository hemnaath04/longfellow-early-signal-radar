"""Turn a raw lead into a fact sheet. Pure code and public data: no model calls here."""
from __future__ import annotations

import re
from datetime import date

from . import geo
from .db import connect
from .falmouth import clean_description
from .models import Lead

# Towns Longfellow lists as service areas (longfellowdb.com/locations): Greater Boston, both Shores, Cape Cod.
CAPE_TOWNS = {
    "FALMOUTH", "BARNSTABLE", "OSTERVILLE", "CENTERVILLE", "HYANNIS", "COTUIT", "MARSTONS MILLS", "WEST BARNSTABLE",
    "MASHPEE", "SANDWICH", "BOURNE", "YARMOUTH", "DENNIS", "HARWICH", "CHATHAM", "BREWSTER", "ORLEANS", "EASTHAM",
    "WELLFLEET", "TRURO", "PROVINCETOWN", "WOODS HOLE", "HARWICH PORT", "EAST FALMOUTH", "NORTH FALMOUTH", "WEST FALMOUTH",
}
SOUTH_SHORE = {"PLYMOUTH", "DUXBURY", "KINGSTON", "MARSHFIELD", "SCITUATE", "COHASSET", "HINGHAM", "HANOVER", "NORWELL", "QUINCY", "MILTON"}
NORTH_SHORE = {"SALEM", "MARBLEHEAD", "SWAMPSCOTT", "BEVERLY", "MANCHESTER", "GLOUCESTER", "ROCKPORT", "IPSWICH", "HAMILTON", "WENHAM", "LYNNFIELD"}
GREATER_BOSTON = {
    "BOSTON", "BROOKLINE", "NEWTON", "WELLESLEY", "WESTON", "NEEDHAM", "DOVER", "CAMBRIDGE", "LEXINGTON", "CONCORD",
    "BELMONT", "WINCHESTER", "LINCOLN", "SUDBURY", "WAYLAND", "DEDHAM", "WESTWOOD", "SOMERVILLE", "ARLINGTON",
}
OTHER_MARKETS = {"CAPTIVA", "SANIBEL"}  # Longfellow lists Lincoln NH (already in the set by name) and Captiva FL
SERVICE_AREA = CAPE_TOWNS | SOUTH_SHORE | NORTH_SHORE | GREATER_BOSTON | OTHER_MARKETS

BIG_PROJECT_RE = re.compile(r"\b(raze|demolish|demolition|tear ?down|rebuild|new (single[- ]family )?dwelling|construct (a )?new|addition|second stor(y|ey))\b", re.I)


def _addr_key(number: str, street: str) -> str:
    return f"{number} {geo._norm_street(street)}".strip()


def filings_at(number: str, street: str) -> list[dict]:
    """Conservation Commission filings whose address matches this street number + name."""
    key = _addr_key(number, street)
    if not number or not street:
        return []
    rows = connect().execute(
        "SELECT meeting_date, address, village, description, source_url FROM filings WHERE address LIKE ? ORDER BY meeting_date DESC",
        (f"{number} %",),
    ).fetchall()
    out, seen = [], set()
    for r in rows:
        if _addr_key(*r["address"].split(" ", 1)) != key:
            continue
        r = {**dict(r), "description": clean_description(r["description"])}
        sig = " ".join(r["description"].lower().split())[:60]
        if sig in seen:
            continue  # same item repeated across continued hearings
        seen.add(sig)
        out.append({**r, "big_project": bool(BIG_PROJECT_RE.search(r["description"]))})
    return out


def enrich(lead: Lead, today: date | None = None) -> dict:
    """Returns {"facts": {key: {value, source, label}}, "geocode": ..., "notes": [...]}."""
    today = today or date.today()
    facts: dict[str, dict] = {}
    notes: list[str] = []

    def put(key, label, value, source):
        if value is not None and value != "":
            facts[key] = {"label": label, "value": value, "source": source}

    t_num, t_street, t_town = geo.split_typed(lead.address) if lead.address else ("", "", "")
    g = geo.geocode(lead.address) if lead.address else None
    if g and t_street and (g.number != t_num or geo._norm_street(g.street) != t_street):
        notes.append(f"The geocoder matched a different address ({g.matched}); parcel and flood checks skipped rather than guessed.")
        g = None
    if not g:
        if lead.address and not notes:
            notes.append("Address could not be geocoded; parcel and flood checks skipped.")
        if t_town:
            town = t_town.replace("E ", "EAST ").replace("N ", "NORTH ").replace("W ", "WEST ")
            put("town", "Town / village (as typed)", town.title(), "census_geocoder")
            put("in_service_area", "In Longfellow service area", town in SERVICE_AREA, "census_geocoder")
        _add_filings(facts, put, t_num, t_street)
        return {"facts": facts, "geocode": None, "notes": notes}
    put("matched_address", "Matched address", g.matched, "census_geocoder")
    town = g.city
    put("town", "Town / village", town.title(), "census_geocoder")
    put("in_service_area", "In Longfellow service area", town in SERVICE_AREA, "census_geocoder")

    p = geo.parcel_lookup(g.number, g.street, g.lon, g.lat)
    if p:
        bldg, land, total = p.get("BLDG_VAL") or 0, p.get("LAND_VAL") or 0, p.get("TOTAL_VAL") or 0
        put("parcel_id", "Assessor map/parcel", p.get("MAP_PAR_ID"), "massgis_parcels")
        put("use", "Property use", p.get("USE_DESC") or p.get("USE_CODE"), "massgis_parcels")
        put("year_built", "Year built", p.get("YEAR_BUILT") or None, "massgis_parcels")
        put("building_value", "Assessed building value ($)", bldg or None, "massgis_parcels")
        put("land_value", "Assessed land value ($)", land or None, "massgis_parcels")
        put("total_value", "Assessed total value ($)", total or None, "massgis_parcels")
        if bldg and land:
            put("land_share", "Land as share of land+building", round(land / (land + bldg), 2), "massgis_parcels")
        put("living_area_sqft", "Living area (sq ft)", p.get("RES_AREA") or None, "massgis_parcels")
        put("lot_acres", "Lot size (acres)", geo.lot_acres(p), "massgis_parcels")
        put("style", "House style", p.get("STYLE"), "massgis_parcels")
        put("assessment_fy", "Assessment fiscal year", p.get("FY"), "massgis_parcels")
        ls = p.get("LS_DATE")
        if ls and len(ls) == 8:
            sold = date(int(ls[:4]), int(ls[4:6]), int(ls[6:]))
            put("last_sale_date", "Last sale date", sold.isoformat(), "massgis_parcels")
            put("years_since_sale", "Years since last sale", round((today - sold).days / 365.25, 1), "massgis_parcels")
        put("last_sale_price", "Last sale price ($)", p.get("LS_PRICE") or None, "massgis_parcels")
    else:
        notes.append("No matching assessor parcel found (or the street name matched only in other towns).")

    fz = geo.flood_zone(g.lon, g.lat)
    if fz:
        put("flood_zone", "FEMA flood zone", fz.get("FLD_ZONE"), "fema_nfhl")
        put("in_sfha", "In Special Flood Hazard Area", fz.get("SFHA_TF") == "T", "fema_nfhl")
        if fz.get("STATIC_BFE") and fz["STATIC_BFE"] > 0:
            put("base_flood_elevation_ft", "Base flood elevation (ft)", fz["STATIC_BFE"], "fema_nfhl")

    _add_filings(facts, put, g.number, g.street)

    return {"facts": facts, "geocode": {"lat": g.lat, "lon": g.lon, "matched": g.matched}, "notes": notes}


def _add_filings(facts, put, number, street):
    fl = filings_at(number, street)
    if fl:
        put("concom_filings", "Conservation Commission filings at this address",
            [{"date": f["meeting_date"], "text": f["description"], "url": f["source_url"], "big_project": f["big_project"]} for f in fl[:5]],
            "falmouth_concom")
        put("has_big_project_filing", "Filed for teardown/rebuild/addition", any(f["big_project"] for f in fl), "falmouth_concom")
