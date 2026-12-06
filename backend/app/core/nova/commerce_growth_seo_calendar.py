"""SEO report and marketing-calendar builders for supervised growth audits.

Extends page-audit findings into an owner-review SEO summary and a bounded
30-day calendar. No ranking claims, indexing submissions, or publication.
"""
from .commerce_growth_service_offers import (
    AUDIT_ONE_TIME_MINOR,
    MONTHLY_MARKETING_MINOR,
)

_OFFER_CALENDAR = {
    "growth_website_audit_49": (
        (1, "Review baseline audit and prioritize fixes"),
        (2, "Confirm title and meta description updates for priority pages"),
        (3, "Review heading structure and image alt text gaps"),
        (4, "Review first draft brief and validate supporting facts"),
        (6, "Draft internal-link improvements from audit evidence"),
        (8, "Review second draft brief"),
        (10, "Owner review of proposed website copy changes"),
        (12, "Record approved on-page updates for owner verification"),
        (15, "Review third draft brief"),
        (18, "Prepare customer-facing SEO summary for private delivery"),
        (22, "Review approved website changes and collect observations"),
        (26, "Owner gate: confirm no ranking or traffic claims in customer report"),
        (30, "Compare available evidence and propose next month plan"),
    ),
    "growth_monthly_marketing_99": (
        (1, "Review baseline audit and prioritize fixes"),
        (2, "Confirm monthly SEO theme from customer questions"),
        (3, "Map priority fixes to week-one calendar slots"),
        (4, "Review first draft brief and validate supporting facts"),
        (5, "Owner review: publish gate remains closed"),
        (7, "Refresh competitor gap notes from supplied snapshots"),
        (8, "Review second draft brief"),
        (10, "Prepare week-two content outline from approved briefs"),
        (12, "Record on-page SEO changes still pending owner approval"),
        (14, "Mid-month evidence check: titles, descriptions, headings"),
        (15, "Review third draft brief"),
        (17, "Update marketing calendar with observed evidence only"),
        (19, "Owner review of draft customer SEO report"),
        (21, "Private delivery prep for approved monthly summary"),
        (22, "Review approved website changes and collect observations"),
        (24, "Plan remaining briefs without ranking guarantees"),
        (26, "Owner gate: confirm TEST billing and no live Stripe"),
        (28, "Assemble profitability and acceptance evidence package"),
        (29, "Owner checklist: remaining configuration and approvals"),
        (30, "Compare available evidence and propose next month plan"),
    ),
}


def build_seo_report(*, site_url, pages, prioritized_fixes):
    if not isinstance(site_url, str) or not site_url.strip():
        raise ValueError("Site URL required")
    if not isinstance(pages, (tuple, list)):
        raise ValueError("Page reports required")
    if not isinstance(prioritized_fixes, (tuple, list)):
        raise ValueError("Prioritized fixes required")
    issue_counts = {}
    pages_with_issues = 0
    for page in pages:
        if not isinstance(page, dict) or "page_url" not in page or "issues" not in page:
            raise ValueError("Invalid page report")
        codes = page["issues"]
        if not isinstance(codes, (tuple, list)):
            raise ValueError("Invalid page issues")
        if codes:
            pages_with_issues += 1
        for code in codes:
            if not isinstance(code, str) or not code.strip():
                raise ValueError("Invalid issue code")
            issue_counts[code] = issue_counts.get(code, 0) + 1
    top_issues = sorted(
        (
            {"issue": code, "page_count": count, "priority_hint": _priority_hint(code)}
            for code, count in issue_counts.items()
        ),
        key=lambda row: (row["priority_hint"], -row["page_count"], row["issue"]),
    )
    fix_by_priority = {1: 0, 2: 0, 3: 0}
    for fix in prioritized_fixes:
        if not isinstance(fix, dict) or "priority" not in fix:
            raise ValueError("Invalid prioritized fix")
        priority = fix["priority"]
        if priority not in fix_by_priority:
            raise ValueError("Unexpected fix priority")
        fix_by_priority[priority] += 1
    return {
        "status": "OWNER_REVIEW",
        "report_type": "supervised_seo_summary",
        "site_url": site_url,
        "pages_reviewed": len(pages),
        "pages_with_issues": pages_with_issues,
        "issue_counts": dict(sorted(issue_counts.items())),
        "top_issues": top_issues,
        "fix_counts_by_priority": fix_by_priority,
        "source_mode": "supplied_unverified",
        "search_demand_verified": False,
        "ranking_verified": False,
        "indexing_authorized": False,
        "publication_authorized": False,
        "note": (
            "SEO summary from supplied page snapshots only. "
            "Not independently authenticated search demand or ranking data."
        ),
    }


def build_marketing_calendar(*, offer_id, article_briefs=()):
    if offer_id not in _OFFER_CALENDAR:
        raise ValueError("Unknown offer")
    if not isinstance(article_briefs, (tuple, list)):
        raise ValueError("Article briefs required")
    brief_topics = []
    for brief in article_briefs[:3]:
        if not isinstance(brief, dict) or "topic" not in brief:
            raise ValueError("Invalid article brief")
        topic = str(brief["topic"]).strip()
        if not topic:
            raise ValueError("Brief topic required")
        brief_topics.append(topic[:180])
    # One task per calendar day so durable review stores stay uniquely keyed.
    brief_days = {4: 0, 8: 1, 15: 2}
    rows = []
    for day, task in _OFFER_CALENDAR[offer_id]:
        enriched = task
        brief_index = brief_days.get(day)
        if brief_index is not None and brief_index < len(brief_topics):
            enriched = f"{task} — focus: {brief_topics[brief_index]}"
        if len(enriched) > 250:
            enriched = enriched[:247] + "..."
        rows.append(
            {
                "day": day,
                "task": enriched,
                "offer_id": offer_id,
                "status": "DRAFT_REQUIRES_REVIEW",
            }
        )
    proposed_price = (
        AUDIT_ONE_TIME_MINOR
        if offer_id == "growth_website_audit_49"
        else MONTHLY_MARKETING_MINOR
    )
    return {
        "status": "OWNER_REVIEW",
        "calendar_type": "supervised_marketing_calendar",
        "offer_id": offer_id,
        "proposed_price_minor": proposed_price,
        "days": rows,
        "day_count": len(rows),
        "task_count": len(rows),
        "publication_authorized": False,
        "auto_schedule_authorized": False,
        "customer_outreach_authorized": False,
        "note": (
            "Draft calendar for owner review. No auto-publish, email blast, "
            "or paid promotion is authorized by this module."
        ),
    }


def _priority_hint(code):
    mapping = {
        "HTTP_STATUS": 1,
        "NOINDEX": 1,
        "CROSS_HOST_CANONICAL": 1,
        "INVALID_CANONICAL": 2,
        "MISSING_TITLE": 2,
        "MISSING_DESCRIPTION": 2,
        "MISSING_VIEWPORT": 2,
        "REVIEW_PRIMARY_HEADING": 3,
        "IMAGE_ALT_ATTRIBUTE_MISSING": 3,
    }
    return mapping.get(code, 3)
