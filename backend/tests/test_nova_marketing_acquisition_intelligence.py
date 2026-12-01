"""Marketing & Customer Acquisition Intelligence — audit, gates, schedules."""

from __future__ import annotations

import os

os.environ["NOVA_CENTRAL_INTELLIGENCE_ENABLED"] = "true"
os.environ["NOVA_CI_EXECUTIVE_OWNER_EMAILS"] = "admin@amicor.local"
os.environ.setdefault("TESTING", "true")

from app.core.nova.central_intelligence.assistant import assistant_answer
from app.core.nova.central_intelligence.contract_execution.scoring import QUALIFICATION_THRESHOLD
from app.core.nova.central_intelligence.marketing_acquisition.connectors import audit_all_connectors
from app.core.nova.central_intelligence.marketing_acquisition.intelligence import (
    content_calendar_prep,
    market_demand_from_research,
    match_leads_to_capabilities,
)
from app.core.nova.central_intelligence.marketing_acquisition.schedules import marketing_sync_window_key
from app.core.nova.central_intelligence.marketing_acquisition.service import marketing_acquisition_snapshot
from app.core.nova.creative_studio.flags import EXTERNAL_PUBLISHING_ENABLED


def test_connector_audit_is_honest_about_metricool_and_publish():
    audit = audit_all_connectors(attempt_live=False)
    assert audit["metricool_integrated"] is False
    assert audit["external_publishing_enabled"] is False
    assert audit["chatgpt_plugin_access_transfers_to_hosted_runtime"] is False
    platforms = {row["platform"] for row in audit["social"]}
    assert "Metricool" in platforms
    assert "Facebook" in platforms
    assert "Pinterest" in platforms
    metricool = next(row for row in audit["social"] if row["platform"] == "Metricool")
    assert metricool["status"] in {"absent", "unconfigured", "configured_not_probed"}
    assert metricool.get("operational") is not True
    assert EXTERNAL_PUBLISHING_ENABLED is False


def test_metricool_unconfigured_never_marked_operational(monkeypatch):
    monkeypatch.delenv("METRICOOL_API_TOKEN", raising=False)
    monkeypatch.delenv("METRICOOL_USER_TOKEN", raising=False)
    monkeypatch.delenv("METRICOOL_USER_ID", raising=False)
    from app.core.nova.central_intelligence.marketing_acquisition.adapters.metricool import (
        retrieve_metricool,
    )

    result = retrieve_metricool(attempt_live=True)
    assert result["operational"] is False
    assert result["hosted_runtime_ready"] is False
    assert result["status"] == "unconfigured"
    assert "METRICOOL_API_TOKEN" in (result.get("failure") or {}).get("missing", [])


def test_content_calendar_prep_never_authorizes_publish():
    calendar = content_calendar_prep(days=7)
    assert calendar["authorized_scheduled_publishing"] is False
    assert calendar["external_publishing_enabled"] is False
    assert len(calendar["items"]) == 7
    assert all(item["publish_authorized"] is False for item in calendar["items"])


def test_lead_matching_keeps_contract_threshold_and_no_fabrication():
    research = {
        "authoritative_totals": {
            "raw_evaluations_last_cycle": 10,
            "unique_opportunities": 5,
            "verified_eligible_contracts": 1,
            "actual_customers": 0,
        },
        "filters": {"qualified": 2, "rejected": 3},
        "verified_eligible_items": [
            {
                "company_or_organization": "Example Org",
                "opportunity_title": "Technology assessment",
                "official_url": "https://example.test/rfp",
            }
        ],
    }
    demand = market_demand_from_research(research)
    assert demand["fabricated"] is False
    assert demand["implies_paying_customers"] is False
    assert demand["contract_qualification_threshold"] == QUALIFICATION_THRESHOLD
    leads = match_leads_to_capabilities(opportunity_research=research)
    assert leads["fabricated_prospects"] is False
    assert leads["spam_or_fake_engagement"] is False
    assert leads["qualified_lead_count"] == 1
    assert leads["qualified_leads"][0]["auto_submit"] is False
    assert leads["minimum_contract_qualification_threshold"] == 8.5


def test_marketing_snapshot_labels_unavailable_metrics():
    snap = marketing_acquisition_snapshot(organization_id="org-test", attempt_live=False)
    assert snap["external_publishing_enabled"] is False
    assert snap["live_email"] is False
    assert snap["charge"] is False
    assert snap["website_visitors"] is None
    assert "website_visitors" in snap["unavailable_metrics"]
    assert snap["operating_costs"]["new_expenses_in_this_release"] == 0
    assert snap["operating_costs"]["paid_services_activated"] is False
    assert QUALIFICATION_THRESHOLD == snap["contract_qualification_threshold"]
    assert snap["owner_authorization_workflow"]["scopes"]
    # Env *names* may appear; secret *values* must not.
    assert "ya29." not in str(snap)
    assert "-----BEGIN" not in str(snap)


def test_assistant_answers_marketing_without_fabricating_traffic():
    snap = {
        "organization_id": "org-test",
        "marketing_and_customer_acquisition": marketing_acquisition_snapshot(
            organization_id="org-test", attempt_live=False
        ),
        "executive_overview": {},
        "agent_activity": {},
        "financial_intelligence": {},
        "product_management": {"registry": {}},
        "opportunity_lifecycle": {},
        "executive_report": {},
        "growth_readiness": {},
        "security_and_emergency": {},
        "master_intelligence": {},
        "customers_and_opportunities": [],
        "contracts_and_proposals": [],
        "opportunity_research_history": {"authoritative_totals": {}},
    }
    reply = assistant_answer(snap, "How is marketing and Metricool looking?")
    assert reply["paid_model"] is False
    assert reply["live_email"] is False
    assert "Metricool" in reply["answer"] or "metricool" in reply["answer"].lower()
    assert "marketing_and_customer_acquisition" in reply["sources"]


def test_marketing_sync_window_key_two_hour_bucket():
    key = marketing_sync_window_key()
    assert key.startswith("mkt-sync:")
    assert "T" in key


def test_lead_lanes_distinguish_research_from_growth_prospects():
    research = {
        "filters": {"qualified": 2},
        "verified_eligible_items": [
            {
                "company_or_organization": "Buyer Co",
                "opportunity_title": "Managed services RFP",
                "official_url": "https://example.test/rfp",
                "qualification_score": 9.0,
            }
        ],
    }
    prospects = [
        {
            "company_name": "Buyer Co",
            "title": "Managed services RFP",
            "status": "qualified",
            "score": 90,
            "is_synthetic": False,
            "fingerprint": "abc",
        },
        {
            "company_name": "Demo Co",
            "title": "Synthetic",
            "status": "qualified",
            "score": 90,
            "is_synthetic": True,
            "fingerprint": "syn",
        },
    ]
    leads = match_leads_to_capabilities(opportunity_research=research, growth_prospects=prospects)
    assert leads["research_match_count"] == 1
    assert leads["buyer_lead_count"] == 1
    assert leads["growth_engine_prospects"]["genuine"] == 1
    assert leads["growth_engine_prospects"]["synthetic"] == 1
    assert leads["lane_distinction"]["research_matches"]


def _eligible_row(**overrides):
    row = {
        "company_or_organization": "Harbor Clinics",
        "opportunity_title": "CRM support solicitation",
        "official_url": "https://osp.admin.mn.gov/notice/harbor-ci",
        "qualification_score": 9.2,
        "source": "mn_osp",
        "buyer_kind": "contract",
        "filter_status": "qualified",
        "verified_eligible_contract": True,
        "is_synthetic": False,
        "no_application_fee": True,
        "application_deadline": "2027-06-01T00:00:00+00:00",
        "deadline_available": True,
        "service_requirements": "Managed CRM support, reporting, and website operations for clinic network.",
        "rationale": "Verified eligible procurement notice for professional CRM and operations support services.",
    }
    row.update(overrides)
    return row


def test_missing_qualification_score_stays_unverified_no_threshold_fallback():
    from app.core.nova.central_intelligence.marketing_acquisition.buyer_leads import (
        evaluate_buyer_lead_qualification,
    )

    decision = evaluate_buyer_lead_qualification(_eligible_row(qualification_score=None))
    assert decision["unverified"] is True
    assert decision["qualified"] is False
    assert decision["contract_score"] is None
    assert "missing_invalid_or_out_of_range_qualification_score" in decision["blockers"]
    assert decision["minimum_contract_qualification_threshold"] == QUALIFICATION_THRESHOLD


def test_persist_buyer_leads_from_research_dedupes_and_marks_genuine():
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool

    from app.core.nova.central_intelligence.marketing_acquisition.buyer_leads import (
        persist_buyer_leads_from_research,
    )
    from app.core.nova.growth_agent.models import GaEngineProspect
    from app.core.nova.growth_agent.schema_ensure import ensure_growth_agent_schema

    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    ensure_growth_agent_schema(bind=engine)
    db = sessionmaker(bind=engine)()
    org = "org-buyer-bridge"
    research = {"verified_eligible_items": [_eligible_row()]}
    first = persist_buyer_leads_from_research(db, org, research)
    assert first["buyer_leads_created"] == 1
    assert first["score_fallback_forbidden"] is True
    second = persist_buyer_leads_from_research(db, org, research)
    assert second["buyer_leads_created"] == 0
    rows = db.query(GaEngineProspect).filter_by(organization_id=org).all()
    assert len(rows) == 1
    assert rows[0].is_synthetic is False
    assert rows[0].status == "qualified"
    assert first["minimum_contract_qualification_threshold"] == QUALIFICATION_THRESHOLD

    blocked = persist_buyer_leads_from_research(
        db,
        "org-buyer-bridge-2",
        {"verified_eligible_items": [_eligible_row(qualification_score=None, official_url="https://example.test/x")]},
    )
    assert blocked["buyer_leads_created"] == 0
    assert blocked["unverified_missing_score"] >= 1
    db.close()


def test_synthetic_and_fee_records_are_not_promoted():
    from app.core.nova.central_intelligence.marketing_acquisition.buyer_leads import (
        evaluate_buyer_lead_qualification,
    )

    synthetic = evaluate_buyer_lead_qualification(_eligible_row(is_synthetic=True))
    assert synthetic["qualified"] is False
    assert "synthetic_forbidden" in synthetic["blockers"]
    fee = evaluate_buyer_lead_qualification(
        _eligible_row(qualification_or_rejection_reason="Rejected: application fee required", no_application_fee=False)
    )
    assert fee["qualified"] is False
    assert any("fee" in b for b in fee["blockers"])
    # Drop the affirmative flag entirely — unknown fees stay unverified.
    unknown_fee = evaluate_buyer_lead_qualification(
        {k: v for k, v in _eligible_row().items() if k != "no_application_fee"}
    )
    assert unknown_fee["qualified"] is False
    assert unknown_fee["unverified"] is True
    assert "application_fee" in unknown_fee["unverified_reasons"]


def test_deadline_score_source_and_eligibility_gates():
    from app.core.nova.central_intelligence.marketing_acquisition.buyer_leads import (
        evaluate_buyer_lead_qualification,
    )

    assert evaluate_buyer_lead_qualification(_eligible_row(application_deadline="not-a-date"))["qualified"] is False
    assert any("deadline_unparseable" in b for b in evaluate_buyer_lead_qualification(
        _eligible_row(application_deadline="not-a-date")
    )["blockers"])
    assert any("deadline_expired" in b for b in evaluate_buyer_lead_qualification(
        _eligible_row(application_deadline="2020-01-01T00:00:00+00:00")
    )["blockers"])
    assert evaluate_buyer_lead_qualification(_eligible_row(qualification_score=float("nan")))["contract_score"] is None
    assert evaluate_buyer_lead_qualification(_eligible_row(qualification_score=95))["contract_score"] is None
    assert evaluate_buyer_lead_qualification(
        _eligible_row(official_url="https://random-blog.example/rfp", source="mn_osp")
    )["qualified"] is False
    assert evaluate_buyer_lead_qualification(
        _eligible_row(verified_eligible_contract=None, filter_status="qualified")
    )["qualified"] is False
    ok = evaluate_buyer_lead_qualification(_eligible_row())
    assert ok["qualified"] is True


def test_synthetic_prospect_never_converted_to_genuine():
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool
    from uuid import uuid4

    from app.core.nova.central_intelligence.marketing_acquisition.buyer_leads import (
        persist_buyer_leads_from_research,
    )
    from app.core.nova.growth_agent.models import GaEngineProspect
    from app.core.nova.growth_agent.schema_ensure import ensure_growth_agent_schema
    from app.core.nova.work_revenue.providers import opportunity_fingerprint

    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    ensure_growth_agent_schema(bind=engine)
    db = sessionmaker(bind=engine)()
    org = "org-synth-iso"
    row = _eligible_row()
    fp = opportunity_fingerprint(
        organization_id=org,
        company_name=row["company_or_organization"],
        opportunity_title=row["opportunity_title"],
        source_url=row["official_url"],
    )
    db.add(
        GaEngineProspect(
            id=str(uuid4()),
            organization_id=org,
            fingerprint=fp,
            company_name=row["company_or_organization"],
            title=row["opportunity_title"],
            source_url=row["official_url"],
            source_name="demo",
            score=50,
            status="discovered",
            is_synthetic=True,
        )
    )
    db.commit()
    result = persist_buyer_leads_from_research(db, org, {"verified_eligible_items": [row]})
    assert result["buyer_leads_created"] == 0
    assert result["synthetic_records_isolated"] >= 1
    assert result["synthetic_conversion_forbidden"] is True
    existing = db.query(GaEngineProspect).filter_by(organization_id=org, fingerprint=fp).one()
    assert existing.is_synthetic is True
    db.close()


def test_google_maps_hard_disabled_and_connection_states():
    from app.core.nova.central_intelligence.marketing_acquisition.adapters.google import (
        retrieve_google_ecosystem,
    )
    from app.core.nova.central_intelligence.marketing_acquisition.connection_states import (
        normalize_connection_state,
    )

    bundle = retrieve_google_ecosystem(attempt_live=False, organization_id="org-a")
    assert bundle["maps_enabled"] is False
    maps = next(c for c in bundle["connectors"] if "Maps" in c["platform"])
    assert maps["operational"] is not True
    assert maps["failure"]["code"] == "maps_hard_disabled"
    assert normalize_connection_state({"status": "unconfigured"}) == "unconfigured"
    assert normalize_connection_state({
        "status": "connected_readonly",
        "operational": True,
        "retrieval_succeeded": True,
        "last_successful_sync_utc": "2026-11-30T00:00:00+00:00",
    }) == "successfully_connected"
    assert normalize_connection_state({
        "status": "connected_readonly",
        "credentials_configured": True,
        "operational": False,
    }) != "successfully_connected"
    assert normalize_connection_state({"status": "expired"}) == "expired"
    assert normalize_connection_state({"status": "auth_failed", "failure": {"code": "x"}}) == "failed"


def test_mailbox_authorization_requires_authorized_inbox():
    from app.core.nova.central_intelligence.marketing_acquisition.correspondence import (
        verify_mailbox_authorization,
    )

    assert verify_mailbox_authorization(
        organization_id="org-a",
        account_email="biz@amicor.example",
        authorized_inbox="biz@amicor.example",
    )["authorized"] is True
    assert verify_mailbox_authorization(
        organization_id="org-a",
        account_email="personal@gmail.com",
        authorized_inbox="biz@amicor.example",
    )["authorized"] is False
    assert verify_mailbox_authorization(
        organization_id="org-a",
        account_email="biz@amicor.example",
        authorized_inbox=None,
    )["authorized"] is False


def test_google_env_tokens_refuse_cross_org(monkeypatch):
    monkeypatch.setenv("GOOGLE_CI_REFRESH_TOKEN", "refresh-token-value")
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "client")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "secret")
    monkeypatch.setenv("NOVA_CI_GOOGLE_BOUND_ORG_ID", "org-bound")
    from app.core.nova.central_intelligence.marketing_acquisition.adapters.google import (
        retrieve_google_ecosystem,
    )

    bundle = retrieve_google_ecosystem(attempt_live=False, organization_id="org-other")
    assert bundle["org_bound_env_tokens"] is False
    live = retrieve_google_ecosystem(attempt_live=True, organization_id="org-other")
    assert live["shared_oauth_refresh_ok"] is False
    assert live["shared_oauth_error"] == "env_token_bound_to_another_organization"
