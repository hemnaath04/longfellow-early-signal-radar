"""Rebuild lookalikes: which Falmouth homes look like Longfellow's past projects before anyone files?

Score every residential parcel on public assessor fields (MassGIS, Falmouth FY2022), then check the score against
what actually happened: which parcels later had a teardown, new-home or addition filing at the Conservation
Commission (2025-26). The parcel data is years older than the filings, so the score cannot see the outcome.

The weights below were written from Longfellow's own published projects (small old cottages on valuable coastal
land replaced by custom homes, e.g. the 932 sf Surf Drive cottage) BEFORE the backtest was run. They are not fit
to the outcome. Owner names are never requested.

  uv run python -m wlq.lookalike          # fetch parcels (cached), score, backtest -> data/lookalike_results.json
"""
from __future__ import annotations

import json
import time
from collections import defaultdict
from datetime import datetime, timezone

import httpx

from .config import DATA, require_licensed
from .db import connect
from .geo import PARCELS, _site_matches, split_typed  # noqa: F401  (_site_matches kept for reference)
from . import triage

FIELDS = "LOC_ID,SITE_ADDR,USE_CODE,BLDG_VAL,LAND_VAL,TOTAL_VAL,FY,LOT_SIZE,LOT_UNITS,LS_DATE,YEAR_BUILT,RES_AREA"  # no OWNER*/OWN_*
FALMOUTH_TOWN_ID = 96
RESIDENTIAL = {"101", "104", "105", "109", "130", "131"}  # single/two/three-family, multiple houses, developable land
BIG_SCOPES = {"teardown_rebuild", "new_home", "addition", "major_renovation"}
REBUILD_SCOPES = {"teardown_rebuild", "new_home"}
OUT = DATA / "lookalike_results.json"

SCHEMA = """CREATE TABLE IF NOT EXISTS parcels (
  loc_id TEXT, site_addr TEXT, use_code TEXT, bldg_val INTEGER, land_val INTEGER, total_val INTEGER, fy INTEGER,
  lot_size REAL, lot_units TEXT, ls_date TEXT, year_built INTEGER, res_area INTEGER, lon REAL, lat REAL, town_id INTEGER,
  fetched_at TEXT NOT NULL DEFAULT (datetime('now')))"""


def fetch(town_id: int = FALMOUTH_TOWN_ID) -> int:
    """Page through the MassGIS parcel layer for one town and store it. Cached: a second call does nothing."""
    require_licensed("massgis_parcels")
    conn = connect()
    conn.execute(SCHEMA)
    have = conn.execute("SELECT count(*) FROM parcels WHERE town_id=?", (town_id,)).fetchone()[0]
    if have:
        return have
    rows, last = [], 0
    with httpx.Client(timeout=90, headers={"User-Agent": "wlq-demo/0.1"}) as c:
        while True:  # page by OBJECTID: this service rejects resultOffset past 8,000
            r = c.get(PARCELS, params={"where": f"TOWN_ID={town_id} AND OBJECTID>{last}", "outFields": "OBJECTID," + FIELDS,
                                       "returnGeometry": "false", "returnCentroid": "true", "outSR": 4326,
                                       "resultRecordCount": 2000, "orderByFields": "OBJECTID", "f": "json"})
            r.raise_for_status()
            d = r.json()
            if "error" in d:
                raise RuntimeError(f"MassGIS query failed after {len(rows)} parcels: {d['error']}")
            feats = d.get("features", [])
            if not feats:
                break
            for f in feats:
                a, ce = f["attributes"], f.get("centroid") or {}
                rows.append((a["LOC_ID"], a["SITE_ADDR"], a["USE_CODE"], a["BLDG_VAL"], a["LAND_VAL"], a["TOTAL_VAL"], a["FY"],
                             a["LOT_SIZE"], a["LOT_UNITS"], a["LS_DATE"], a["YEAR_BUILT"], a["RES_AREA"], ce.get("x"), ce.get("y"), town_id))
            last = feats[-1]["attributes"]["OBJECTID"]
            time.sleep(0.5)  # be polite to the public service
    with conn:
        conn.executemany("INSERT INTO parcels(loc_id, site_addr, use_code, bldg_val, land_val, total_val, fy, lot_size, lot_units,"
                         " ls_date, year_built, res_area, lon, lat, town_id) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
    return len(rows)


def _key(number: str, street: str) -> str:
    return f"{number}|{street}"


def _site_key(site: str) -> str | None:
    n, s, _ = split_typed((site or "").split(",")[0] + ", FALMOUTH")
    return _key(n, s) if n and n != "0" else None


def score(p: dict) -> tuple[int, list[str]]:
    """Points written from Longfellow's project profile before the backtest. Every point has a reason."""
    pts, why = 0, []

    def add(n: int, w: str):
        nonlocal pts
        pts += n
        why.append(w)

    land, bldg, total = p["land_val"] or 0, p["bldg_val"] or 0, p["total_val"] or 0
    share = land / total if total else 0
    if p["use_code"] in ("130", "131"):
        add(10, "buildable vacant land")
    elif p["use_code"] == "101":
        add(10, "single-family home")
    if share >= 0.70:
        add(20, "land is 70%+ of value (house worth little next to the lot)")
    elif share >= 0.55:
        add(10, "land is 55-70% of value")
    if land >= 750_000:
        add(15, "land assessed $750K+ (location premium, often water)")
    elif land >= 400_000:
        add(8, "land assessed $400K+")
    yb = p["year_built"] or 0
    if 1800 < yb <= 1960:
        add(10, "house built 1960 or earlier")
    elif 1960 < yb <= 1980:
        add(5, "house built 1961-1980")
    if p["use_code"] == "101" and 0 < (p["res_area"] or 0) < 1500:
        add(10, "small house (under 1,500 sf)")
    ls = str(p["ls_date"] or "")
    if ls[:4].isdigit() and int(ls[:4]) >= (p["fy"] or 2022) - 3:
        add(10, "sold in the 3 years before the assessment")
    return pts, why


def _auc(scores: list[float], labels: list[bool]) -> float:
    """Probability a random positive outranks a random negative (ties count half)."""
    order = sorted(range(len(scores)), key=lambda i: scores[i])
    ranks, i = [0.0] * len(scores), 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and scores[order[j + 1]] == scores[order[i]]:
            j += 1
        for k in range(i, j + 1):
            ranks[order[k]] = (i + j) / 2 + 1
        i = j + 1
    pos = sum(labels)
    neg = len(labels) - pos
    return (sum(r for r, y in zip(ranks, labels) if y) - pos * (pos + 1) / 2) / (pos * neg) if pos and neg else 0.0


def _capture(scores: list[float], labels: list[bool], frac: float) -> dict:
    n = len(scores)
    k = max(1, round(n * frac))
    top = sorted(range(n), key=lambda i: scores[i], reverse=True)[:k]
    hit, pos = sum(labels[i] for i in top), sum(labels)
    base = pos / n
    return {"top_pct": round(frac * 100), "parcels": k, "hits": hit, "of": pos, "capture": hit / pos if pos else 0,
            "precision": hit / k, "lift": (hit / k) / base if base else 0}


def outcomes() -> dict[str, set[str]]:
    """Parcel key -> scopes the model read for that address's filings."""
    reads = {r["item_key"]: r for r in connect().execute("SELECT item_key, scope, fit FROM filing_reads WHERE model='gpt-6-luna'")}
    out = defaultdict(set)
    for it in triage.items():
        n, s, _ = split_typed(f"{it['address']}, FALMOUTH")
        rd = reads.get(it["item_key"])
        out[_key(n, s)].add(rd["scope"] if rd and rd["fit"] in ("strong", "possible") else "other")
    return out


def run() -> dict:
    fetch()
    conn = connect()
    parcels = [dict(r) for r in conn.execute("SELECT * FROM parcels WHERE town_id=?", (FALMOUTH_TOWN_ID,))]
    res = [p for p in parcels if p["use_code"] in RESIDENTIAL and p["lon"] is not None]
    outc = outcomes()
    matched_keys = set()
    rows = []
    for p in res:
        k = _site_key(p["site_addr"])
        sc = outc.get(k, set()) if k else set()
        if sc:
            matched_keys.add(k)
        s, why = score(p)
        share = (p["land_val"] or 0) / p["total_val"] if p["total_val"] else 0
        rows.append({"p": p, "score": s, "rank": s + share / 1000, "why": why,  # ties broken by land share
                     "big": bool(sc & BIG_SCOPES), "rebuild": bool(sc & REBUILD_SCOPES)})

    arms = {
        "Longfellow profile score (rules, written before the test)": [r["rank"] for r in rows],
        "Total assessed value only (one SQL sort)": [r["p"]["total_val"] or 0 for r in rows],
        "Land share only": [((r["p"]["land_val"] or 0) / r["p"]["total_val"]) if r["p"]["total_val"] else 0 for r in rows],
    }
    results = {}
    for target in ("big", "rebuild"):
        labels = [r[target] for r in rows]
        results[target] = {"positives": sum(labels), "base_rate": sum(labels) / len(labels), "arms": [
            {"arm": name, "auc": round(_auc(sc, labels), 3), "at": [_capture(sc, labels, f) for f in (0.05, 0.10, 0.20)]}
            for name, sc in arms.items()]}

    # Which single reasons carry the signal (descriptive, not used to set weights).
    reasons = defaultdict(lambda: [0, 0])
    for r in rows:
        for w in r["why"]:
            reasons[w][0] += 1
            reasons[w][1] += r["big"]
    base = results["big"]["base_rate"]
    reason_tbl = sorted(({"reason": w, "parcels": n, "with_big_filing": h, "lift": round((h / n) / base, 2) if n and base else 0}
                         for w, (n, h) in reasons.items()), key=lambda x: -x["lift"])

    top = sorted(rows, key=lambda r: r["rank"], reverse=True)[:round(len(rows) * 0.10)]
    cut = top[-1]["score"]
    filing_addresses = len(outc)
    out = {
        "run_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "town": "Falmouth", "parcel_fy": sorted({p["fy"] for p in res}),
        "parcels_total": len(parcels), "parcels_residential": len(rows),
        "filing_addresses": filing_addresses, "filing_addresses_matched": len(matched_keys),
        "label_big": "Address later had a ConCom filing the model read as teardown/rebuild, new home, addition or major renovation (2025-26)",
        "label_rebuild": "Address later had a teardown/rebuild or new-home filing (2025-26)",
        "results": results, "reasons": reason_tbl, "top10_cut": cut, "top10_count": len(top),
        # Map layer: centroids only, rounded to ~10 m, no addresses, no names.
        "top10_points": [[round(r["p"]["lon"], 3), round(r["p"]["lat"], 3), r["score"]] for r in top],  # ~100 m: density only, never one home
        "caveats": [
            "Parcel data is Falmouth's FY2022 assessment; values and sales since then are not seen.",
            "Only filings at the Conservation Commission count as outcomes, so projects away from wetlands are invisible and count as misses.",
            "A filing means a project was planned, not that Longfellow could win it.",
            f"Address matching found {len(matched_keys)} of {filing_addresses} filing addresses among residential parcels.",
        ],
    }
    OUT.write_text(json.dumps(out, indent=1))
    return out


if __name__ == "__main__":
    o = run()
    print(json.dumps({k: o[k] for k in ("parcels_total", "parcels_residential", "filing_addresses", "filing_addresses_matched", "top10_cut")}, indent=1))
    for t, r in o["results"].items():
        print(t, r["positives"], round(r["base_rate"], 4))
        for a in r["arms"]:
            print(f"  {a['arm'][:48]:<48} AUC {a['auc']}  " + "  ".join(f"top{x['top_pct']}%: {x['hits']}/{x['of']} lift {x['lift']:.1f}" for x in a["at"]))
    for x in o["reasons"]:
        print(f"  {x['lift']:>5} {x['parcels']:>6} {x['with_big_filing']:>4}  {x['reason']}")
