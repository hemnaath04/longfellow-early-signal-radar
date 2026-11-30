from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Brand = Literal["longfellow", "south_peak", "flying_bridge", "harbor_lights", "falmouth_tides", "spam_or_unclear"]


class Lead(BaseModel):
    """What one of the brand inquiry forms collects (Longfellow's HubSpot form shape, plus UTM/gclid)."""

    id: str = ""
    form: Brand | Literal["unknown"] = "longfellow"  # which site's form it came in on
    name: str = ""
    email: str = ""
    phone: str = ""
    project_types: list[str] = Field(default_factory=list)  # Longfellow checkboxes, e.g. "Custom Home", "Addition"
    address: str = ""  # project address the person typed
    message: str = ""
    utm_source: str = ""
    utm_campaign: str = ""
    gclid: str = ""
    submitted_at: str = ""


class Brief(BaseModel):
    """Structured output Claude must return. Everything here is checked against the facts afterwards."""

    brand: Brand = Field(description="Which Waterside business should handle this inquiry.")
    project_type: Literal[
        "new_custom_home", "teardown_rebuild", "addition", "major_renovation", "minor_repair", "event_or_wedding",
        "boat_or_marina", "real_estate_purchase", "hotel_stay", "other",
    ]
    fit: Literal["strong", "possible", "weak", "not_a_fit"]
    timeline: Literal["under_6_months", "6_to_12_months", "over_12_months", "unknown"]
    budget_signal: Literal["stated_high", "stated_modest", "implied_high", "none"]
    score_adjustment: int = Field(ge=-40, le=25, description="Integer from -40 to 25. Adjust the rules score only for what the free text reveals.")
    reason: str = Field(description="2-3 plain sentences for a sales rep. Cite only facts given in FACTS or the message.")
    cited_fact_keys: list[str] = Field(description="Keys from FACTS that the reason relies on.")
    next_step: str = Field(description="One concrete next action for the rep.")
    open_questions: list[str] = Field(description="Up to 3 questions the rep should ask that the data could not answer.")
