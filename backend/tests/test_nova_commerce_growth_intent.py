from datetime import datetime, timezone, timedelta
from dataclasses import replace
import pytest
from app.core.nova.commerce_growth_foundation import Prospect
from app.core.nova.commerce_growth_intent import BuyerSignal, prioritize

NOW = datetime(2026, 12, 3, tzinfo=timezone.utc)

def signal(**changes):
    p = Prospect("Example buyer", "https://example.com/rfp", NOW, "Published request", 9, 9, 9)
    return replace(BuyerSignal(p, "RFP-1", "published_rfp", NOW + timedelta(days=1), True), **changes)

def test_high_intent():
    result = prioritize([signal()], now=NOW)
    assert len(result) == 1
    assert result[0]["score"] == 9
    assert not result[0]["external_action"]
    assert not result[0]["source_authentication_performed"]

@pytest.mark.parametrize("changes", [
    {"signal_kind":"random_contact"},
    {"mandatory_requirements_met":False},
    {"application_fee_minor":100},
    {"deadline":NOW},
    {"deadline":NOW.replace(tzinfo=None)},
])
def test_excluded(changes):
    assert prioritize([signal(**changes)], now=NOW) == []

@pytest.mark.parametrize("changes", [
    {"observed_at":NOW-timedelta(days=31)},
    {"observed_at":NOW+timedelta(seconds=1)},
    {"opted_out":True},
    {"buyer_intent":5},
    {"demand_evidence":""},
])
def test_prospect_excluded(changes):
    s = signal()
    assert prioritize([replace(s, prospect=replace(s.prospect, **changes))], now=NOW) == []

def test_duplicates():
    s = signal()
    assert len(prioritize([s,s], now=NOW)) == 1

def test_conflicting_records():
    s = signal()
    assert prioritize([s,replace(s, mandatory_requirements_met=False)], now=NOW) == []

def test_optout_conflict():
    s = signal()
    assert prioritize([s,replace(s, prospect=replace(s.prospect,opted_out=True))], now=NOW) == []

def test_limit_and_order():
    s = signal()
    assert prioritize([replace(s,opportunity_id="B"),replace(s,opportunity_id="A")],now=NOW,limit=1)[0]["opportunity_id"] == "a"

def test_invalid_limit():
    with pytest.raises(ValueError):
        prioritize([],now=NOW,limit=0)
