"""Tests for Work & Revenue proposals, submission states, and agent handoff contracts."""
from __future__ import annotations

import pytest

from app.core.nova.work_revenue import agent_handoffs as handoffs
from app.core.nova.work_revenue import fulfillment
from app.core.nova.work_revenue import proposals
from app.core.nova.work_revenue import submission_states as states
from app.core.nova.work_revenue.verified_profile import OWNER_INPUT_REQUIRED


def _sparse_owner_facts() -> dict:
    """Only legal name provided; everything else missing."""
    return {
        "facts": [
            {
                "fact_id": "legal_business_name",
                "value_status": "PROVIDED",
                "value_display": "Amicor Health, LLC",
            },
            {
                "fact_id": "certifications",
                "value_status": "MISSING",
                "value_display": OWNER_INPUT_REQUIRED,
            },
            {
                "fact_id": "references",
                "value_status": "MISSING",
                "value_display": OWNER_INPUT_REQUIRED,
            },
        ]
    }


def _opportunity(**overrides):
    base = {
        "opportunity_id": "NWO-TEST-1",
        "opportunity_title": "Remote data cleanup",
        "company_name": "Example Buyer",
        "description": "Need spreadsheet cleanup. Certification preferred. References requested.",
        "requirements": "Provide insurance and license details if available.",
    }
    base.update(overrides)
    return base


# --- proposals honesty -------------------------------------------------------


def test_proposal_package_flags_missing_owner_facts():
    package = proposals.prepare_proposal_package(
        _opportunity(),
        owner_facts=_sparse_owner_facts(),
    )
    assert package.externally_ready is False
    payload = package.as_dict()
    assert payload["externally_ready"] is False
    assert payload["status"] == "DRAFT"
    assert "pricing" in package.missing_owner_facts
    assert "availability" in package.missing_owner_facts
    assert "certifications" in package.missing_owner_facts or "licenses" in package.missing_owner_facts
    # Honesty: never-invent categories surface when unknown.
    assert any(
        item in package.missing_owner_facts
        for item in ("clients", "employees", "contract_history", "revenue", "years_of_experience")
    )
    for doc in package.documents:
        assert doc.status == "DRAFT"
        assert doc.invented_claims is False
        assert doc.externally_ready is False
        assert OWNER_INPUT_REQUIRED in doc.body
        assert proposals.asserts_no_invented_claims(doc)


def test_capability_statement_does_not_invent_clients_or_certs():
    doc = proposals.build_capability_statement(
        owner_facts=_sparse_owner_facts(),
        opportunity=_opportunity(),
    )
    body = doc.body.lower()
    assert "named clients claimed: none" in body
    assert "certifications claimed: none" in body
    assert "employee headcount claimed: none" in body
    assert "contract history claimed: none" in body
    assert "certifications" in doc.missing_owner_facts or OWNER_INPUT_REQUIRED in doc.body
    assert proposals.asserts_no_invented_claims(doc)


def test_quotation_flags_missing_price_and_stays_uncommitted():
    doc = proposals.build_quotation(owner_facts=_sparse_owner_facts(), opportunity=_opportunity())
    assert "pricing" in doc.missing_owner_facts
    assert "no price is committed" in doc.body.lower()
    assert OWNER_INPUT_REQUIRED in doc.body


def test_all_proposal_kinds_generate():
    package = proposals.prepare_proposal_package(_opportunity(), owner_facts=_sparse_owner_facts())
    kinds = {doc.kind for doc in package.documents}
    assert set(proposals.PROPOSAL_KINDS) == kinds


def test_asserts_no_invented_claims_rejects_banned_phrasing():
    fake = {
        "body": "We serve Fortune 500 clients with our 50 employees.",
        "invented_claims": False,
    }
    assert proposals.asserts_no_invented_claims(fake) is False


# --- submission state machine ------------------------------------------------


def test_submission_state_catalog_covers_canonical_labels():
    catalog = states.state_catalog()
    labels = {row["label"] for row in catalog}
    expected = {
        "Draft prepared",
        "Qualification completed",
        "Owner approval required",
        "Approved for submission",
        "Submission attempted",
        "Submission confirmed",
        "Submission rejected",
        "Buyer response received",
        "Awarded",
        "Not selected",
        "Withdrawn",
        "Expired",
    }
    assert expected == labels


def test_happy_path_requires_evidence_before_confirmed():
    evidence = states.SubmissionEvidence(
        kind="portal_receipt",
        reference="RCPT-1001",
        provider_id="remotive",
    )
    # Approval requires owner auth.
    denied = states.can_transition(
        states.OWNER_APPROVAL_REQUIRED,
        states.APPROVED_FOR_SUBMISSION,
        owner_authorized=False,
    )
    assert denied.ok is False
    assert denied.owner_auth_required is True

    approved = states.transition(
        states.OWNER_APPROVAL_REQUIRED,
        states.APPROVED_FOR_SUBMISSION,
        owner_authorized=True,
    )
    assert approved.ok is True

    # Attempt without evidence fails closed.
    blocked = states.can_transition(
        states.APPROVED_FOR_SUBMISSION,
        states.SUBMISSION_ATTEMPTED,
        owner_authorized=True,
        evidence=None,
    )
    assert blocked.ok is False
    assert blocked.evidence_required is True

    attempted = states.transition(
        states.APPROVED_FOR_SUBMISSION,
        states.SUBMISSION_ATTEMPTED,
        owner_authorized=True,
        evidence=evidence,
    )
    assert attempted.ok is True

    confirmed = states.transition(
        states.SUBMISSION_ATTEMPTED,
        states.SUBMISSION_CONFIRMED,
        owner_authorized=True,
        evidence=evidence,
    )
    assert confirmed.ok is True
    assert confirmed.label == "Submission confirmed"


def test_mass_submission_blocked():
    result = states.can_transition(
        states.APPROVED_FOR_SUBMISSION,
        states.SUBMISSION_ATTEMPTED,
        owner_authorized=True,
        evidence={"kind": "transport_receipt", "reference": "T-1"},
        batch_size=5,
    )
    assert result.ok is False
    assert result.mass_submission_blocked is True
    with pytest.raises(states.SubmissionStateError):
        states.guard_no_mass_submission(["a1", "a2"])


def test_contract_signing_requires_owner_auth():
    result = states.can_transition(
        states.APPROVED_FOR_SUBMISSION,
        states.SUBMISSION_ATTEMPTED,
        owner_authorized=False,
        signing_contract=True,
        evidence={"kind": "portal_confirmation_id", "reference": "P-9"},
    )
    assert result.ok is False
    assert result.contract_signing_blocked is True
    with pytest.raises(states.SubmissionStateError):
        states.guard_no_unsigned_contract(owner_authorized=False, signing_contract=True)


def test_invalid_transition_rejected():
    result = states.can_transition(
        states.DRAFT_PREPARED,
        states.AWARDED,
        owner_authorized=True,
        evidence={"kind": "portal_receipt", "reference": "X"},
    )
    assert result.ok is False
    with pytest.raises(states.SubmissionStateError):
        states.transition(states.DRAFT_PREPARED, states.AWARDED, owner_authorized=True)


def test_normalize_accepts_owner_facing_labels():
    assert states.normalize_submission_state("Owner approval required") == states.OWNER_APPROVAL_REQUIRED
    assert states.label_for(states.EXPIRED) == "Expired"


# --- agent handoff contracts -------------------------------------------------


def test_handoff_schema_validation_and_assignment_id():
    handoff = handoffs.create_handoff(
        target="growth_agent",
        intent="lead_nurture_draft",
        organization_id="org-1",
        opportunity_id="NWO-1",
        payload={"note": "contract only"},
    )
    assert handoff.assignment_id.startswith("WR-HO-")
    assert handoff.status == "queued"
    assert handoff.executed is False
    assert handoff.rebuild_forbidden is True
    normalized = handoffs.validate_handoff_schema(handoff.as_dict())
    assert normalized["assignment_id"] == handoff.assignment_id
    assert normalized["target"] == "growth_agent"
    assert normalized["contract_only"] is True


def test_handoff_status_updates_and_completion_evidence():
    handoff = handoffs.operations_handoff(
        intent="engagement_task_create",
        organization_id="org-1",
    )
    handoff = handoffs.record_status_update(handoff, status="assigned")
    handoff = handoffs.record_status_update(handoff, status="accepted")
    handoff = handoffs.record_status_update(handoff, status="in_progress")
    handoff = handoffs.attach_completion_evidence(
        handoff,
        {"kind": "task_log", "reference": "TASK-22", "summary": "draft prepared"},
    )
    assert handoff.status == "completed"
    assert len(handoff.completion_evidence) == 1
    assert handoff.status_updates[-1]["status"] == "completed"


def test_handoff_failure_escalation():
    handoff = handoffs.creative_studio_handoff(
        intent="asset_brief",
        organization_id="org-1",
    )
    handoff = handoffs.record_status_update(handoff, status="assigned")
    handoff = handoffs.escalate_failure(handoff, reason="generator unavailable", level="owner")
    assert handoff.status == "escalated"
    assert handoff.failure_escalation is not None
    assert handoff.failure_escalation["level"] == "owner"
    assert "generator unavailable" in handoff.failure_escalation["reason"]


def test_voiceledger_handoff_is_offline_accounting_export_only():
    handoff = handoffs.voiceledger_accounting_export(
        organization_id="org-1",
        payload={"export_format": "csv"},
    )
    assert handoff.target == "voiceledger"
    assert handoff.privacy_mode == handoffs.VOICELEDGER_PRIVACY_MODE
    assert handoff.payload["export_only"] is True
    assert handoff.payload["online_sync"] is False
    with pytest.raises(handoffs.HandoffContractError):
        handoffs.create_handoff(
            target="voiceledger",
            intent="accounting_export",
            organization_id="org-1",
            payload={"live_payment": True},
        )


def test_handoff_rejects_unknown_target_and_intent():
    with pytest.raises(handoffs.HandoffContractError):
        handoffs.create_handoff(
            target="billing_rebuild",
            intent="anything",
            organization_id="org-1",
        )
    with pytest.raises(handoffs.HandoffContractError):
        handoffs.create_handoff(
            target="growth_agent",
            intent="not_a_real_intent",
            organization_id="org-1",
        )


def test_handoff_schema_requires_core_fields():
    with pytest.raises(handoffs.HandoffContractError):
        handoffs.validate_handoff_schema({"target": "growth_agent"})


def test_central_intelligence_handoff_contract_only():
    handoff = handoffs.central_intelligence_handoff(
        intent="owner_briefing_request",
        organization_id="org-1",
        application_id="NWA-1",
    )
    catalog = handoffs.handoff_contract_catalog()
    assert "central_intelligence" in catalog["targets"]
    assert handoff.as_dict()["executed"] is False
    assert "not invoked" in catalog["note"].lower() or "not rebuilt" in catalog["note"].lower()


# --- fulfillment scaffolding -------------------------------------------------


def test_fulfillment_refuses_complete_without_evidence():
    wf = fulfillment.create_fulfillment_workflow(organization_id="org-1", award_reference="AWARD-1")
    fulfillment.start_stage(wf, "onboarding")
    with pytest.raises(fulfillment.FulfillmentError):
        fulfillment.complete_stage(wf, "onboarding")
    fulfillment.attach_stage_evidence(
        wf,
        "onboarding",
        {"kind": "owner_onboarding_ack", "reference": "ACK-1"},
    )
    fulfillment.complete_stage(wf, "onboarding")
    assert wf.stages["onboarding"].status == "COMPLETE"


def test_fulfillment_escalates_unsupported_capability():
    result = fulfillment.scaffold_post_award(
        organization_id="org-1",
        award_reference="AWARD-2",
        requested_capabilities=["DRIVING", "PHYSICAL_LABOR"],
    )
    assert result["policy"]["complete_without_evidence"] is False
    assert result["workflow"]["complete"] is False
    assert len(result["workflow"]["unsupported_escalations"]) >= 2
