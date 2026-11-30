"""Jev arm for the Boston permit eval: TypeSafe's non-LLM "System One" classifier on the same 400 permits.

Jev answers typed questions instead of writing text. Here it gets one yes/no ("noul") question with the same
guidance the LLM arms get, and returns a probability; 0.5 is the cut, fixed before looking at results
(tuning it on these 400 would grade the arm on its own training data).

Adds the arm to data/permit_eval_results.json without re-running the OpenAI arms.

  uv run python -m wlq.jev_arm            # 3 runs
  uv run python -m wlq.jev_arm --runs 1

Key: TYPESAFE_API_KEY in the environment, or read in place from ~/projects/jev-linkedin/.env (never copied).
"""
from __future__ import annotations

import json
import os
import statistics
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx

from . import llm
from .config import DATA
from .permit_eval import THRESHOLD, metrics, sample

API = "https://api.typesafe.ai/v1/systemone"
MODEL = "jev-latest"
# docs.typesafe.ai/models, checked 2026-11-29: $0.042 per million input tokens, output tokens free.
PRICE = {"in": 0.042, "out": 0.0, "cache_read": 0.0, "cache_write": 0.0}
CUT = 0.5
LABEL = "Jev 1.14 (TypeSafe, non-LLM classifier)"

QUESTION = {
    "over_250k": {
        "type": "noul",
        "instructions": (
            "This is a Boston residential building permit. You do not see its cost. Is the project's declared cost "
            f"${THRESHOLD:,} or more? Judge from the permit type, work type and scope text: gut renovations of whole "
            "units, additions, new construction, change of occupancy with build-out, structural work and multi-unit "
            "scope point to big jobs; single trades, roofs, windows, decks, small kitchens or baths, repairs and "
            "violations point to small ones."),
    }
}


def _key() -> str:
    k = os.environ.get("TYPESAFE_API_KEY")
    p = Path.home() / "projects/jev-linkedin/.env"
    if not k and p.exists():
        for line in p.read_text().splitlines():
            if line.startswith("TYPESAFE_API_KEY="):
                k = line.split("=", 1)[1].strip().strip("'\"")
    if not k:
        raise SystemExit("No TYPESAFE_API_KEY found.")
    return k


def _call(body: dict, key: str) -> dict:
    for attempt in range(5):
        try:
            r = httpx.post(API, json=body, headers={"Authorization": f"Bearer {key}"}, timeout=60)
        except httpx.TransportError:
            if attempt < 4:
                time.sleep(2 ** attempt * 3)
                continue
            raise
        if r.status_code in (429, 500, 502, 503, 504) and attempt < 4:
            time.sleep(2 ** attempt * 3)
            continue
        if r.status_code != 200:
            raise RuntimeError(f"Jev HTTP {r.status_code}: {r.text[:200]}")
        return r.json()


def run(cases: list[dict], key: str, workers: int = 4) -> list[dict]:
    def one(p):
        state = {"permit_type": p["permittypedescr"], "work_type": p["worktype"], "scope_text": p["comments"][:1200]}
        t0 = time.time()
        try:
            r = _call({"model": MODEL, "state": state, "questions": QUESTION}, key)
        except Exception as e:  # one bad call must not sink the run; it counts as an error
            return {"pred": None, "p": None, "reason": None, "cost": 0.0, "ms": None, "error": str(e)[:200], "model": None}
        ms = int((time.time() - t0) * 1000)
        prob = r["answers"]["over_250k"]["noul"]
        u = r.get("usage") or {}
        tin, tout = u.get("input_tokens", 0), u.get("output_tokens", 0)
        cost = (tin * PRICE["in"] + tout * PRICE["out"]) / 1e6
        llm.log_call("permit eval", r.get("model") or MODEL, (tin, tout, 0, 0), cost, ms)
        return {"pred": prob >= CUT, "p": round(prob, 3), "reason": None, "cost": cost, "ms": ms, "error": None,
                "model": r.get("model")}
    with ThreadPoolExecutor(workers) as ex:
        return list(ex.map(one, cases))


def compare(res: dict, a_key: str, b_key: str, n_boot: int = 5000) -> dict:
    """Paired bootstrap of the F1 gap between two arms' run-1 predictions on the same 400 permits."""
    import random
    truth = [c["truth"] for c in res["cases"]]
    pa = [x["pred"] if isinstance(x, dict) else x for x in res["per_case"][a_key]]
    pb = [x["pred"] if isinstance(x, dict) else x for x in res["per_case"][b_key]]

    def f1(p, idx):
        tp = sum(1 for i in idx if p[i] and truth[i])
        fp = sum(1 for i in idx if p[i] and not truth[i])
        fn = sum(1 for i in idx if not p[i] and truth[i])
        return 2 * tp / (2 * tp + fp + fn) if tp else 0.0
    rng, n = random.Random(1), len(truth)
    diffs = sorted(f1(pa, idx) - f1(pb, idx) for idx in ([rng.randrange(n) for _ in range(n)] for _ in range(n_boot)))
    return {"vs": b_key.replace(" run1", ""), "f1_gap": round(f1(pa, range(n)) - f1(pb, range(n)), 3),
            "ci95": [round(diffs[int(n_boot * .025)], 3), round(diffs[int(n_boot * .975)], 3)]}


def finish(res: dict, name: str) -> None:
    for a in res["arms"]:
        if str(a.get("model") or "").startswith("jev"):
            a["arm"], a["kind"] = LABEL, "classifier"
            if "gpt-6-luna run1" in res["per_case"]:
                a["compare"] = compare(res, f"{name} run1", "gpt-6-luna run1")


def main() -> dict:
    if "--recompare" in sys.argv:  # relabel + recompute the comparison on saved results, no API calls
        path = DATA / "permit_eval_results.json"
        res = json.loads(path.read_text())
        name = next(a["model"] for a in res["arms"] if str(a.get("model") or "").startswith("jev"))
        finish(res, name)
        path.write_text(json.dumps(res, indent=1, default=str))
        return next(a for a in res["arms"] if a.get("kind") == "classifier")
    n_runs = int(sys.argv[sys.argv.index("--runs") + 1]) if "--runs" in sys.argv else 3
    path = DATA / "permit_eval_results.json"
    res = json.loads(path.read_text())
    cases = sample()
    assert [c["permitnumber"] for c in cases] == [c["permitnumber"] for c in res["cases"]], "sample drifted from the saved eval"
    key = _key()
    runs, all_preds, name = [], [], None
    for i in range(n_runs):
        out = run(cases, key)
        preds = [o["pred"] for o in out]
        all_preds.append(preds)
        name = name or next((o["model"] for o in out if o["model"]), MODEL)
        m = {**metrics(preds, cases), "cost": sum(o["cost"] for o in out),
             "median_ms": int(statistics.median(o["ms"] for o in out if o["ms"]))}
        runs.append(m)
        res["per_case"][f"{name} run{i + 1}"] = out
        print(name, f"run {i + 1}", m, flush=True)
    f1s = [r["f1"] for r in runs]
    agree = sum(1 for k in range(len(cases)) if len({p[k] for p in all_preds}) == 1) / len(cases) if n_runs > 1 else None
    arm = {"arm": name, "model": name, "runs": n_runs, **runs[0], "f1_runs": f1s, "f1_spread": round(max(f1s) - min(f1s), 3),
           "run_agreement": round(agree, 3) if agree is not None else None,
           "cost_per_1k": round(statistics.mean(r["cost"] for r in runs) / len(cases) * 1000, 4),
           "median_ms": runs[0]["median_ms"], "kind": "classifier",
           "note": f"Non-LLM classifier (TypeSafe Jev): one yes/no question, probability cut at {CUT}, fixed before scoring."}
    res["arms"] = [a for a in res["arms"] if not str(a.get("model") or "").startswith("jev")] + [arm]
    res["per_case"] = {k: v for k, v in res["per_case"].items() if not k.startswith("jev") or k.startswith(name)}
    finish(res, name)
    res["jev_added_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    path.write_text(json.dumps(res, indent=1, default=str))
    print(json.dumps({k: arm[k] for k in ("arm", "precision", "recall", "f1", "f1_runs", "hard_negative_false_alarms",
                                          "cost_per_1k", "median_ms", "run_agreement", "errors")}))
    return arm


if __name__ == "__main__":
    main()
