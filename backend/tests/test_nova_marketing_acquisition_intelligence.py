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
    audit = audit_all_connectors()
    assert audit["metricool_integrated"] is False
    assert audit["external_publishing_enabled"] is False
    assert audit["chatgpt_plugin_access_transfers_to_hosted_runtime"] is False
    platforms = {row["platform"] for row in audit["social"]}
    assert "Metricool" in platforms
    assert "Facebook" in platforms
    assert "Pinterest" in platforms
    metricool = next(row for row in audit["social"] if row["platform"] == "Metricool")
    assert metricool["status"] == "absent"
    assert EXTERNAL_PUBLISHING_ENABLED is False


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
    snap = marketing_acquisition_snapshot(organization_id="org-test")
    assert snap["external_publishing_enabled"] is False
    assert snap["live_email"] is False
    assert snap["charge"] is False
    assert snap["website_visitors"] is None
    assert "website_visitors" in snap["unavailable_metrics"]
    assert snap["operating_costs"]["new_expenses_in_this_release"] == 0
    assert snap["operating_costs"]["paid_services_activated"] is False
    assert QUALIFICATION_THRESHOLD == snap["contract_qualification_threshold"]


def test_assistant_answers_marketing_without_fabricating_traffic():
    snap = {
        "organization_id": "org-test",
        "marketing_and_customer_acquisition": marketing_acquisition_snapshot(organization_id="org-test"),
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
