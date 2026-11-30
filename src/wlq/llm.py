"""The one model call: read the free text, return a structured brief. Cost and latency logged per call."""
from __future__ import annotations

import copy
import json
import os
import time

import anthropic
import openai

from .db import connect
from .models import Brief, Lead

# $ per million tokens (Anthropic first-party list prices, checked 2026-11-28 via the claude-api reference).
PRICES = {
    "claude-haiku-5-5": {"in": 0.10, "out": 0.50, "cache_read": 0.01, "cache_write": 0.125},
    "claude-sonnet-5-5": {"in": 2.00, "out": 10.00, "cache_read": 0.10, "cache_write": 2.50},
    "claude-opus-5-5": {"in": 4.00, "out": 20.00, "cache_read": 0.20, "cache_write": 5.00},
    # OpenAI Standard tier, short context (developers.openai.com/api/docs/pricing, checked 2026-11-28).
    "gpt-6-luna": {"in": 0.10, "out": 0.50, "cache_read": 0.01, "cache_write": 0.0},
    "gpt-6.1-terra": {"in": 1.00, "out": 5.00, "cache_read": 0.05, "cache_write": 0.0},
    "gpt-6.2-sol": {"in": 2.00, "out": 10.00, "cache_read": 0.10, "cache_write": 0.0},
}

SYSTEM = """You qualify inbound sales inquiries for Waterside Group, a Boston company that owns several businesses:
- longfellow: Longfellow Design Build. Architect + builder: custom homes, teardown/rebuilds, additions, whole-house renovations. Greater Boston, North and South Shore, Cape Cod, Lincoln NH, SW Florida.
- south_peak: South Peak Resort at Loon Mountain, Lincoln NH. Homesites (Alpine Drive is the final lot release), townhomes, condos.
- flying_bridge: Flying Bridge Marina. Boat sales (Invincible catamarans, Yellowfin), slips, boat club, rentals. Falmouth MA, Warwick RI, Sanibel FL.
- harbor_lights: Harbor Lights, Warwick RI. Wedding and event venue up to 275 guests, marina, golf.
- falmouth_tides: Falmouth Tides hotel, Falmouth MA. Room bookings, small groups.
- spam_or_unclear: solicitations, nonsense, or nothing to act on.

You get the inquiry (what the person typed) and FACTS: public records already looked up by code (assessor parcel data, FEMA flood zone, Conservation Commission filings). Code has already computed a rules score from those facts.

Your job is only what code cannot do: read the free text.
- Pick the brand the inquiry belongs to, even if it came in on another brand's form.
- Classify project type, timeline and budget signal from the person's own words. Use "unknown"/"none" when they don't say.
- score_adjustment (integer, -40 to +25): move the rules score only for what the text reveals (clear intent, timeline, budget, or signs it is a tiny repair, a tire-kicker, or the wrong business). Stay at 0 when the text adds nothing.
- reason: 2-3 plain sentences a sales rep can read in ten seconds. Use only numbers and facts that appear in FACTS or the message. Never invent a fact. Never mention or guess who owns the property.
- cited_fact_keys: the FACTS keys your reason relies on.
- next_step: one concrete action. open_questions: what the rep should ask that the data can't answer.
Write like a colleague, not a brochure."""


def _strict_schema(model, keep_bounds: bool = True) -> dict:
    """Pydantic schema -> structured-outputs schema (closed objects, all fields required, no numeric bounds)."""
    s = copy.deepcopy(model.model_json_schema())

    def walk(node):
        if isinstance(node, dict):
            for k in ("title", "default", "exclusiveMinimum", "exclusiveMaximum"):
                node.pop(k, None)
            if not keep_bounds:
                node.pop("minimum", None)
                node.pop("maximum", None)
            if node.get("type") == "object" and "properties" in node:
                node["additionalProperties"] = False
                node["required"] = list(node["properties"].keys())
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    walk(s)
    return s


BRIEF_SCHEMA = _strict_schema(Brief)  # OpenAI structured outputs accept minimum/maximum
BRIEF_SCHEMA_NO_BOUNDS = _strict_schema(Brief, keep_bounds=False)  # Claude path: bounds stated in the prompt, clamped in code


def provider(model: str) -> str:
    return "openai" if model.startswith("gpt-") else "anthropic"


def available(model: str | None = None) -> bool:
    if model:
        return bool(os.getenv("OPENAI_API_KEY" if provider(model) == "openai" else "ANTHROPIC_API_KEY"))
    return bool(os.getenv("ANTHROPIC_API_KEY") or os.getenv("OPENAI_API_KEY"))


def available_models() -> list[str]:
    out = []
    if os.getenv("ANTHROPIC_API_KEY"):
        out += ["claude-haiku-5-5", "claude-sonnet-5-5"]
    if os.getenv("OPENAI_API_KEY"):
        out += ["gpt-6-luna", "gpt-6.2-sol"]
    return out


def _client() -> anthropic.Anthropic:
    # Pin the public endpoint so a shell-level ANTHROPIC_BASE_URL (e.g. a personal gateway) is never used by accident.
    return anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"], base_url=os.getenv("WLQ_ANTHROPIC_BASE_URL", "https://api.anthropic.com"),
                               timeout=60, max_retries=3)


def cost_usd(model: str, uncached_in: int, out: int, cache_read: int, cache_write: int) -> float:
    p = PRICES[model]
    return round((uncached_in * p["in"] + out * p["out"] + cache_read * p["cache_read"] + cache_write * p["cache_write"]) / 1e6, 6)


def _call_anthropic(model: str, user: str, system: str = SYSTEM, schema: dict | None = None):
    params = dict(
        model=model,
        max_tokens=2000,
        system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
        messages=[{"role": "user", "content": user}],
        output_config={"format": {"type": "json_schema", "schema": schema or BRIEF_SCHEMA_NO_BOUNDS}, "effort": "low"},
    )
    c = _client()
    if model == "claude-sonnet-5-5":
        resp = c.beta.messages.create(betas=["server-side-fallback-2026-07-01"], fallbacks="default", **params)
    else:
        resp = c.messages.create(**params)
    u = resp.usage
    tok = (u.input_tokens, u.output_tokens, getattr(u, "cache_read_input_tokens", 0) or 0, getattr(u, "cache_creation_input_tokens", 0) or 0)
    if resp.stop_reason == "refusal":
        return None, tok, "model declined this request"
    text = next((b.text for b in resp.content if getattr(b, "type", "") == "text"), "")
    return text, tok, None


def _call_openai(model: str, user: str, system: str = SYSTEM, schema: dict | None = None, name: str = "lead_brief"):
    c = openai.OpenAI(api_key=os.environ["OPENAI_API_KEY"], timeout=60, max_retries=3)
    resp = c.responses.create(
        model=model,
        instructions=system,
        input=user,
        store=False,
        reasoning={"effort": "low"},
        text={"format": {"type": "json_schema", "name": name, "strict": True, "schema": schema or BRIEF_SCHEMA}},
    )
    u = resp.usage
    cached = getattr(getattr(u, "input_tokens_details", None), "cached_tokens", 0) or 0
    tok = (u.input_tokens - cached, u.output_tokens, cached, 0)  # OpenAI input_tokens includes the cached part
    if getattr(resp, "status", "completed") != "completed":
        return None, tok, f"response status {resp.status}"
    return resp.output_text, tok, None


def brief(lead: Lead, facts: dict, rules_score: int, rules_brand: str | None, model: str) -> dict:
    """Returns {"brief": Brief | None, "error": str | None, "usage": {...}}."""
    slim_facts = {k: v["value"] for k, v in facts.items()}
    user = (
        "INQUIRY\n" + json.dumps(
            {"came_in_on_form": lead.form, "project_types_checked": lead.project_types, "address_typed": lead.address,
             "message": lead.message}, indent=1)
        + "\n\nFACTS (public records)\n" + json.dumps(slim_facts, indent=1, default=str)
        + f"\n\nRULES: score={rules_score}/100, keyword router says brand={rules_brand or 'ambiguous'}"
    )
    t0 = time.perf_counter()
    try:
        text, tok, err = (_call_openai if provider(model) == "openai" else _call_anthropic)(model, user)
    except (anthropic.RateLimitError, openai.RateLimitError) as e:
        return {"brief": None, "error": f"rate limited: {e}", "usage": None}
    except (anthropic.APIStatusError, openai.APIStatusError) as e:
        return {"brief": None, "error": f"API {e.status_code}: {getattr(e, 'message', e)}", "usage": None}
    except (anthropic.APIConnectionError, openai.APIConnectionError) as e:
        return {"brief": None, "error": f"connection: {e}", "usage": None}
    ms = int((time.perf_counter() - t0) * 1000)
    cost = cost_usd(model, *tok)
    usage = {"model": model, "input_tokens": tok[0], "output_tokens": tok[1], "cache_read_tokens": tok[2],
             "cache_write_tokens": tok[3], "cost_usd": cost, "latency_ms": ms}
    conn = connect()
    conn.execute(
        "INSERT INTO llm_calls(purpose, model, input_tokens, output_tokens, cache_read_tokens, cache_write_tokens, cost_usd, latency_ms)"
        " VALUES('brief',?,?,?,?,?,?,?)",
        (model, tok[0], tok[1], tok[2], tok[3], cost, ms),
    )
    conn.commit()
    if err:
        return {"brief": None, "error": err, "usage": usage}
    try:
        raw = json.loads(text)
        if isinstance(raw.get("score_adjustment"), int):  # clamp rather than throw away an otherwise valid brief
            raw["score_adjustment"] = max(-40, min(25, raw["score_adjustment"]))
        return {"brief": Brief.model_validate(raw), "error": None, "usage": usage}
    except Exception as e:  # schema-constrained, so this should be rare; surface it rather than guess
        return {"brief": None, "error": f"bad JSON from model: {e}", "usage": usage}


def log_call(purpose: str, model: str, tok: tuple, cost: float, ms: int) -> None:
    conn = connect()
    try:
        with conn:
            conn.execute(
                "INSERT INTO llm_calls(purpose, model, input_tokens, output_tokens, cache_read_tokens, cache_write_tokens, cost_usd, latency_ms)"
                " VALUES(?,?,?,?,?,?,?,?)", (purpose, model, tok[0], tok[1], tok[2], tok[3], cost, ms))
    finally:
        conn.close()


def call_json(model: str, system: str, user: str, schema_model, purpose: str) -> dict:
    """One structured-output call for any pydantic schema. Returns {"data", "error", "usage"}; never raises on API errors."""
    t0 = time.perf_counter()
    try:
        if provider(model) == "openai":
            text, tok, err = _call_openai(model, user, system, _strict_schema(schema_model), purpose.replace(" ", "_"))
        else:
            text, tok, err = _call_anthropic(model, user, system, _strict_schema(schema_model, keep_bounds=False))
    except (anthropic.APIError, openai.APIError) as e:
        return {"data": None, "error": f"{type(e).__name__}: {getattr(e, 'message', e)}", "usage": None}
    ms = int((time.perf_counter() - t0) * 1000)
    cost = cost_usd(model, *tok)
    log_call(purpose, model, tok, cost, ms)
    usage = {"model": model, "input_tokens": tok[0], "output_tokens": tok[1], "cache_read_tokens": tok[2],
             "cache_write_tokens": tok[3], "cost_usd": cost, "latency_ms": ms}
    if err:
        return {"data": None, "error": err, "usage": usage}
    try:
        return {"data": schema_model.model_validate(json.loads(text)), "error": None, "usage": usage}
    except Exception as e:  # schema-constrained, so rare; surface it rather than guess
        return {"data": None, "error": f"bad JSON from model: {e}", "usage": usage}
