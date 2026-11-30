"""qualify(lead) = enrich (code) -> rules score + route (code) -> brief (model, optional) -> checks (code) -> ads payload."""
from __future__ import annotations

import hashlib
import re
import time
from datetime import datetime, timezone

from . import llm
from .config import ANTHROPIC_MODEL_FAST, SOURCES
from .enrich import enrich
from .models import Lead
from .score import route_rules, score_longfellow, tier

# What a qualified lead is worth to bidding. Placeholder business inputs, meant to be replaced by
# Waterside's real average project value and close rate. Shown on screen as assumptions.
VALUE_ASSUMPTIONS = {"longfellow": {"avg_project_value": 900_000, "close_rate_by_tier": {"hot": 0.10, "warm": 0.04, "cold": 0.01}}}


def check_claims(reason: str, facts: dict, message: str) -> list[str]:
    """Flag numbers in the model's reason that appear neither in the facts nor in the person's message."""
    allowed = set()
    for f in facts.values():
        vals = f["value"] if isinstance(f["value"], list) else [f["value"]]
        for v in vals:
            for n in re.findall(r"\d[\d,.]*", str(v)):
                allowed.add(n.replace(",", "").rstrip("."))
    for n in re.findall(r"\d[\d,.]*", message):
        allowed.add(n.replace(",", "").rstrip("."))
    problems = []
    for raw in re.findall(r"\$?\d[\d,.]*[KkMm%]?", reason):
        n = raw.lstrip("$").rstrip("KkMm%").replace(",", "").rstrip(".")
        if not n or n in allowed:
            continue
        # tolerate rounding like "$1.6M" for 1595000, "85%" for 0.85, "2 years" for 1.7
        try:
            x = float(n) * (1_000_000 if raw[-1:] in "Mm" else 1_000 if raw[-1:] in "Kk" else 1)
        except ValueError:
            continue
        if raw.endswith("%"):
            x = x / 100
        close = any(_close(x, a) for a in allowed)
        if not close:
            problems.append(raw)
    return problems


def _close(x: float, a: str) -> bool:
    try:
        y = float(a)
    except ValueError:
        return False
    return y != 0 and abs(x - y) / abs(y) <= 0.06 or (abs(y) < 50 and abs(x - y) <= 0.6)


def ads_payload(lead: Lead, brand: str, final_tier: str) -> dict | None:
    """Dry-run Google Ads offline conversion via the Data Manager API (events.ingest). Never sent.

    Google moved offline conversion imports to the Data Manager API on 2026-06-15; the older
    Google Ads API UploadClickConversions path is not the route for a new integration.
    Field names follow developers.google.com/data-manager/api/devguides/events/google-ads/offline/send-events.
    """
    if brand != "longfellow" or final_tier == "cold":
        return None
    a = VALUE_ASSUMPTIONS["longfellow"]
    value = round(a["avg_project_value"] * a["close_rate_by_tier"][final_tier], 2)
    event = {
        "conversionValue": value,
        "currency": "USD",
        "eventTimestamp": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
        "transactionId": f"lead-{lead.id or hashlib.sha1(lead.email.encode()).hexdigest()[:10]}",
        "eventSource": "WEB",
    }
    if lead.gclid:
        event["adIdentifiers"] = {"gclid": lead.gclid}
    if lead.email:
        event["userData"] = {"userIdentifiers": [{"emailAddress": hashlib.sha256(lead.email.strip().lower().encode()).hexdigest()}]}
    return {
        "dry_run": True,
        "service": "Data Manager API v1 events.ingest (validateOnly)",
        "why": f"Tells Google this click became a {final_tier} lead worth ~${value:,.0f} in expected revenue, so bidding learns from qualified leads instead of form fills.",
        "value_assumptions": a,
        "request": {
            "destinations": [{"operatingAccount": {"accountType": "GOOGLE_ADS", "accountId": "<CUSTOMER_ID>"},
                              "productDestinationId": "<QUALIFIED_LEAD_CONVERSION_ACTION_ID>"}],
            "encoding": "HEX",
            "consent": {"adUserData": "<FROM_FORM_CONSENT>", "adPersonalization": "<FROM_FORM_CONSENT>"},
            "events": [event],
            "validateOnly": True,
        },
    }


def qualify(lead: Lead, model: str | None = None, use_llm: bool = True) -> dict:
    model = model or (llm.available_models() or [ANTHROPIC_MODEL_FAST])[0]
    t0 = time.perf_counter()
    e = enrich(lead)
    facts = e["facts"]
    rules_brand, hits = route_rules(lead)
    rules_score, points = score_longfellow(lead, facts)
    out = {
        "lead": lead.model_dump(),
        "geocode": e["geocode"],
        "facts": facts,
        "notes": e["notes"],
        "rules": {"brand": rules_brand, "keyword_hits": hits, "score": rules_score, "tier": tier(rules_score), "points": points},
        "llm": None,
        "sources": {k: SOURCES[k] for k in sorted({f["source"] for f in facts.values()})},
    }
    brand, final = rules_brand or lead.form, rules_score
    decided_by = "rules" if rules_brand else "form it came in on"
    if use_llm and model and llm.available(model):
        r = llm.brief(lead, facts, rules_score, rules_brand, model)
        b = r["brief"]
        out["llm"] = {"model": model, "usage": r["usage"], "error": r["error"],
                      "brief": b.model_dump() if b else None,
                      "unsupported_numbers": check_claims(b.reason, facts, lead.message) if b else []}
        if b:
            if not rules_brand:
                brand, decided_by = b.brand, "model (rules were ambiguous)"
            elif b.brand != rules_brand:
                out["llm"]["brand_disagreement"] = {"rules": rules_brand, "model": b.brand}
            final = max(0, min(100, rules_score + b.score_adjustment))
    elif use_llm and model:
        out["notes"].append(f"No API key in .env for {model}: showing the rules-only result.")
    if brand != "longfellow":
        final = None  # the design-build score only means something for Longfellow leads
    out["final"] = {"brand": brand, "brand_decided_by": decided_by, "score": final,
                    "tier": tier(final) if final is not None else None}
    out["ads"] = ads_payload(lead, brand, tier(final)) if final is not None else None
    out["elapsed_ms"] = int((time.perf_counter() - t0) * 1000)
    return out
