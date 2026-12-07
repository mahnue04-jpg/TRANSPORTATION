"""Growth→Creative bridge prepare packages and NCI commercial readiness."""
from datetime import datetime, timezone
import pytest

from app.core.nova.commerce_growth_audit_pilot import AuditPage, CustomerQuestion, prepare_growth_audit
from app.core.nova.commerce_growth_audit_report import build_growth_audit_package
from app.core.nova.commerce_growth_central import central_growth_summary
from app.core.nova.commerce_growth_creative_bridge import (
    commercial_readiness_summary,
    prepare_creative_commercial_brief_request,
)
from app.core.nova.commerce_growth_creative_bridge_job import run_growth_creative_bridge
from app.core.nova.commerce_growth_ledger import ExecutionLedger

NOW = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)
SITE = "https://example.org/"
HTML = (
    '<html><head><title>Example</title><meta name="description" content="Services">'
    '<meta name="viewport" content="width=device-width"></head>'
    '<body><h1>Home</h1><img alt="logo" src="x"></body></html>'
)
QUESTIONS = (
    CustomerQuestion("How do I request a quote?", SITE),
    CustomerQuestion("What services are available?", SITE),
    CustomerQuestion("How long does delivery take?", SITE),
)


def _package(offer_id="growth_website_audit_49"):
    return build_growth_audit_package(
        site_url=SITE,
        pages=(AuditPage(SITE, 200, HTML, NOW),),
        questions=QUESTIONS,
        now=NOW,
        consent_recorded=True,
        offer_id=offer_id,
    )


def test_bridge_builds_brief_storyboard_captions_cta():
    package = _package()
    bridge = prepare_creative_commercial_brief_request(
        approved_strategy=package,
        now=NOW,
        owner_approved=True,
    )
    assert bridge["mode"] == "PREPARE_ONLY"
    assert bridge["status"] == "READY_FOR_CREATIVE_OWNER_REVIEW"
    assert bridge["paid_generation_authorized"] is False
    assert bridge["provider_submission_authorized"] is False
    assert bridge["customer_outreach_authorized"] is False
    assert bridge["stripe_live_authorized"] is False
    assert bridge["stripe_mode"] == "TEST"
    brief = bridge["creative_brief_request"]
    assert brief["topic"].startswith("How do I request")
    assert brief["duration_target"] == 30
    assert brief["cta"]
    assert len(bridge["storyboard_hints"]) == 6
    assert bridge["storyboard_hints"][-1]["heading"] == "CTA"
    assert bridge["captions"]["short_caption"]
    assert bridge["captions"]["burn_in_authorized"] is False
    assert "example.org" in bridge["cta"]["primary"] or "getamicor.com" in bridge["cta"]["on_screen"]
    assert bridge["nci_summary"]["lane"] == "growth_to_creative_bridge"
    assert bridge["nci_summary"]["paid_generation_authorized"] is False
    assert bridge["site_url"] == SITE.rstrip("/") or bridge["site_url"] == SITE
    assert bridge["director_import"]["compatible_with"] == "nova_ai_creative_director"
    assert bridge["director_import"]["import_endpoint"] == "/api/nova/creative/director/growth-plan"
    assert bridge["director_import"]["paid_generation_authorized"] is False
    assert bridge["director_import"]["publication_authorized"] is False
    assert isinstance(bridge["article_briefs"], list) and bridge["article_briefs"]
    assert isinstance(bridge["marketing_calendar"], list) and bridge["marketing_calendar"]


def test_bridge_requires_owner_approval_and_known_offer():
    package = _package()
    with pytest.raises(ValueError, match="Owner approval"):
        prepare_creative_commercial_brief_request(
            approved_strategy=package, now=NOW, owner_approved=False
        )
    bad = dict(package)
    bad["offer_id"] = "unknown_offer"
    with pytest.raises(ValueError, match="Supported"):
        prepare_creative_commercial_brief_request(
            approved_strategy=bad, now=NOW, owner_approved=True
        )


def test_bridge_accepts_customer_export_shape():
    package = _package("growth_monthly_marketing_99")
    export_like = {
        "status": "CUSTOMER_EXPORT_READY",
        "site_url": SITE,
        "offer_id": "growth_monthly_marketing_99",
        "article_briefs": package["audit"]["article_briefs"],
        "calendar": package["audit"]["calendar"],
        "seo_report": package["seo_report"],
    }
    bridge = prepare_creative_commercial_brief_request(
        approved_strategy=export_like, now=NOW, owner_approved=True, duration_target=15
    )
    assert bridge["source"]["offer_id"] == "growth_monthly_marketing_99"
    assert bridge["source"]["proposed_price_minor"] == 9900
    assert len(bridge["storyboard_hints"]) == 3


def test_commercial_readiness_test_only():
    readiness = commercial_readiness_summary(
        now=NOW,
        intake_status="RECORDED_UNVERIFIED",
        bridge_status="UNAVAILABLE",
    )
    assert readiness["status"] == "STAGING_PREPARE_ONLY"
    assert readiness["stripe_mode"] == "TEST"
    assert readiness["offers"]["growth_website_audit_49"]["proposed_price_minor"] == 4900
    assert readiness["offers"]["growth_monthly_marketing_99"]["proposed_price_minor"] == 9900
    assert readiness["production_ready"] is False
    with pytest.raises(ValueError):
        commercial_readiness_summary(now=NOW, stripe_mode="LIVE")


def test_bridge_job_and_central_summary(tmp_path):
    ledger = ExecutionLedger(tmp_path / "ledger.sqlite3")
    package = _package()
    disabled = run_growth_creative_bridge(
        ledger,
        scope="scope-a",
        now=NOW,
        approved_strategy=package,
        owner_approved=True,
        enabled=False,
    )
    assert disabled["status"] == "DISABLED"
    assert disabled["paid_generation_authorized"] is False

    result = run_growth_creative_bridge(
        ledger,
        scope="scope-a",
        now=NOW,
        approved_strategy=package,
        owner_approved=True,
        enabled=True,
    )
    assert result["status"] == "SUCCEEDED"
    assert result["bridge_package"]["status"] == "READY_FOR_CREATIVE_OWNER_REVIEW"
    assert result["paid_generation_authorized"] is False

    summary = central_growth_summary(ledger, authorized_scope="scope-a", now=NOW)
    assert summary["growth_creative_bridge_status"] == "RECORDED_UNVERIFIED"
    assert summary["bridge_status"] == "RECORDED_UNVERIFIED"
    assert summary["commercial_readiness"]["status"] == "STAGING_PREPARE_ONLY"
    assert summary["commercial_readiness"]["stripe_mode"] == "TEST"
    assert summary["commercial_readiness"]["pipeline_labels"]["creative_bridge"] == (
        "RECORDED_UNVERIFIED"
    )
    assert summary["customer_acceptance_dashboard"]["labels"]["creative_bridge"] == (
        "RECORDED_UNVERIFIED"
    )
    snap = summary["commercial_review_snapshots"]["growth_creative_bridge"]
    assert snap["counts"] == {"observed": 1, "qualified": 0, "held": 1}


def test_prepare_growth_audit_still_emits_briefs_and_calendar():
    audit = prepare_growth_audit(
        site_url=SITE,
        pages=(AuditPage(SITE, 200, HTML, NOW),),
        questions=QUESTIONS,
        now=NOW,
        consent_recorded=True,
    )
    assert len(audit["article_briefs"]) == 3
    assert len(audit["calendar"]) >= 10
    assert audit["marketing_calendar"]["publication_authorized"] is False
