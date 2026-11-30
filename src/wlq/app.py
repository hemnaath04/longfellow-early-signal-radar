"""Local demo server: uvicorn wlq.app:app --port 8765"""
from __future__ import annotations

import json
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse

from . import jev_arm, llm
from .config import ANTHROPIC_MODEL_FAST, ANTHROPIC_MODEL_STRONG, DATA, SOURCES
from .db import connect
from .models import Lead
from .pipeline import qualify

app = FastAPI(title="Waterside lead qualifier (demo)")
STATIC = Path(__file__).parent / "static"
ALLOWED_MODELS = {"none", *llm.PRICES}


@app.get("/")
def index():
    return FileResponse(STATIC / "radar.html")


@app.get("/static/map3d.js")
def map3d():
    return FileResponse(STATIC / "map3d.js", media_type="text/javascript")


@app.get("/inbound")
def inbound():
    return FileResponse(STATIC / "index.html")


@app.get("/api/status")
def status():
    conn = connect()
    f = conn.execute("SELECT count(*) n, min(meeting_date) a, max(meeting_date) b FROM filings").fetchone()
    spend = conn.execute("SELECT count(*) n, coalesce(sum(cost_usd),0) c FROM llm_calls").fetchone()
    return {"llm_available": llm.available(), "models": llm.available_models(),
            "prices": {m: llm.PRICES[m] for m in llm.available_models()},
            "filings": {"count": f["n"], "from": f["a"], "to": f["b"]},
            "llm_spend": {"calls": spend["n"], "usd": round(spend["c"], 4)}, "sources": SOURCES}


@app.post("/api/qualify")
def api_qualify(lead: Lead, model: str = "none"):
    if model not in ALLOWED_MODELS:
        raise HTTPException(400, "unknown model")
    return JSONResponse(qualify(lead, model=None if model == "none" else model, use_llm=model != "none"))


@app.get("/api/eval")
def api_eval():
    p = DATA / "eval_results.json"
    if not p.exists():
        return {"available": False}
    out = json.loads(p.read_text())
    out["label_note"] = json.loads((DATA / "eval_cases.json").read_text())["rubric"]["authorship"]
    t = DATA / "eval_takeaway.txt"  # summary of the numbers (drafted with Claude, reviewed by Hemnaath), kept separate so a re-run can't overwrite it
    if t.exists():
        out["takeaway"] = t.read_text().strip()
    return {"available": True, **out}


@app.get("/api/eval_leads")
def api_eval_leads():
    from .eval import load_cases

    return [{"id": c["lead"]["id"], "label": c["label"], "lead": c["lead"]} for c in load_cases()]


# ---------------------------------------------------------------------------------------------------------------
# Early-signal radar (Longfellow, Falmouth) + real-label permit eval + market map + costs + sources
# ---------------------------------------------------------------------------------------------------------------
from pydantic import BaseModel as _BM  # noqa: E402

from . import agent, triage  # noqa: E402

AGENT_RUNS = "CREATE TABLE IF NOT EXISTS agent_runs (item_key TEXT, model TEXT, result TEXT, ran_at TEXT DEFAULT (datetime('now')), PRIMARY KEY(item_key, model))"


@app.get("/api/radar")
def api_radar():
    return triage.summary()


class DiveReq(_BM):
    item_key: str
    model: str = "gpt-6-luna"
    refresh: bool = False


@app.post("/api/deep_dive")
def api_deep_dive(req: DiveReq):
    if req.model not in llm.PRICES:
        raise HTTPException(400, "unknown model")
    conn = connect()
    conn.execute(AGENT_RUNS)
    if not req.refresh:
        row = conn.execute("SELECT result, ran_at FROM agent_runs WHERE item_key=? AND model=?", (req.item_key, req.model)).fetchone()
        if row:  # saved run: the demo still works offline
            return {**json.loads(row["result"]), "cached_at": row["ran_at"]}
    row = conn.execute("SELECT payload FROM radar WHERE item_key=?", (req.item_key,)).fetchone()
    if not row:
        raise HTTPException(404, "not on the radar")
    c = json.loads(row["payload"])
    res = agent.deep_dive(f"{c['address']}, {c['village']}, MA", c["description"], req.model)
    if not res.get("error"):
        with conn:
            conn.execute("INSERT OR REPLACE INTO agent_runs(item_key, model, result) VALUES(?,?,?)", (req.item_key, req.model, json.dumps(res, default=str)))
    return res


@app.get("/api/permit_eval")
def api_permit_eval():
    p = DATA / "permit_eval_results.json"
    if not p.exists():
        return {"available": False}
    d = json.loads(p.read_text())
    cases, per = d.pop("cases"), d.pop("per_case")
    # A few real misses per arm so the screen can show where each approach fails.
    misses = {}
    for arm, preds in per.items():
        if arm.endswith(("run2", "run3")):
            continue
        out = []
        for c, p_ in zip(cases, preds):
            pred = p_["pred"] if isinstance(p_, dict) else p_
            if pred is not None and bool(pred) != c["truth"]:
                out.append({**c, "pred": pred, "reason": p_.get("reason") if isinstance(p_, dict) else None})
        misses[arm.replace(" run1", "")] = {"count": len(out), "examples": out[:6]}
    return {"available": True, **d, "misses": misses}


@app.get("/api/labels")
def api_labels():
    return triage.label_sample()


class LabelReq(_BM):
    item_key: str
    label: str


@app.post("/api/labels")
def api_save_label(req: LabelReq):
    try:
        triage.save_label(req.item_key, req.label)
    except ValueError:
        raise HTTPException(400, "bad label")
    return {"ok": True}


@app.get("/api/human_eval")
def api_human_eval():
    return triage.human_eval()


@app.get("/api/market")
def api_market():
    conn = connect()
    since = conn.execute("SELECT date(max(issued_date), '-12 months') FROM boston_permits").fetchone()[0]
    # The permit CSV's lat/long columns are empty, so ZIPs are placed at Census ZCTA internal points (public domain).
    cent = json.loads((DATA / "zcta_centroids.json").read_text())["centroids"]
    zips = []
    for r in conn.execute(
            "SELECT zip, (SELECT b2.neighborhood FROM boston_permits b2 WHERE b2.zip = boston_permits.zip"
            " GROUP BY b2.neighborhood ORDER BY count(*) DESC LIMIT 1) neighborhood,"  # most common label, not max()
            " count(*) n, round(sum(declared_valuation)) total"
            " FROM boston_permits WHERE declared_valuation >= 250000 AND issued_date >= ?"
            " AND permittypedescr IN ('Short Form Bldg Permit','Long Form/Alteration Permit','Erect/New Construction')"
            " GROUP BY zip ORDER BY n DESC", (since,)):
        if r["zip"] in cent:
            zips.append({**dict(r), "lat": cent[r["zip"]][0], "lon": cent[r["zip"]][1]})
    radar = triage.summary()
    pts = [{"item_key": c["item_key"], "lat": c["geocode"]["lat"], "lon": c["geocode"]["lon"], "village": c["village"], "fit": c["read"]["fit"],
            "scope": c["read"]["scope"], "score": c["rank_score"], "last_seen": c["last_seen"]}
           for c in radar["candidates"] if c.get("geocode")]
    # Real ZIP boundaries (Census ZCTA, public domain) so each ZIP is extruded as its own shape.
    shapes = {"type": "FeatureCollection", "features": []}
    from .config import require_licensed
    require_licensed("census_zcta_shapes")
    shp = DATA / "zcta_boston.geojson"
    if shp.exists():
        byzip = {z["zip"]: z for z in zips}
        for f in json.loads(shp.read_text())["features"]:
            z = byzip.get(f["properties"]["ZCTA5"])
            if z:
                shapes["features"].append({"type": "Feature", "geometry": f["geometry"],
                                           "properties": {"zip": z["zip"], "n": z["n"], "total": z["total"], "neighborhood": z["neighborhood"]}})
    return {"boston": {"since": since, "by_zip": zips, "shapes": shapes, "source": SOURCES["boston_permits"]["name"]},
            "falmouth": {"points": pts, "by_village": radar["by_village"], "source": SOURCES["falmouth_concom"]["name"]}}


@app.get("/api/costs")
def api_costs():
    conn = connect()
    rows = [dict(r) for r in conn.execute(
        "SELECT purpose, model, count(*) calls, round(sum(cost_usd),5) usd, round(avg(cost_usd),7) per_call,"
        " cast(avg(latency_ms) as int) avg_ms, sum(input_tokens) tin, sum(output_tokens) tout, sum(cache_read_tokens) tcache"
        " FROM llm_calls GROUP BY purpose, model ORDER BY purpose, usd DESC")]
    return {"by_purpose": rows, "prices": {**llm.PRICES, "jev-1.14.0": jev_arm.PRICE},
            "notes": ["Prices are list prices checked 2026-11-28 (developers.openai.com/api/docs/pricing, Anthropic pricing).",
                      "Batch APIs bill at half the standard rate on both vendors; triage and evals are not latency-sensitive, so they could run as batch.",
                      "Prompt caching only kicks in above a minimum prompt length (about 1,024 tokens); these prompts are shorter, so cache reads stay near zero.",
                      "Jev (TypeSafe) bills $0.042 per million input tokens and nothing for output (docs.typesafe.ai/models, checked 2026-11-29)."]}


@app.get("/api/sources")
def api_sources():
    return SOURCES


@app.get("/api/profile")
def api_profile():
    return json.loads((DATA / "longfellow_projects.json").read_text())


@app.get("/api/lookalike")
def api_lookalike():
    p = DATA / "lookalike_results.json"
    return json.loads(p.read_text()) if p.exists() else {"available": False}


@app.get("/api/agent_runs")
def api_agent_runs():
    """Every saved research-agent run (the static copy ships the same map as agent_runs.json)."""
    conn = connect()
    conn.execute(AGENT_RUNS)
    return {r["item_key"]: {**json.loads(r["result"]), "cached_at": r["ran_at"]}
            for r in conn.execute("SELECT item_key, result, ran_at FROM agent_runs WHERE model=?", ("gpt-6-luna",))}


# Rep's working status per lead. A label for the rep's own triage, not an outreach record.
LEAD_STATUSES = ("new", "watching", "pursue", "not_a_fit")
LEAD_STATUS = ("CREATE TABLE IF NOT EXISTS lead_status (item_key TEXT PRIMARY KEY, status TEXT NOT NULL,"
               " updated_at TEXT NOT NULL DEFAULT (datetime('now')))")


@app.get("/api/lead_status")
def api_lead_status():
    conn = connect()
    conn.execute(LEAD_STATUS)
    return {r["item_key"]: r["status"] for r in conn.execute("SELECT item_key, status FROM lead_status")}


class StatusReq(_BM):
    item_key: str
    status: str


@app.post("/api/lead_status")
def api_set_lead_status(req: StatusReq):
    if req.status not in LEAD_STATUSES:
        raise HTTPException(400, "bad status")
    conn = connect()
    conn.execute(LEAD_STATUS)
    with conn:
        if req.status == "new":
            conn.execute("DELETE FROM lead_status WHERE item_key=?", (req.item_key,))
        else:
            conn.execute("INSERT OR REPLACE INTO lead_status(item_key, status, updated_at) VALUES(?,?,datetime('now'))",
                         (req.item_key, req.status))
    return {"ok": True}
