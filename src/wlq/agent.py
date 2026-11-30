"""Deep-dive agent for one radar candidate: the model decides which public records to pull, then writes a brief.

Only used on the short list (triage already did the cheap pass), because a tool loop costs several model turns.
Every tool is plain code over public data; the model never sees an owner name. Numbers in the brief are
checked against what the tools returned.
"""
from __future__ import annotations

import json
import os
import time
from typing import Literal

import anthropic
import openai
from pydantic import BaseModel, Field

from . import geo, llm
from .config import DATA, SOURCES
from .enrich import enrich, filings_at
from .models import Lead
from .pipeline import check_claims

MAX_TURNS = 6

SYSTEM = """You research one property for Longfellow Design Build, a high-end architect + builder. A public
Conservation Commission filing at this address suggests a building project. Use the tools to check the property
record, flood zone, filing history and Longfellow's own comparable projects, then write a short brief for a sales
rep. Call only the tools you need. Use only numbers the tools returned. Never guess who owns the property, and
never suggest contacting anyone directly: the next step is research for the rep (e.g. watch for the building permit)."""

TOOLS = [
    {"name": "property_record", "description": "Assessor record for an address (MassGIS parcels): use, year built, land/building/total value, living area, lot size, last sale, assessment year.",
     "parameters": {"type": "object", "properties": {"address": {"type": "string"}}, "required": ["address"], "additionalProperties": False}},
    {"name": "flood_zone", "description": "FEMA flood zone at the address, and whether it is in a Special Flood Hazard Area.",
     "parameters": {"type": "object", "properties": {"address": {"type": "string"}}, "required": ["address"], "additionalProperties": False}},
    {"name": "filing_history", "description": "Every Falmouth Conservation Commission filing at the address, with dates and project text.",
     "parameters": {"type": "object", "properties": {"address": {"type": "string"}}, "required": ["address"], "additionalProperties": False}},
    {"name": "longfellow_comparables", "description": "Longfellow's own published projects of a given kind (from longfellowdb.com).",
     "parameters": {"type": "object", "properties": {"kind": {"type": "string", "enum": ["new home", "teardown", "addition", "renovation", "any"]}},
                    "required": ["kind"], "additionalProperties": False}},
]


class Brief(BaseModel):
    project_read: str = Field(description="What the filing says they are building, in one sentence.")
    why_it_fits: str = Field(description="2 sentences on why this is or is not a Longfellow-sized job, citing tool facts.")
    risks: list[str] = Field(description="Up to 3 reasons it may not be a lead (e.g. builder likely chosen, small scope, stale data).")
    rep_next_step: str = Field(description="One research step for the rep. No direct outreach.")
    fit: Literal["strong", "possible", "weak"]
    comparable_project: str = Field(description="Name of the closest Longfellow project, or 'none'.")


def _facts(address: str) -> dict:
    return enrich(Lead(address=address))


def run_tool(name: str, args: dict, cache: dict) -> dict:
    a = args.get("address", "")
    if name in ("property_record", "flood_zone"):
        if a not in cache:
            cache[a] = _facts(a)
        f = cache[a]["facts"]
        keys = (["use", "year_built", "building_value", "land_value", "total_value", "land_share", "living_area_sqft", "lot_acres",
                 "last_sale_date", "last_sale_price", "assessment_fy", "town"] if name == "property_record"
                else ["flood_zone", "in_sfha", "base_flood_elevation_ft"])
        out = {k: f[k]["value"] for k in keys if k in f}
        out["source"] = SOURCES["massgis_parcels" if name == "property_record" else "fema_nfhl"]["name"]
        return out or {"result": "no record found", "notes": cache[a]["notes"]}
    if name == "filing_history":
        num, street, _ = geo.split_typed(a)
        return {"filings": [{"date": f["meeting_date"], "text": f["description"]} for f in filings_at(num, street)],
                "source": SOURCES["falmouth_concom"]["name"]}
    if name == "longfellow_comparables":
        projects = json.loads((DATA / "longfellow_projects.json").read_text())["projects"]
        k = args.get("kind", "any")
        match = {"new home": "new", "teardown": "teardown", "addition": "addition", "renovation": "renovation"}.get(k)
        sel = [p for p in projects if match is None or match in p["kind"]]
        return {"projects": [{"name": p["name"], "town": p["town"], "kind": p["kind"], "sqft": p["sqft"], "url": p["url"]} for p in sel]}
    return {"error": f"unknown tool {name}"}


def _schema() -> dict:
    return llm._strict_schema(Brief, keep_bounds=False)


def deep_dive(address: str, filing_text: str, model: str) -> dict:
    """Returns {brief, trace, usage, unsupported_numbers, error}."""
    if not llm.available(model):
        return {"error": f"no API key for {model}"}
    t0 = time.perf_counter()
    cache: dict = {}
    trace: list[dict] = []
    tok_total = [0, 0, 0, 0]
    user = json.dumps({"address": address, "filing": filing_text})
    try:
        text = (_loop_openai if llm.provider(model) == "openai" else _loop_anthropic)(model, user, cache, trace, tok_total)
    except (anthropic.APIError, openai.APIError) as e:
        return {"error": f"{type(e).__name__}: {getattr(e, 'message', e)}", "trace": trace}
    ms = int((time.perf_counter() - t0) * 1000)
    cost = llm.cost_usd(model, *tok_total)
    llm.log_call("agent deep-dive", model, tuple(tok_total), cost, ms)
    usage = {"model": model, "turns": sum(1 for t in trace if t["type"] == "model_turn"), "tool_calls": sum(1 for t in trace if t["type"] == "tool"),
             "input_tokens": tok_total[0], "output_tokens": tok_total[1], "cache_read_tokens": tok_total[2], "cost_usd": cost, "latency_ms": ms}
    try:
        brief = Brief.model_validate(json.loads(text))
    except Exception as e:
        return {"error": f"bad final JSON: {e}", "trace": trace, "usage": usage}
    facts = {f"t{i}": {"value": json.dumps(t.get("result"), default=str)} for i, t in enumerate(trace) if t["type"] == "tool"}
    prose = " ".join([brief.project_read, brief.why_it_fits, *brief.risks, brief.rep_next_step])
    return {"brief": brief.model_dump(), "trace": trace, "usage": usage, "error": None,
            "unsupported_numbers": check_claims(prose, facts, filing_text + " " + address)}


def _loop_openai(model, user, cache, trace, tok):
    c = openai.OpenAI(api_key=os.environ["OPENAI_API_KEY"], timeout=60, max_retries=3)
    tools = [{"type": "function", "strict": True, **t} for t in TOOLS]
    items: list = [{"role": "user", "content": user}]
    for _ in range(MAX_TURNS):
        t = time.perf_counter()
        resp = c.responses.create(model=model, instructions=SYSTEM, input=items, tools=tools, store=False,
                                  include=["reasoning.encrypted_content"], reasoning={"effort": "low"},
                                  text={"format": {"type": "json_schema", "name": "brief", "strict": True, "schema": _schema()}})
        u = resp.usage
        cached = getattr(getattr(u, "input_tokens_details", None), "cached_tokens", 0) or 0
        tok[0] += u.input_tokens - cached; tok[1] += u.output_tokens; tok[2] += cached
        calls = [o for o in resp.output if o.type == "function_call"]
        trace.append({"type": "model_turn", "ms": int((time.perf_counter() - t) * 1000), "tool_requests": [o.name for o in calls]})
        if not calls:
            return resp.output_text
        items += resp.output
        for call in calls:
            t = time.perf_counter()
            args = json.loads(call.arguments)
            result = run_tool(call.name, args, cache)
            trace.append({"type": "tool", "name": call.name, "args": args, "result": result, "ms": int((time.perf_counter() - t) * 1000)})
            items.append({"type": "function_call_output", "call_id": call.call_id, "output": json.dumps(result, default=str)})
    raise RuntimeError("agent did not finish within the turn limit")


def _loop_anthropic(model, user, cache, trace, tok):
    """Same loop for Claude (tool_use / tool_result blocks). Written to the same contract; run it once a key is set."""
    c = llm._client()
    tools = [{"name": t["name"], "description": t["description"], "input_schema": t["parameters"]} for t in TOOLS]
    messages: list = [{"role": "user", "content": user}]
    for _ in range(MAX_TURNS):
        t = time.perf_counter()
        resp = c.messages.create(model=model, max_tokens=2000, tools=tools, messages=messages,
                                 system=[{"type": "text", "text": SYSTEM, "cache_control": {"type": "ephemeral"}}],
                                 output_config={"format": {"type": "json_schema", "schema": _schema()}})
        u = resp.usage
        tok[0] += u.input_tokens; tok[1] += u.output_tokens
        tok[2] += getattr(u, "cache_read_input_tokens", 0) or 0; tok[3] += getattr(u, "cache_creation_input_tokens", 0) or 0
        calls = [b for b in resp.content if b.type == "tool_use"]
        trace.append({"type": "model_turn", "ms": int((time.perf_counter() - t) * 1000), "tool_requests": [b.name for b in calls]})
        if resp.stop_reason != "tool_use":
            return next((b.text for b in resp.content if b.type == "text"), "")
        messages.append({"role": "assistant", "content": resp.content})
        results = []
        for b in calls:
            t = time.perf_counter()
            result = run_tool(b.name, b.input, cache)
            trace.append({"type": "tool", "name": b.name, "args": b.input, "result": result, "ms": int((time.perf_counter() - t) * 1000)})
            results.append({"type": "tool_result", "tool_use_id": b.id, "content": json.dumps(result, default=str)})
        messages.append({"role": "user", "content": results})
    raise RuntimeError("agent did not finish within the turn limit")
