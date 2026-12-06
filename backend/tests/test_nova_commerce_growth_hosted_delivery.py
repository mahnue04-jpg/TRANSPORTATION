"""Hosted audit delivery preparation tests. No LIVE Stripe or outreach."""
from datetime import datetime, timezone

from app.core.nova.commerce_growth_hosted_delivery import prepare_hosted_audit_delivery_package

NOW = datetime(2026, 12, 6, 18, 0, tzinfo=timezone.utc)


def test_hosted_delivery_requires_seo_calendar_briefs_and_private_grant():
    blocked = prepare_hosted_audit_delivery_package(
        now=NOW,
        offer_id="growth_website_audit_49",
    )
    assert blocked["status"] == "BLOCKED"
    assert "SEO_REPORT_REQUIRED" in blocked["blockers"]
    assert "MARKETING_CALENDAR_REQUIRED" in blocked["blockers"]
    assert "ARTICLE_BRIEFS_REQUIRED" in blocked["blockers"]
    assert "PRIVATE_DELIVERY_GRANT_REQUIRED" in blocked["blockers"]
    assert "CUSTOMER_DASHBOARD_REQUIRED" in blocked["blockers"]
    assert "CREATIVE_BRIDGE_REQUIRED" in blocked["blockers"]
    assert blocked["paid_generation_authorized"] is False
    assert blocked["stripe_mode"] == "TEST"


def test_hosted_delivery_ready_with_complete_package():
    package = prepare_hosted_audit_delivery_package(
        now=NOW,
        offer_id="growth_monthly_marketing_99",
        seo_report={"pages_reviewed": 3},
        marketing_calendar=[{"day": 1, "task": "Review audit"}],
        article_briefs=[{"topic": "How to request a quote for services"}],
        private_grant_count=1,
        dashboard_summary={"status": "RECORDED_UNVERIFIED"},
        creative_bridge={
            "status": "READY_FOR_CREATIVE_OWNER_REVIEW",
            "paid_generation_authorized": False,
        },
        customer_report={"status": "CUSTOMER_EXPORT_READY", "markdown_report": "# Audit"},
        profitability_evidence={"status": "RECORDED_UNVERIFIED", "margin_bps": 2500},
    )
    assert package["status"] == "READY_FOR_OWNER_DELIVERY_REVIEW"
    assert package["blockers"] == []
    assert package["creative_bridge_ready"] is True
    assert package["artifacts"]["seo_report"]["pages_reviewed"] == 3
    assert package["artifacts"]["customer_report"]["status"] == "CUSTOMER_EXPORT_READY"
    assert package["nci_summary"]["lane"] == "growth_hosted_audit_delivery"
    assert package["nci_summary"]["paid_generation_authorized"] is False
    assert package["customer_outreach_authorized"] is False


def test_hosted_delivery_rejects_paid_generation_bridge():
    blocked = prepare_hosted_audit_delivery_package(
        now=NOW,
        offer_id="growth_website_audit_49",
        seo_report={"pages_reviewed": 1},
        marketing_calendar=[{"day": 1, "task": "Review"}],
        article_briefs=[{"topic": "How to request a quote for services"}],
        private_grant_count=1,
        dashboard_summary={"status": "RECORDED_UNVERIFIED"},
        creative_bridge={
            "status": "READY_FOR_CREATIVE_OWNER_REVIEW",
            "paid_generation_authorized": True,
        },
    )
    assert blocked["status"] == "BLOCKED"
    assert "CREATIVE_BRIDGE_REQUIRED" in blocked["blockers"]


def test_hosted_delivery_rejects_malformed_calendar_and_briefs():
    blocked = prepare_hosted_audit_delivery_package(
        now=NOW,
        offer_id="growth_website_audit_49",
        seo_report={"bad": 1},
        marketing_calendar=[{"bad": 1}],
        article_briefs=[{"bad": 1}],
        private_grant_count=1,
        dashboard_summary={"status": "RECORDED_UNVERIFIED"},
        creative_bridge={
            "status": "READY_FOR_CREATIVE_OWNER_REVIEW",
            "paid_generation_authorized": False,
        },
    )
    assert blocked["status"] == "BLOCKED"
    assert "SEO_REPORT_SCHEMA_INVALID" in blocked["blockers"]
    assert "MARKETING_CALENDAR_SCHEMA_INVALID" in blocked["blockers"]
    assert "ARTICLE_BRIEFS_SCHEMA_INVALID" in blocked["blockers"]
