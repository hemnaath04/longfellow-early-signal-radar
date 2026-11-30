"""Real-label eval: can you tell a big residential job from its permit text?

Ground truth is Boston's own data: the declared valuation on each approved permit (data.boston.gov, PDDL).
No label here was written by us or by a model. Every arm sees the same permit minus the valuation.

Arms
  sql     - structured fields only (permit type + work type), a plain query
  keyword - regex over the scope text
  <model> - one structured-output call per permit reading type + scope text

  uv run python -m wlq.permit_eval                       # rules arms + every available model, small model x3 runs
  uv run python -m wlq.permit_eval --models gpt-6-luna --runs 1
"""
from __future__ import annotations

import json
import random
import re
import statistics
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from . import llm
from .config import DATA
from .db import connect

THRESHOLD = 250_000
SEED = 7
POP_SQL = """
SELECT permitnumber, worktype, permittypedescr, comments, declared_valuation, issued_date, zip, neighborhood
FROM boston_permits
WHERE permittypedescr IN ('Short Form Bldg Permit', 'Long Form/Alteration Permit', 'Erect/New Construction')
  AND worktype NOT IN ('NROCC', 'SOL', 'INSUL')
  AND declared_valuation >= 1000 AND length(comments) >= 20
"""

SYSTEM = """You read Boston residential building permits for a design-build firm that only wants big jobs.
Given the permit type, work type and the applicant's scope text, decide whether the project's declared cost is
$250,000 or more. You do not see the cost. Judge from the scope: gut renovations of whole units, additions,
new construction, change of occupancy with build-out, structural work and multi-unit scope point to big jobs;
single trades, roofs, windows, decks, small kitchens or baths, repairs and violations point to small ones.
Answer only from the text. reason: at most 15 words, quoting the scope words that decided it."""


class PermitRead(BaseModel):
    over_250k: bool
    scope: Literal["new_construction", "addition", "gut_or_whole_unit_renovation", "partial_renovation", "single_trade_or_repair",
                   "change_of_occupancy", "other"]
    confidence: Literal["low", "medium", "high"]
    reason: str = Field(description="At most 15 words quoting the decisive scope words.")


def sample(n_pos: int = 200, n_neg_easy: int = 100, n_neg_hard: int = 100) -> list[dict]:
    """Fixed-seed sample: 200 permits >= $250k, 100 under $100k, 100 'hard' ones at $100k-$249k."""
    rows = [dict(r) for r in connect().execute(POP_SQL).fetchall()]
    rng = random.Random(SEED)
    pos = [r for r in rows if r["declared_valuation"] >= THRESHOLD]
    easy = [r for r in rows if r["declared_valuation"] < 100_000]
    hard = [r for r in rows if 100_000 <= r["declared_valuation"] < THRESHOLD]
    out = rng.sample(pos, n_pos) + rng.sample(easy, n_neg_easy) + rng.sample(hard, n_neg_hard)
    for r in out:
        r["truth"] = r["declared_valuation"] >= THRESHOLD
        r["slice"] = "big" if r["truth"] else ("hard_negative" if r["declared_valuation"] >= 100_000 else "easy_negative")
    return out


def population_stats() -> dict:
    rows = connect().execute(POP_SQL).fetchall()
    big = sum(1 for r in rows if r["declared_valuation"] >= THRESHOLD)
    return {"population": len(rows), "big": big, "prevalence": round(big / len(rows), 4)}


# --- rule arms ---------------------------------------------------------------------------------------------------
def arm_sql(p: dict) -> bool:
    """What a plain query on structured columns can do: big if it is new construction, an addition, or a long-form interior/exterior job."""
    return p["permittypedescr"] == "Erect/New Construction" or p["worktype"] in ("ADDITION", "ERECT") or (
        p["permittypedescr"] == "Long Form/Alteration Permit" and p["worktype"] in ("INTEXT", "INTREN", "CHGOCC"))


BIG_RE = re.compile(r"\b(gut|full(y)? renovat|complete renovat|new construction|erect|construct (a )?new|addition|change (of )?occupancy|"
                    r"structural|new (single|two|three|1|2|3)[- ]famil|units|adu|dormer|underpin|foundation|whole house|entire)\b", re.I)
SMALL_RE = re.compile(r"\b(roof|window|siding|deck|porch|repair|replace in kind|violation|fence|skylight|stair|cabinet|"
                      r"insulation|chimney|gutter|patch|like for like)\b", re.I)


def arm_keyword(p: dict) -> bool:
    t = p["comments"] or ""
    return bool(BIG_RE.search(t)) and len(SMALL_RE.findall(t)) < 2


# --- model arm ---------------------------------------------------------------------------------------------------
def _user(p: dict) -> str:
    return json.dumps({"permit_type": p["permittypedescr"], "work_type": p["worktype"], "scope_text": p["comments"][:1200]})


def arm_model(model: str, cases: list[dict], workers: int = 8) -> list[dict]:
    def one(p):
        r = llm.call_json(model, SYSTEM, _user(p), PermitRead, "permit eval")
        d = r["data"]
        return {"pred": d.over_250k if d else None, "scope": d.scope if d else None, "reason": d.reason if d else None,
                "confidence": d.confidence if d else None, "cost": (r["usage"] or {}).get("cost_usd", 0.0),
                "ms": (r["usage"] or {}).get("latency_ms"), "error": r["error"]}
    with ThreadPoolExecutor(workers) as ex:
        return list(ex.map(one, cases))


def metrics(preds: list, cases: list[dict]) -> dict:
    tp = sum(1 for p, c in zip(preds, cases) if p and c["truth"])
    fp = sum(1 for p, c in zip(preds, cases) if p and not c["truth"])
    fn = sum(1 for p, c in zip(preds, cases) if not p and c["truth"])
    hard = [(p, c) for p, c in zip(preds, cases) if c["slice"] == "hard_negative"]
    prec = tp / (tp + fp) if tp + fp else 0.0
    rec = tp / (tp + fn) if tp + fn else 0.0
    return {"precision": round(prec, 3), "recall": round(rec, 3), "f1": round(2 * prec * rec / (prec + rec), 3) if prec + rec else 0.0,
            "accuracy": round(sum(1 for p, c in zip(preds, cases) if bool(p) == c["truth"]) / len(cases), 3),
            "hard_negative_false_alarms": f"{sum(1 for p, _ in hard if p)}/{len(hard)}",
            "errors": sum(1 for p in preds if p is None)}


def main() -> dict:
    cases = sample()
    runs = int(sys.argv[sys.argv.index("--runs") + 1]) if "--runs" in sys.argv else 3
    models = sys.argv[sys.argv.index("--models") + 1].split(",") if "--models" in sys.argv else llm.available_models()
    arms, per_case = [], {}
    for name, fn in (("sql (structured fields)", arm_sql), ("keyword (regex on text)", arm_keyword)):
        preds = [fn(c) for c in cases]
        arms.append({"arm": name, "model": None, "runs": 1, **metrics(preds, cases), "cost_per_1k": 0.0, "median_ms": 0})
        per_case[name] = preds
    for m in models:
        if not llm.available(m):
            continue
        n_runs = runs if m in ("gpt-6-luna", "claude-haiku-5-5") else 1  # small models get repeated runs; large ones cost ~20x
        run_metrics, all_preds = [], []
        for i in range(n_runs):
            out = arm_model(m, cases)
            preds = [o["pred"] for o in out]
            all_preds.append(preds)
            cost = sum(o["cost"] for o in out)
            run_metrics.append({**metrics(preds, cases), "cost": cost,
                                "median_ms": int(statistics.median(o["ms"] for o in out if o["ms"]))})
            per_case[f"{m} run{i + 1}"] = out
            print(m, f"run {i + 1}", run_metrics[-1], flush=True)
        f1s = [r["f1"] for r in run_metrics]
        agree = (sum(1 for k in range(len(cases)) if len({p[k] for p in all_preds}) == 1) / len(cases)) if n_runs > 1 else None
        arms.append({"arm": m, "model": m, "runs": n_runs, **run_metrics[0],
                     "f1_runs": f1s, "f1_spread": round(max(f1s) - min(f1s), 3), "run_agreement": round(agree, 3) if agree is not None else None,
                     "cost_per_1k": round(statistics.mean(r["cost"] for r in run_metrics) / len(cases) * 1000, 4),
                     "median_ms": run_metrics[0]["median_ms"]})
    out = {"run_at": datetime.now().isoformat(timespec="seconds"), "threshold": THRESHOLD, "n": len(cases), "seed": SEED,
           "sample": "200 permits >= $250k, 100 under $100k, 100 at $100k-$249k (hard negatives); fixed seed",
           "population": population_stats(),
           "label_source": "Declared valuation on Boston Approved Building Permits (data.boston.gov, PDDL). Not written by us or a model.",
           "caveats": ["Declared valuation is self-reported by applicants and often under-states cost.",
                       "Balanced sample: real prevalence of $250k+ jobs is much lower (see population), so real-world precision is lower than shown."],
           "arms": arms,
           "cases": [{k: c[k] for k in ("permitnumber", "worktype", "permittypedescr", "declared_valuation", "slice", "truth")}
                     | {"scope_text": c["comments"][:240]} for c in cases],
           "per_case": per_case}
    (DATA / "permit_eval_results.json").write_text(json.dumps(out, indent=1, default=str))
    for a in arms:
        print(json.dumps({k: a[k] for k in ("arm", "precision", "recall", "f1", "hard_negative_false_alarms", "cost_per_1k")}))
    return out


if __name__ == "__main__":
    main()
