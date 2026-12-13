"""Hosted customer audit delivery preparation for Growth Intelligence.

Assembles SEO reporting, marketing calendar, dashboard, and private delivery
readiness for supervised staging. Prepare-only; no outreach or LIVE Stripe.
"""
from datetime import timezone


def prepare_hosted_audit_delivery_package(
    *,
    now,
    offer_id,
    seo_report=None,
    marketing_calendar=None,
    article_briefs=None,
    private_grant_count=0,
    dashboard_summary=None,
    creative_bridge=None,
    customer_report=None,
    profitability_evidence=None,
    staging_host="staging.local",
):
    if now.utcoffset() is None:
        raise ValueError("Timezone-aware time required")
    if offer_id not in {"growth_website_audit_49", "growth_monthly_marketing_99"}:
        raise ValueError("Supported $49/$99 growth offer required")
    if not isinstance(staging_host, str) or not staging_host.strip():
        raise ValueError("Staging host required")

    seo = seo_report if isinstance(seo_report, dict) else {}
    calendar = list(marketing_calendar or [])
    briefs = list(article_briefs or [])
    report = customer_report if isinstance(customer_report, dict) else {}
    blockers = []
    if not seo:
        blockers.append("SEO_REPORT_REQUIRED")
    elif not any(seo.get(key) not in (None, "", [], {}) for key in ("pages_reviewed", "prioritized_fixes", "findings", "summary")):
        blockers.append("SEO_REPORT_SCHEMA_INVALID")
    if not calendar:
        blockers.append("MARKETING_CALENDAR_REQUIRED")
    elif not all(isinstance(row, dict) and (row.get("day") is not None or row.get("task") or row.get("title")) for row in calendar):
        blockers.append("MARKETING_CALENDAR_SCHEMA_INVALID")
    if not briefs:
        blockers.append("ARTICLE_BRIEFS_REQUIRED")
    elif not all(isinstance(row, dict) and (row.get("topic") or row.get("title") or row.get("headline")) for row in briefs):
        blockers.append("ARTICLE_BRIEFS_SCHEMA_INVALID")
    if int(private_grant_count or 0) < 1:
        blockers.append("PRIVATE_DELIVERY_GRANT_REQUIRED")

    bridge_ready = (
        isinstance(creative_bridge, dict)
        and creative_bridge.get("status") == "READY_FOR_CREATIVE_OWNER_REVIEW"
        and creative_bridge.get("paid_generation_authorized") is False
    )
    dashboard_ok = isinstance(dashboard_summary, dict)
    if not dashboard_ok:
        blockers.append("CUSTOMER_DASHBOARD_REQUIRED")
    if not bridge_ready:
        blockers.append("CREATIVE_BRIDGE_REQUIRED")
    if offer_id == "growth_monthly_marketing_99":
        if not isinstance(profitability_evidence, dict):
            blockers.append("MONTHLY_PROFITABILITY_EVIDENCE_REQUIRED")

    nci = {
        "lane": "growth_hosted_audit_delivery",
        "mode": "PREPARE_ONLY",
        "offer_id": offer_id,
        "seo_pages_reviewed": seo.get("pages_reviewed"),
        "calendar_day_count": len(calendar),
        "brief_count": len(briefs),
        "private_grant_count": int(private_grant_count or 0),
        "dashboard_ready": dashboard_ok,
        "creative_bridge_ready": bridge_ready,
        "stripe_mode": "TEST",
        "paid_generation_authorized": False,
        "customer_outreach_authorized": False,
        "verification": "unverified",
        "note": "Hosted audit delivery prepare summary for Central Intelligence.",
    }
    artifacts = {
        "seo_report": seo or None,
        "marketing_calendar": calendar,
        "article_briefs": briefs,
        "customer_report": report or None,
        "dashboard_summary": dashboard_summary if dashboard_ok else None,
        "creative_bridge": creative_bridge if isinstance(creative_bridge, dict) else None,
        "profitability_evidence": profitability_evidence
        if isinstance(profitability_evidence, dict)
        else None,
    }
    return {
        "schema_version": 1,
        "package_type": "hosted_audit_delivery_prep",
        "status": "READY_FOR_OWNER_DELIVERY_REVIEW" if not blockers else "BLOCKED",
        "offer_id": offer_id,
        "generated_at": now.astimezone(timezone.utc).isoformat(),
        "environment": "staging",
        "staging_host": staging_host.strip(),
        "seo_report_present": bool(seo),
        "marketing_calendar_count": len(calendar),
        "article_brief_count": len(briefs),
        "private_delivery_grant_count": int(private_grant_count or 0),
        "customer_dashboard_ready": dashboard_ok,
        "creative_bridge_ready": bridge_ready,
        "artifacts": artifacts,
        "blockers": blockers,
        "stripe_mode": "TEST",
        "stripe_live_authorized": False,
        "billing_authorized": False,
        "customer_outreach_authorized": False,
        "email_blast_authorized": False,
        "auto_publish": False,
        "paid_generation_authorized": False,
        "nci_summary": nci,
        "note": (
            "Hosted customer audit delivery prepare package. "
            "Secure private delivery and owner gates remain required."
        ),
    }
