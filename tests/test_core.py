"""Offline tests: no network, no model calls."""
from wlq.falmouth import parse_items
from wlq.geo import _norm_street, _site_matches, split_typed
from wlq.models import Lead
from wlq.pipeline import check_claims
from wlq.score import route_rules, score_longfellow, tier

AGENDA = """CONTINUED NOTICES OF INTENT
 Jane Doe, 252 Menauhant Road, Falmouth, MA – For permission to raze and rebuild an existing single-family dwelling; reconfigure a driveway. CONTINUED REQUESTS FOR DETERMINATION OF APPLICABILITY
 ACME LLC, 52 Oyster Shell Lane, East Falmouth, MA – For permission to enlarge the existing deck. Page 2 of 3
"""


def test_parse_strips_names_and_headers():
    items = parse_items(AGENDA)
    assert [i["address"] for i in items] == ["252 Menauhant Road", "52 Oyster Shell Lane"]
    assert items[0]["description"].endswith("reconfigure a driveway.")
    assert items[1]["village"] == "East Falmouth"
    assert all("Doe" not in i["description"] and "ACME" not in i["description"] for i in items)


def test_street_normalization():
    assert _norm_street("Edgewater Drive East") == _norm_street("EDGEWATER DR E") == "EDGEWATER DR E"
    assert _site_matches("22 MANOR WAY, OSTERVILLE", "22", "MANOR WAY")
    assert not _site_matches("28 GROVE ST", "28", "OAK GROVE ST")
    assert split_typed("28 Oak Grove Street, Falmouth, MA") == ("28", "OAK GROVE ST", "FALMOUTH")


def test_router():
    assert route_rules(Lead(message="We want an outdoor wedding for 180 guests"))[0] == "harbor_lights"
    assert route_rules(Lead(message="Is the Invincible 38 catamaran still available?"))[0] == "flying_bridge"
    assert route_rules(Lead(message="We offer SEO services to rank your website"))[0] == "spam_or_unclear"
    assert route_rules(Lead(message="hello"))[0] is None


def test_score_explains_every_point():
    facts = {
        "in_service_area": {"value": True}, "use": {"value": "Single Family Residential"}, "land_share": {"value": 0.66},
        "year_built": {"value": 1972}, "years_since_sale": {"value": 2.6}, "total_value": {"value": 1_305_100},
        "in_sfha": {"value": True}, "flood_zone": {"value": "AE"},
    }
    s, pts = score_longfellow(Lead(project_types=["Custom Home"]), facts)
    assert s == sum(p["points"] for p in pts) and tier(s) == "hot"
    s2, _ = score_longfellow(Lead(), {"in_service_area": {"value": False}})
    assert s2 == 0


def test_claim_check_flags_invented_numbers():
    facts = {"year_built": {"value": 1972}, "last_sale_price": {"value": 1595000}, "land_share": {"value": 0.66}}
    assert check_claims("Built in 1972, sold for about $1.6M; land is 66% of value.", facts, "") == []
    assert check_claims("Built in 1972 with a $250K budget.", facts, "") == ["$250K"]
    assert check_claims("They said $400k.", facts, "budget around $400k") == []
