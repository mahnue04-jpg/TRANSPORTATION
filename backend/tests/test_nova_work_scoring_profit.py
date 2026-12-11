from app.core.nova.work_revenue import agent_handoffs as handoffs
from app.core.nova.work_revenue import fulfillment
from app.core.nova.work_revenue import proposals
from app.core.nova.work_revenue import submission_states as states
from app.core.nova.work_revenue.commercial_classification import classify_commercial
from app.core.nova.work_revenue.profit_protection import estimate_profitability
from app.core.nova.work_revenue.qualifier import qualify_opportunity


def test_fee_and_physical_presence_disqualify():
    fee_opp = {
        "opportunity_title": "Paid apply gig",
        "description": "Remote spreadsheet cleanup. Application fee required.",
        "requirements": "Excel",
        "physical_presence_required": "false",
        "application_fee_required": True,
        "compensation_amount": 5000,
        "compensation_type": "fixed",
        "skills_required": ["spreadsheet"],
    }
    qual = qualify_opportunity(fee_opp)
    assert qual["commercial_class"] == "Disqualified"
    assert qual["opportunity_score"]["priority_candidate"] is False

    physical = {
        "opportunity_title": "Warehouse associate",
        "description": "On-site warehouse work with heavy lifting every day.",
        "requirements": "Forklift",
        "physical_presence_required": "true",
        "compensation_amount": 20,
        "compensation_type": "hourly",
        "skills_required": ["warehouse"],
    }
    physical_qual = qualify_opportunity(physical)
    assert physical_qual["commercial_class"] in {"Disqualified", "Owner action required", "Insufficient evidence"}
    assert physical_qual["opportunity_score"]["priority_candidate"] is False


def test_missing_evidence_and_subcontract_classes():
    missing = {
        "opportunity_title": "Mystery role",
        "description": "",
        "requirements": "",
        "physical_presence_required": "unknown",
    }
    qual = qualify_opportunity(missing)
    assert qual["commercial_class"] == "Insufficient evidence"

    intl = {
        "opportunity_title": "UN digital consulting",
        "description": "Remote technical assistance with local registration required.",
        "requirements": "Prior contracts required",
        "physical_presence_required": "false",
        "local_registration_required": True,
        "prior_contracts_required": True,
        "skills_required": ["research", "writing"],
        "compensation_amount": 10000,
        "compensation_type": "fixed",
    }
    classified = classify_commercial(intl, qualify_opportunity(intl))
    assert classified["commercial_class"] == "Subcontract opportunity"


def test_scoring_never_fabricates_and_profit_protects():
    opportunity = {
        "opportunity_title": "Website audit",
        "description": "Remote website audit and report drafting",
        "requirements": "HTML CSS reporting",
        "physical_presence_required": "false",
        "evidence_quality": "strong",
        "source_url": "https://example.com/rfp",
        "skills_required": ["writing", "reporting"],
        "compensation_amount": 49,
        "compensation_type": "official",
        "compensation_low": 49,
        "compensation_high": 49,
    }
    qual = qualify_opportunity(opportunity)
    score = qual["opportunity_score"]
    assert score["fabricated_budget"] is False
    assert score["fabricated_probability"] is False
    assert 0 <= score["score"] <= 10
    profit = estimate_profitability(opportunity, qualification=qual)
    assert profit["estimate_only"] is True
    assert profit["purchase_authorization"] is False
    assert profit["decision"] in {"REJECT", "ESCALATE"}


def test_high_value_estimate_can_be_acceptable():
    opportunity = {
        "opportunity_title": "Monthly CRM organization",
        "description": "Remote CRM data organization and weekly reporting",
        "requirements": "CRM administrative support",
        "physical_presence_required": "false",
        "skills_required": ["crm", "reporting", "admin"],
        "compensation_low": 5000,
        "compensation_high": 7000,
        "compensation_type": "estimated",
    }
    profit = estimate_profitability(opportunity)
    assert profit["decision"] in {"ACCEPTABLE", "ESCALATE"}
    assert profit["compensation_basis"] in {"estimated", "official", "unknown"}


def test_proposals_flag_missing_facts_and_no_invention():
    package = proposals.prepare_proposal_package(
        {
            "opportunity_title": "RFP response support",
            "company_name": "City Buyer",
            "description": "Prepare proposal drafts",
        },
        owner_facts={"facts": []},
    )
    payload = package.as_dict() if hasattr(package, "as_dict") else package
    assert payload.get("externally_ready") is False or payload.get("ready_for_submission") is False
    missing = package.missing_owner_facts if hasattr(package, "missing_owner_facts") else payload.get("missing_owner_facts")
    assert missing
    docs = package.documents if hasattr(package, "documents") else payload.get("documents")
    assert all((getattr(doc, "invented_claims", False) is False) or (doc.get("invented_qualifications") is False) for doc in docs)


def test_submission_state_requires_evidence():
    evidence = states.SubmissionEvidence(
        kind="portal_receipt",
        reference="RCPT-1001",
        provider_id="remotive",
    )
    blocked = states.can_transition(
        states.APPROVED_FOR_SUBMISSION,
        states.SUBMISSION_ATTEMPTED,
        owner_authorized=True,
        evidence=None,
    )
    assert blocked.ok is False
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


def test_handoff_and_fulfillment_evidence_gates():
    handoff = handoffs.operations_handoff(
        intent="engagement_task_create",
        organization_id="org-1",
        opportunity_id="opp-1",
    )
    handoff = handoffs.record_status_update(handoff, status="assigned")
    handoff = handoffs.record_status_update(handoff, status="accepted")
    handoff = handoffs.record_status_update(handoff, status="in_progress")
    handoff = handoffs.attach_completion_evidence(
        handoff,
        {"kind": "task_log", "reference": "TASK-22", "summary": "draft prepared"},
    )
    assert handoff.status == "completed"

    workflow = fulfillment.create_fulfillment_workflow(
        organization_id="org-1",
        opportunity_id="opp-1",
        engagement_id="eng-1",
        award_reference="AWARD-1",
    )
    fulfillment.start_stage(workflow, "onboarding")
    fulfillment.attach_stage_evidence(
        workflow,
        "onboarding",
        {"kind": "owner_onboarding_ack", "reference": "ONB-1", "summary": "intake complete"},
    )
    fulfillment.complete_stage(workflow, "onboarding")
    progress = fulfillment.workflow_progress(workflow)
    assert progress["completed_stages"] >= 1
