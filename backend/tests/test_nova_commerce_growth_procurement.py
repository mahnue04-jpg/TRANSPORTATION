from dataclasses import replace
from datetime import datetime, timezone, timedelta
import pytest
from app.core.nova.commerce_growth_procurement import ProcurementRecord, screen_procurement

NOW = datetime(2026,12,4,6,tzinfo=timezone.utc)
BASE = ProcurementRecord("Fixture issuer","RFP-1","Database analysis","https://example.com/rfp",NOW+timedelta(days=5),"verified","verified","verified",9.0,"verified",None)

def test_supplied_verified_claims_still_require_independent_verification():
    result = screen_procurement(BASE,now=NOW)
    assert result["status"]=="VERIFY_BEFORE_PURSUING"
    assert result["reasons"]==["INDEPENDENT_SOURCE_VERIFICATION_REQUIRED"]
    assert result["compensation_text"] is None
    assert not result["source_authentication_performed"]
    assert not result["submission_authorized"]
    assert not result["spending_authorized"]

@pytest.mark.parametrize("field,reason",[
    ("fee_status","FEE_FREE_UNRESOLVED"),
    ("eligibility_status","ELIGIBILITY_UNRESOLVED"),
    ("availability_status","AVAILABILITY_UNRESOLVED"),
    ("route_status","PERMITTED_ROUTE_UNRESOLVED"),
])
def test_unknown_gate(field,reason):
    result=screen_procurement(replace(BASE,**{field:"unknown"}),now=NOW)
    assert result["status"]=="VERIFY_BEFORE_PURSUING"
    assert reason in result["reasons"]

@pytest.mark.parametrize("field",["fee_status","eligibility_status","availability_status","route_status"])
def test_disqualified_gate(field):
    result=screen_procurement(replace(BASE,**{field:"disqualified"}),now=NOW)
    assert result["status"]=="SKIP"
    assert "MANDATORY_GATE_FAILED" in result["reasons"]

def test_deadline():
    assert screen_procurement(replace(BASE,deadline=NOW),now=NOW)["status"]=="SKIP"
    assert "DEADLINE_UNRESOLVED" in screen_procurement(replace(BASE,deadline=None),now=NOW)["reasons"]

def test_threshold():
    assert screen_procurement(replace(BASE,capability_score=8.49),now=NOW)["status"]=="SKIP"
    assert screen_procurement(replace(BASE,capability_score=8.5),now=NOW)["status"]=="VERIFY_BEFORE_PURSUING"

@pytest.mark.parametrize("changes",[
    {"source_url":"http://example.com"},{"source_url":"https://user:pass@example.com"},
    {"capability_score":True},{"capability_score":float("nan")},{"capability_score":11},
    {"fee_status":"assumed_free"},{"deadline":NOW.replace(tzinfo=None)},{"issuer":""},
])
def test_invalid_records(changes):
    with pytest.raises(ValueError):
        screen_procurement(replace(BASE,**changes),now=NOW)
