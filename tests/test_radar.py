"""Offline tests for the radar, the permit eval and the source registry: no network, no model calls."""
import pytest

from wlq.agent import run_tool
from wlq.config import require_licensed
from wlq.falmouth import clean_description
from wlq.permit_eval import arm_keyword, arm_sql, metrics
from wlq.triage import code_bucket


def test_clean_description_drops_the_next_item_and_names():
    raw = ("For permission to construct a single family dwelling with attached garage. Jane Q. Example and John Doe, Trustees, "
           "Example 2012 Irrevocable Trust, 12 Fake Road, Falmouth, MA – For permission to build a dock.")
    out = clean_description(raw)
    assert out == "For permission to construct a single family dwelling with attached garage."
    assert "Trust" not in out and "Doe" not in out
    assert clean_description("For permission to construct a dock. By Order of: Someone, Chairman") == "For permission to construct a dock."


def test_code_bucket_never_drops_house_work():
    assert code_bucket("For permission to raze and rebuild a single-family dwelling.") == "big"
    assert code_bucket("For permission to construct an addition and relocate a septic tank.") == "big"
    assert code_bucket("For permission to reconstruct a dock.") == "noise"
    assert code_bucket("For permission to upgrade the existing sewage disposal system.") == "noise"
    # mentions the house, so code must not throw it away even though it also mentions septic
    assert code_bucket("For permission to renovate the existing house and install a new septic system.") == "unclear"


def test_registry_gate():
    for k in ("massgis_parcels", "fema_nfhl", "census_geocoder", "falmouth_concom", "boston_permits", "longfellow_site", "census_zcta"):
        assert require_licensed(k)["license"]
    with pytest.raises(PermissionError):
        require_licensed("zillow")


def test_permit_rule_arms_and_metrics():
    big = {"permittypedescr": "Erect/New Construction", "worktype": "ERECT", "comments": "Erect new single family dwelling", "truth": True, "slice": "big"}
    small = {"permittypedescr": "Short Form Bldg Permit", "worktype": "ROOF", "comments": "Strip and reroof, replace gutters", "truth": False, "slice": "easy_negative"}
    assert arm_sql(big) and not arm_sql(small)
    assert arm_keyword(big) and not arm_keyword(small)
    m = metrics([True, False], [big, small])
    assert m["precision"] == 1.0 and m["recall"] == 1.0 and m["f1"] == 1.0


def test_comparables_tool_reads_longfellows_own_projects():
    out = run_tool("longfellow_comparables", {"kind": "teardown"}, {})
    assert out["projects"] and all("longfellowdb.com" in p["url"] for p in out["projects"])
