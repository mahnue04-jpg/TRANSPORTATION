import pytest
from app.core.nova.v3.autopilot_cycle import _mandatory_screen


def candidate():
    return {"title": "Contract database analysis", "relevance_score": 100,
            "live_qualification": {"qualification_status": "QUALIFIED",
            "capability_classification": "CAN_PERFORM", "required_physical_presence": "NO",
            "required_license_or_credential": "", "fee_required": "no",
            "eligibility_decision": "clear", "auto_prepare_allowed": True,
            "revenue_ready": True, "blockers": [], "real_opportunity": True, "active_opportunity": True,
            "buyer_verified": True, "source_actionable": True}}


def test_clear_contract_passes():
    assert _mandatory_screen(candidate())


def test_veterinarian_title_overrides_score():
    row = candidate()
    row["title"] = "Assistant Chief Commission Veterinarian and Assistant Commission Veterinarian"
    assert not _mandatory_screen(row)


@pytest.mark.parametrize("key,value", [
    ("qualification_status", "NOT_QUALIFIED"),
    ("real_opportunity", False),
    ("real_opportunity", None),
    ("buyer_verified", None),
    ("active_opportunity", False),
    ("buyer_verified", False),
    ("source_actionable", False),
    ("work_type", "employee"),
    ("capability_classification", "HUMAN_REQUIRED"),
    ("capability_classification", "CANNOT_PERFORM"),
    ("capability_classification", None),
    ("required_physical_presence", "YES"),
    ("required_physical_presence", None),
    ("required_license_or_credential", "professional license"),
    ("fee_required", "yes"),
    ("fee_required", "unclear"),
    ("eligibility_decision", "blocked"),
    ("blockers", ["unmet_requirement"]),
    ("discovery_band", "REJECT"),
    ("auto_prepare_allowed", False),
    ("revenue_ready", False),
])
def test_hard_blockers_override_relevance(key, value):
    row = candidate()
    row["live_qualification"][key] = value
    assert not _mandatory_screen(row)



def test_canonical_urls_dedupe_across_providers():
    from app.core.nova.v3.autopilot_cycle import _dedupe_key
    first = {"provider_id":"remotive", "source_url":"https://example.com/job/1?utm_source=a"}
    second = {"provider_id":"remoteok", "source_url":"https://example.com/job/1?utm_source=b"}
    assert _dedupe_key(first) == _dedupe_key(second)
