"""Rules-first scoring and routing. Every point is explainable; the model only adjusts for free text."""
from __future__ import annotations

import re

from .models import Lead

BRAND_KEYWORDS: dict[str, list[str]] = {
    "harbor_lights": ["wedding", "reception", "rehearsal dinner", "guests", "venue", "banquet", "golf outing", "shower", "event space"],
    "flying_bridge": ["boat", "catamaran", "invincible", "yellowfin", "slip", "mooring", "marina", "outboard", "boat club", "rental boat", "winterize"],
    "south_peak": ["loon", "ski", "homesite", "alpine drive", "ember court", "lincoln nh", "lincoln, nh", "townhome", "condo", "south peak"],
    "falmouth_tides": ["room", "night", "nights", "stay", "check-in", "check in", "hotel", "ocean view room", "book a room"],
    "longfellow": ["renovat", "addition", "remodel", "kitchen", "architect", "design build", "design-build", "custom home",
                   "build a house", "new house", "tear down", "teardown", "rebuild", "second floor", "dormer", "permit"],
}
SPAM_RE = re.compile(r"(seo services|rank your website|crypto|backlinks|guest post|loan approved|http[s]?://\S+\s+http)", re.I)

LONGFELLOW_PROJECTS = {"custom home", "new home", "renovation", "addition", "whole house renovation", "teardown"}


def route_rules(lead: Lead) -> tuple[str | None, dict[str, int]]:
    """Return (brand or None if ambiguous, keyword hit counts)."""
    text = f"{lead.message} {' '.join(lead.project_types)}".lower()
    if SPAM_RE.search(text):
        return "spam_or_unclear", {}
    hits = {b: sum(text.count(k) for k in kws) for b, kws in BRAND_KEYWORDS.items()}
    if lead.project_types and any(p.lower() in LONGFELLOW_PROJECTS for p in lead.project_types):
        hits["longfellow"] += 2
    ranked = sorted(hits.items(), key=lambda kv: kv[1], reverse=True)
    top, second = ranked[0], ranked[1]
    if top[1] == 0:
        return None, hits
    if top[1] >= 2 * max(second[1], 1) or (top[1] >= 1 and second[1] == 0):
        return top[0], hits
    return None, hits  # mixed signals: let the model decide


def _v(facts: dict, key: str, default=None):
    return facts.get(key, {}).get("value", default)


def score_longfellow(lead: Lead, facts: dict) -> tuple[int, list[dict]]:
    """0-100 fit score for a design-build lead, with the reason for every point."""
    pts: list[dict] = []

    def add(n: int, why: str, keys: list[str]):
        pts.append({"points": n, "why": why, "fact_keys": keys})

    if _v(facts, "in_service_area") is True:
        add(15, "Address is inside Longfellow's service area", ["in_service_area", "town"])
    elif _v(facts, "in_service_area") is False:
        add(-30, "Address is outside the service area", ["in_service_area", "town"])

    use = str(_v(facts, "use", "")).lower()
    if "single family" in use:
        add(10, "Single-family home", ["use"])
    elif use and ("vacant" in use or "developable" in use):
        add(12, "Buildable vacant land (new-home candidate)", ["use"])

    ls = _v(facts, "land_share")
    if ls is not None and ls >= 0.6:
        add(15, f"Land is {int(ls * 100)}% of assessed value: the house is worth little next to the lot (rebuild economics)", ["land_share", "land_value", "building_value"])

    yb = _v(facts, "year_built")
    if isinstance(yb, int) and 1700 < yb < 1980:
        add(10, f"House built {yb}: likely due for major work", ["year_built"])

    ys = _v(facts, "years_since_sale")
    if ys is not None and ys <= 3:
        add(10, f"Sold {ys} years ago: new owners often renovate in the first few years", ["years_since_sale", "last_sale_date"])

    tv = _v(facts, "total_value") or 0
    if tv >= 1_500_000:
        add(12, "Assessed at $1.5M+", ["total_value"])
    elif tv >= 800_000:
        add(6, "Assessed at $800K+", ["total_value"])

    if _v(facts, "in_sfha") is True:
        add(8, f"In FEMA flood zone {_v(facts, 'flood_zone')}: a rebuild must meet elevation rules, which favors a design-build firm", ["in_sfha", "flood_zone"])

    if _v(facts, "has_big_project_filing") is True:
        add(20, "Already filed with the Conservation Commission for a teardown, rebuild or addition", ["has_big_project_filing", "concom_filings"])

    if any(p.lower() in LONGFELLOW_PROJECTS for p in lead.project_types):
        add(8, "Picked a major project type on the form", [])

    total = max(0, min(100, sum(p["points"] for p in pts)))
    return total, pts


def tier(score: int) -> str:
    return "hot" if score >= 65 else "warm" if score >= 40 else "cold"
