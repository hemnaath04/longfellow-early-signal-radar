"""Early-signal radar for Longfellow's home market: Falmouth Conservation Commission filings.

A raze-and-rebuild, new-dwelling or addition filing at ConCom comes before the building permit, so it is the
earliest public sign of a big project. Steps:
  1. code: de-duplicate repeated hearings and sort each filing into big / noise / unclear with two regexes
  2. model: read only what code could not settle (big + unclear), one cheap structured call each
  3. code: look up the property (parcel, flood zone) for real candidates and rank them

  uv run python -m wlq.triage                 # build with the first available model
  uv run python -m wlq.triage --model gpt-6-luna
"""
from __future__ import annotations

import hashlib
import json
import random
import re
import sys
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

from . import llm
from .config import DATA
from .db import connect
from .enrich import enrich
from .falmouth import clean_description
from .models import Lead
from .score import score_longfellow

BIG_RE = re.compile(r"\b(raze|demolish|demolition|tear ?down|rebuild|new (single[- ]family )?dwelling|construct (a |an )?(new )?"
                    r"(single[- ]family )?(dwelling|house|home)|additions?|second stor(y|ey)|reconstruct (a |an |the )?(existing )?"
                    r"(single[- ]family )?dwelling)\b", re.I)
NOISE_RE = re.compile(r"\b(dock|pier|float|ramp|septic|sewage|title (5|v)|soil absorption|cesspool|planting|vegetation|prune|tree|"
                      r"invasive|revetment|nourishment|dredg|fence|shed|patio|walkway|driveway|stair|deck|retaining|hardscape|"
                      r"extension|certificate of compliance|unpermitted|mooring|boardwalk|landscap|drywell|wall|beach|culvert|pipe|leaching|pump|"
                      r"marsh|violation|restoration|jetty|groin|bulkhead|sand|lawn|irrigation|solar|generator)(?:s|es)?\b", re.I)

SCHEMA = """
CREATE TABLE IF NOT EXISTS filing_reads (
    item_key TEXT, model TEXT, scope TEXT, fit TEXT, reason TEXT, cost_usd REAL, latency_ms INTEGER, error TEXT,
    run_at TEXT NOT NULL DEFAULT (datetime('now')), PRIMARY KEY(item_key, model)
);
CREATE TABLE IF NOT EXISTS radar (
    item_key TEXT PRIMARY KEY, model TEXT, payload TEXT NOT NULL, built_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS human_labels (
    item_key TEXT PRIMARY KEY, label TEXT NOT NULL, labeled_at TEXT NOT NULL DEFAULT (datetime('now'))
);
"""

Scope = Literal["teardown_rebuild", "new_home", "addition", "major_renovation", "small_structure", "site_or_landscape",
                "septic_or_utility", "admin_or_enforcement", "other"]


class FilingRead(BaseModel):
    scope: Scope
    fit: Literal["strong", "possible", "none"] = Field(description="Fit for a high-end architect + design-build firm.")
    reason: str = Field(description="One sentence, at most 20 words, quoting the filing's own words.")


def _profile_text() -> str:
    p = json.loads((DATA / "longfellow_projects.json").read_text())["projects"]
    lines = [f"- {x['name']} ({x['town']}): {x['kind']}" + (f", {x['sqft']:,} sf" if x.get("sqft") else "") for x in p]
    return "\n".join(lines)


SYSTEM = f"""You screen Falmouth, MA Conservation Commission filings for Longfellow Design Build, an architect +
builder that takes on custom homes, teardown/rebuilds, additions and whole-house renovations. Its own published
projects (from longfellowdb.com):
{_profile_text()}

For one filing, classify the construction scope from its text and judge fit:
- strong: a new or rebuilt house, a real addition, or a whole-house renovation
- possible: meaningful building work that could grow (dormer, sunroom rebuild, garage with living space, amended addition)
- none: docks, septic, plantings, fences, sheds, decks, walls, paperwork, enforcement
Use only the filing text. Do not guess who the owner is."""


def item_key(address: str, village: str, desc: str) -> str:
    return hashlib.sha1(f"{address}|{village}|{desc.lower()[:80]}".encode()).hexdigest()[:12]


# Any mention of the house itself keeps a filing away from the noise pile, so code never drops a real project.
BUILDING_RE = re.compile(r"\b(dwelling|house|home|garage|sunroom|porch|dormer|renovat\w*|room|foundation|pool house|guest|cottage|"
                         r"enlarge|expand|expansion|structure)\b", re.I)


def code_bucket(desc: str) -> str:
    if BIG_RE.search(desc):
        return "big"
    if NOISE_RE.search(desc) and not BUILDING_RE.search(desc):
        return "noise"
    return "unclear"


def items() -> list[dict]:
    """One row per distinct filing (repeated or continued hearings collapsed), newest first."""
    groups: dict[str, dict] = {}
    hearings = defaultdict(list)
    for r in connect().execute("SELECT meeting_date, address, village, description, dep_number, source_url FROM filings"):
        desc = clean_description(r["description"])
        k = item_key(r["address"], r["village"], desc)
        hearings[k].append(r["meeting_date"])
        if k not in groups or r["meeting_date"] > groups[k]["last_seen"]:
            groups[k] = {"item_key": k, "address": r["address"], "village": r["village"], "description": desc,
                         "dep_number": r["dep_number"], "source_url": r["source_url"], "last_seen": r["meeting_date"]}
    out = []
    for k, g in groups.items():
        out.append({**g, "first_seen": min(hearings[k]), "hearings": len(hearings[k]), "bucket": code_bucket(g["description"])})
    return sorted(out, key=lambda x: x["last_seen"], reverse=True)


def read_filing(model: str, it: dict) -> dict:
    r = llm.call_json(model, SYSTEM, json.dumps({"filing": it["description"]}), FilingRead, "filing read")
    d, u = r["data"], r["usage"] or {}
    row = {"item_key": it["item_key"], "model": model, "scope": d.scope if d else None, "fit": d.fit if d else None,
           "reason": d.reason if d else None, "cost_usd": u.get("cost_usd", 0.0), "latency_ms": u.get("latency_ms"), "error": r["error"]}
    conn = connect()
    try:
        with conn:
            conn.execute("INSERT OR REPLACE INTO filing_reads(item_key, model, scope, fit, reason, cost_usd, latency_ms, error)"
                         " VALUES(:item_key,:model,:scope,:fit,:reason,:cost_usd,:latency_ms,:error)", row)
    finally:
        conn.close()
    return row


def build(model: str, workers: int = 8) -> dict:
    conn = connect()
    conn.executescript(SCHEMA)
    its = items()
    to_read = [i for i in its if i["bucket"] != "noise"]
    done = {r["item_key"] for r in conn.execute("SELECT item_key FROM filing_reads WHERE model=? AND error IS NULL", (model,))}
    with ThreadPoolExecutor(workers) as ex:
        list(ex.map(lambda i: read_filing(model, i), [i for i in to_read if i["item_key"] not in done]))
    reads = {r["item_key"]: dict(r) for r in conn.execute("SELECT * FROM filing_reads WHERE model=?", (model,))}
    cands = [i for i in to_read if (reads.get(i["item_key"]) or {}).get("fit") in ("strong", "possible")]
    payloads = []
    for c in cands:
        e = enrich(Lead(address=f"{c['address']}, {c['village']}, MA", project_types=[]))
        score, points = score_longfellow(Lead(), e["facts"])
        rd = reads[c["item_key"]]
        fit_pts = 25 if rd["fit"] == "strong" else 10
        months_old = (date.today() - date.fromisoformat(c["last_seen"])).days / 30.4
        recency = 10 if months_old <= 6 else 5 if months_old <= 12 else 0
        payload = {**c, "read": {k: rd[k] for k in ("scope", "fit", "reason", "cost_usd")},
                   "facts": e["facts"], "geocode": e["geocode"], "notes": e["notes"],
                   "rank_score": score + fit_pts + recency,  # plain sum of the listed points, so every point is explained
                   "rank_points": points + [{"points": fit_pts, "why": f"Model read the filing as a {rd['fit']} fit ({rd['scope']})", "fact_keys": []},
                                            {"points": recency, "why": f"Last heard {c['last_seen']}", "fact_keys": []}]}
        payloads.append((c["item_key"], model, json.dumps(payload, default=str)))
    # Write only after every lookup is done: enrichment writes its HTTP cache on other connections, so holding a
    # write transaction open across the loop would lock the database.
    with conn:
        conn.execute("DELETE FROM radar")
        conn.executemany("INSERT OR REPLACE INTO radar(item_key, model, payload) VALUES(?,?,?)", payloads)
    spend = conn.execute("SELECT count(*) n, coalesce(sum(cost_usd),0) c FROM filing_reads WHERE model=?", (model,)).fetchone()
    return {"distinct_filings": len(its), "noise_by_code": len(its) - len(to_read), "read_by_model": len(to_read),
            "candidates": len(cands), "model": model, "model_calls": spend["n"], "model_cost_usd": round(spend["c"], 5)}


def summary() -> dict:
    conn = connect()
    conn.executescript(SCHEMA)
    its = items()
    rows = [json.loads(r["payload"]) for r in conn.execute("SELECT payload FROM radar")]
    rows.sort(key=lambda x: x["rank_score"], reverse=True)
    m = conn.execute("SELECT model FROM radar LIMIT 1").fetchone()
    model = m["model"] if m else None
    reads = conn.execute("SELECT count(*) n, coalesce(sum(cost_usd),0) c, avg(latency_ms) ms FROM filing_reads WHERE model=?", (model,)).fetchone()
    by_bucket = defaultdict(int)
    for i in its:
        by_bucket[i["bucket"]] += 1
    by_village = defaultdict(lambda: {"all": 0, "big": 0})
    for i in its:
        by_village[i["village"]]["all"] += 1
    for c in rows:
        if c["read"]["fit"] == "strong":
            by_village[c["village"]]["big"] += 1
    return {"funnel": {"raw_agenda_items": conn.execute("SELECT count(*) FROM filings").fetchone()[0], "distinct_filings": len(its),
                       "dropped_by_code": by_bucket["noise"], "read_by_model": by_bucket["big"] + by_bucket["unclear"],
                       "candidates": len(rows), "strong": sum(1 for c in rows if c["read"]["fit"] == "strong")},
            "model": model, "model_cost_usd": round(reads["c"], 5), "model_calls": reads["n"], "avg_ms": int(reads["ms"] or 0),
            "date_range": [min(i["first_seen"] for i in its), max(i["last_seen"] for i in its)],
            "by_village": dict(by_village), "candidates": rows}


# --- human labels: Hemnaath labels a fixed sample himself, so triage is checked against a person ------------------
LABELS = ("big_project", "small_project", "not_building")


def label_sample(n_big: int = 20, n_unclear: int = 15, n_noise: int = 15) -> list[dict]:
    its = items()
    rng = random.Random(11)
    pick = []
    for b, n in (("big", n_big), ("unclear", n_unclear), ("noise", n_noise)):
        pool = [i for i in its if i["bucket"] == b]
        pick += rng.sample(pool, min(n, len(pool)))
    rng.shuffle(pick)
    labels = {r["item_key"]: r["label"] for r in connect().execute("SELECT item_key, label FROM human_labels")}
    return [{"item_key": p["item_key"], "description": p["description"], "village": p["village"], "label": labels.get(p["item_key"])} for p in pick]


def save_label(key: str, label: str) -> None:
    if label not in LABELS:
        raise ValueError(label)
    conn = connect()
    conn.executescript(SCHEMA)
    conn.execute("INSERT OR REPLACE INTO human_labels(item_key, label) VALUES(?,?)", (key, label))
    conn.commit()


def human_eval(model: str | None = None) -> dict:
    """Compare code-only and model triage to Hemnaath's own labels (big_project vs everything else)."""
    conn = connect()
    conn.executescript(SCHEMA)
    sample = {s["item_key"]: s for s in label_sample()}
    labels = {r["item_key"]: r["label"] for r in conn.execute("SELECT item_key, label FROM human_labels") if r["item_key"] in sample}
    if not labels:
        return {"labeled": 0, "needed": len(sample)}
    its = {i["item_key"]: i for i in items()}
    models = [model] if model else [r["model"] for r in conn.execute("SELECT DISTINCT model FROM filing_reads")]
    arms = {"code only (regex)": {k: its[k]["bucket"] == "big" for k in labels}}
    for m in models:
        need = [its[k] for k in labels if not conn.execute("SELECT 1 FROM filing_reads WHERE item_key=? AND model=? AND error IS NULL", (k, m)).fetchone()]
        if need and llm.available(m):
            with ThreadPoolExecutor(8) as ex:
                list(ex.map(lambda i: read_filing(m, i), need))
        reads = {r["item_key"]: r["fit"] for r in conn.execute("SELECT item_key, fit FROM filing_reads WHERE model=?", (m,))}
        arms[f"{m} (reads text)"] = {k: reads.get(k) == "strong" for k in labels}
    out = []
    for name, pred in arms.items():
        tp = sum(1 for k in labels if pred[k] and labels[k] == "big_project")
        fp = sum(1 for k in labels if pred[k] and labels[k] != "big_project")
        fn = sum(1 for k in labels if not pred[k] and labels[k] == "big_project")
        agree = sum(1 for k in labels if pred[k] == (labels[k] == "big_project"))
        out.append({"arm": name, "agree": f"{agree}/{len(labels)}", "tp": tp, "fp": fp, "fn": fn,
                    "disagreements": [{"description": its[k]["description"][:160], "human": labels[k], "pred_big": pred[k]}
                                      for k in labels if pred[k] != (labels[k] == "big_project")][:8]})
    return {"labeled": len(labels), "needed": len(sample), "arms": out, "labeler": "Hemnaath (not the model, not Claude)"}


if __name__ == "__main__":
    m = sys.argv[sys.argv.index("--model") + 1] if "--model" in sys.argv else (llm.available_models() or [None])[0]
    print(json.dumps(build(m), indent=1))
