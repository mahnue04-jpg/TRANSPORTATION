"""Work & Revenue professional scoring and profit-protection estimates."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.core.nova.work_revenue.fixtures import simulated_opportunities
from app.core.nova.work_revenue.profit_protection import estimate_profit_protection
from app.core.nova.work_revenue.qualifier import QUALIFICATION_CLASSIFICATIONS, qualify_opportunity
from app.core.nova.work_revenue.scoring import PRIORITY_THRESHOLD, score_opportunity


def _digital(**extra):
    payload = {
        "opportunity_title": "Remote administrative support contractor",
        "company_name": "Score Co",
        "description": (
            "Prepare email drafts, organize CRM notes, summarize reports, and draft follow-up "
            "messages. Fully remote. No license required. No upfront fee."
        ),
        "requirements": "Email writing, CRM organization, reporting summaries.",
        "skills_required": ["email", "crm", "reporting", "administrative"],
        "credentials_required": [],
        "physical_presence_required": "false",
        "compensation_type": "hourly",
        "compensation_amount": 40.0,
        "compensation_period": "hour",
        "source_url": "https://example.invalid/jobs/admin-support",
        "remote_status": "remote",
        "engagement_type": "contract",
    }
    payload.update(extra)
    return payload


def test_qualification_classifications_are_exact_and_explained() -> None:
    assert QUALIFICATION_CLASSIFICATIONS == (
        "Qualified",
        "Conditionally qualified",
        "Subcontract opportunity",
        "Owner action required",
        "Insufficient evidence",
        "Disqualified",
        "Expired",
        "Duplicate",
        "Suspicious or unverifiable",
    )
    result = qualify_opportunity(_digital())
    assert result["qualification_classification"] in QUALIFICATION_CLASSIFICATIONS
    assert result["qualification_explanation"]
    assert result["qualification_explanation"] in result["reasons"]
    assert result["outcome"] == "NOVA_CAN_PERFORM"
    assert result["qualification_classification"] == "Qualified"


def test_scoring_is_zero_to_ten_and_caps_priority_without_mandatory_pass() -> None:
    qualified = qualify_opportunity(_digital())
    scoring = qualified["scoring"]
    assert scoring["score_scale"] == "0-10"
    assert 0.0 <= scoring["score"] <= 10.0
    assert scoring["fabricated_budget"] is False
    assert scoring["fabricated_probability"] is False
    assert scoring["deceptive_score_used"] is False
    assert scoring["compensation_basis"] == "official"
    assert set(scoring["components"]) >= {
        "verified_demand",
        "capability_fit",
        "mandatory_eligibility",
        "compensation",
        "profit_potential",
        "competition",
        "delivery_complexity",
        "time_requirements",
        "execution_probability",
        "evidence_quality",
    }
    if scoring["score"] >= PRIORITY_THRESHOLD:
        assert scoring["mandatory_qualifications_passed"] is True

    blocked = qualify_opportunity(
        _digital(
            description="Remote CRM support. Application fee required. Pay to apply.",
            compensation_amount=80.0,
        )
    )
    assert blocked["qualification_classification"] == "Disqualified"
    assert blocked["scoring"]["score"] < PRIORITY_THRESHOLD
    assert blocked["scoring"]["mandatory_qualifications_passed"] is False
    assert blocked["outcome"] == "NOT_SUITABLE"


def test_compensation_basis_distinguishes_official_estimated_unknown() -> None:
    official = score_opportunity(_digital(), {"qualification_classification": "Qualified"})
    assert official["compensation_basis"] == "official"

    estimated = score_opportunity(
        _digital(compensation_official=False, compensation_source="estimated"),
        {"qualification_classification": "Conditionally qualified"},
    )
    assert estimated["compensation_basis"] == "estimated"

    unknown = score_opportunity(
        {
            "opportunity_title": "Role",
            "description": "Remote email drafting.",
            "physical_presence_required": "false",
        },
        {"qualification_classification": "Insufficient evidence", "missing_information": ["compensation"]},
    )
    assert unknown["compensation_basis"] == "unknown"
    assert unknown["fabricated_budget"] is False


def test_profit_protection_estimates_and_never_authorizes_purchases() -> None:
    result = qualify_opportunity(_digital(estimated_hours=8))
    profit = result["profit_protection"]
    assert profit["is_estimate"] is True
    assert profit["purchase_authorized"] is False
    assert profit["estimated_gross_value"] is not None
    assert profit["estimated_labor_cost"] >= 0
    assert profit["estimated_software_api_hosting"] >= 0
    assert profit["estimated_contractor_cost"] >= 0
    assert profit["estimated_fees"] >= 0
    assert profit["estimated_materials"] >= 0
    assert profit["estimated_travel"] >= 0
    assert profit["estimated_gross_profit"] is not None
    assert profit["estimated_margin_pct"] is not None
    assert profit["financial_exposure"] >= 0
    assert profit["delivery_time"]["is_estimate"] is True
    assert profit["decision"] in {"accept", "escalate", "reject"}
    assert any("Estimate only" in line or "estimate" in line.lower() for line in profit["explanations"])
    assert any("not authorized" in line.lower() for line in profit["explanations"])

    unprofitable = estimate_profit_protection(
        _digital(compensation_amount=5.0, estimated_hours=40, estimated_labor_cost=500),
        {"qualification_classification": "Qualified", "matched_capabilities": ["EMAIL_DRAFTING"]},
    )
    assert unprofitable["decision"] == "reject"
    assert unprofitable["purchase_authorized"] is False

    unknown = estimate_profit_protection(
        {"opportunity_title": "Unknown pay", "description": "Remote email drafting."},
        {"qualification_classification": "Qualified", "matched_capabilities": ["EMAIL_DRAFTING"]},
    )
    assert unknown["estimated_gross_value"] is None
    assert unknown["cannot_verify_without_live_data"] is True
    assert unknown["decision"] == "escalate"
    assert unknown["live_market_data_used"] is False


def test_fee_money_disqualification_never_overridden_by_score_or_profit() -> None:
    result = qualify_opportunity(
        _digital(
            description=(
                "High-pay remote email drafting and CRM notes. Application fee required. "
                "Pay to apply. $200/hr."
            ),
            compensation_amount=200.0,
            estimated_hours=2,
        )
    )
    assert result["fee_required"] is True
    assert result["qualification_classification"] == "Disqualified"
    assert "never overridden" in result["qualification_explanation"].lower()
    assert result["outcome"] == "NOT_SUITABLE"
    assert result["auto_prepare_allowed"] is False
    assert result["profit_protection"]["decision"] == "reject"
    assert result["scoring"]["score"] < PRIORITY_THRESHOLD
    assert result["work_score"] == result["scoring"]["score"]


def test_expired_duplicate_and_suspicious_classes() -> None:
    expired = qualify_opportunity(
        _digital(application_deadline=datetime.now(timezone.utc) - timedelta(days=2))
    )
    assert expired["qualification_classification"] == "Expired"
    assert expired["expired_opportunity"] is True

    duplicate = qualify_opportunity(_digital(duplicate=True, duplicate_of="WR-OTHER"))
    assert duplicate["qualification_classification"] == "Duplicate"

    suspicious = qualify_opportunity(
        _digital(
            description=(
                "Remote email drafting. Send wire via Western Union. Gift card payment. "
                "Pay us first. No license."
            )
        )
    )
    assert suspicious["qualification_classification"] == "Suspicious or unverifiable"
    assert suspicious["outcome"] == "NOT_SUITABLE"


def test_owner_action_and_conditional_classes() -> None:
    owner = qualify_opportunity(
        _digital(
            description=(
                "Fully remote email drafting and CRM notes. Must call the hiring manager. "
                "Create an account on the portal. No upfront fee."
            )
        )
    )
    assert owner["qualification_classification"] == "Owner action required"
    assert owner["owner_actions"]

    conditional = qualify_opportunity(
        _digital(
            description=(
                "Fully remote email drafting and CRM notes. Electronic signature and accept "
                "the contract required. No upfront fee."
            )
        )
    )
    assert conditional["qualification_classification"] in {
        "Owner action required",
        "Conditionally qualified",
    }
    assert conditional["qualification_explanation"]


def test_simulated_admin_keeps_legacy_outcome_with_additive_fields() -> None:
    admin = next(item for item in simulated_opportunities() if item["fixture_id"] == "sim-admin-remote")
    result = qualify_opportunity(admin)
    assert result["outcome"] == "NOVA_CAN_PERFORM"
    assert result["deceptive_score_used"] is False
    assert "scoring" in result
    assert "profit_protection" in result
    assert result["profit_protection"]["purchase_authorized"] is False
    assert result["work_score"] is not None
