"""Run the labeled cases through each arm and write data/eval_results.json.

  uv run python -m wlq.eval          # rules-only + every model arm (needs ANTHROPIC_API_KEY; costs a few cents)
  uv run python -m wlq.eval --dry    # rules-only, free
"""
from __future__ import annotations

import json
import statistics
import sys
from datetime import datetime

from . import llm
from .config import ANTHROPIC_MODEL_FAST, ANTHROPIC_MODEL_STRONG, DATA
from .models import Lead
from .pipeline import qualify


def load_cases() -> list[dict]:
    return json.loads((DATA / "eval_cases.json").read_text())["cases"]


def run_arm(name: str, model: str | None, cases: list[dict]) -> tuple[dict, list[dict], list[dict]]:
    rows, misses = [], []
    for c in cases:
        lead = Lead(**c["lead"])
        r = qualify(lead, model=model, use_llm=model is not None)
        lab = c["label"]
        got_brand, got_tier = r["final"]["brand"], r["final"]["tier"]
        usage = (r.get("llm") or {}).get("usage") or {}
        row = {
            "id": lead.id, "brand_ok": got_brand == lab["brand"],
            "tier_label": lab.get("tier"), "tier_got": got_tier if got_brand == "longfellow" else None,
            "cost": usage.get("cost_usd", 0.0), "ms": usage.get("latency_ms", r["elapsed_ms"]),
            "invented": bool((r.get("llm") or {}).get("unsupported_numbers")),
            "llm_error": (r.get("llm") or {}).get("error"),
        }
        rows.append(row)
        if not row["brand_ok"]:
            misses.append({"id": lead.id, "arm": name, "expected": f"brand {lab['brand']}", "got": f"brand {got_brand}"})
        elif lab.get("tier") and row["tier_got"] != lab["tier"]:
            misses.append({"id": lead.id, "arm": name, "expected": f"tier {lab['tier']}", "got": f"tier {row['tier_got']}"})
        print(f"  {name:>18} {lead.id} brand={got_brand:<16} tier={str(got_tier):<5} label={lab['brand']}/{lab.get('tier')}"
              f" ${row['cost']:.5f} {row['ms']}ms{' ERR ' + row['llm_error'] if row['llm_error'] else ''}", flush=True)

    tiered = [r for r in rows if r["tier_label"]]
    hot = [r for r in tiered if r["tier_label"] == "hot"]
    true_hot = sum(1 for r in hot if r["tier_got"] == "hot")
    total_cost = sum(r["cost"] for r in rows)
    arm = {
        "arm": name,
        "routing_acc": f"{sum(r['brand_ok'] for r in rows)}/{len(rows)}",
        "tier_acc": f"{sum(r['tier_got'] == r['tier_label'] for r in tiered)}/{len(tiered)}",
        "hot_recall": f"{true_hot}/{len(hot)}",
        "false_hot": sum(1 for r in tiered if r["tier_got"] == "hot" and r["tier_label"] != "hot"),
        "invented": f"{sum(r['invented'] for r in rows)}/{len(rows)}" if model else None,
        "errors": sum(1 for r in rows if r["llm_error"]),
        "total_cost": round(total_cost, 5),
        "cost_per_lead": total_cost / len(rows),
        "cost_per_qualified": (total_cost / true_hot) if (model and true_hot) else None,
        "median_ms": int(statistics.median(r["ms"] for r in rows)),
    }
    return arm, rows, misses


def main(dry: bool = False) -> dict:
    cases = load_cases()
    arms_spec = [("rules only", None)]
    if not dry:
        models = [m for m in (sys.argv[sys.argv.index("--models") + 1].split(",") if "--models" in sys.argv else llm.available_models())]
        if not models:
            print("No API key in .env; running rules-only.")
        arms_spec += [(f"rules + {m}", m) for m in models if llm.available(m)]
    arms, all_misses, per_case = [], [], {}
    for name, model in arms_spec:
        a, rows, misses = run_arm(name, model, cases)
        arms.append(a)
        all_misses += misses
        per_case[name] = rows
    out = {
        "run_at": datetime.now().isoformat(timespec="seconds"),
        "n_cases": len(cases),
        "label_note": json.loads((DATA / "eval_cases.json").read_text())["rubric"]["authorship"],
        "arms": arms,
        "misses": all_misses,
        "per_case": per_case,
        "takeaway": "",
    }
    (DATA / "eval_results.json").write_text(json.dumps(out, indent=2))
    for a in arms:
        print(json.dumps({k: v for k, v in a.items()}, default=str))
    return out


if __name__ == "__main__":
    main(dry="--dry" in sys.argv)
