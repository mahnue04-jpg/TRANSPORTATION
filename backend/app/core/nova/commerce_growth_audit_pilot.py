"""Prepare a supervised website growth audit from supplied snapshots.

No fetching, search volume claims, publishing, payments or tenant authorization.
An authenticated service must establish customer consent and scope before use.
"""
from dataclasses import dataclass
from datetime import datetime, timedelta
from urllib.parse import urlsplit
from .commerce_growth_search import search_page_review
from .commerce_growth_seo_calendar import build_marketing_calendar

@dataclass(frozen=True)
class AuditPage:
    url: str
    status: int
    html: str
    observed_at: datetime

@dataclass(frozen=True)
class CustomerQuestion:
    question: str
    source_url: str

_FIXES = {
    "HTTP_STATUS": (1, "Check page availability and intended HTTP response."),
    "NOINDEX": (1, "Confirm whether excluding this page from indexing is intentional."),
    "CROSS_HOST_CANONICAL": (1, "Review canonical target against the intended preferred URL."),
    "INVALID_CANONICAL": (2, "Review whether a valid canonical URL is needed."),
    "MISSING_TITLE": (2, "Write a unique descriptive title."),
    "MISSING_DESCRIPTION": (2, "Write a useful page-specific description."),
    "MISSING_VIEWPORT": (2, "Check responsive layout and viewport configuration."),
    "REVIEW_PRIMARY_HEADING": (3, "Review the primary page heading and document structure."),
    "IMAGE_ALT_ATTRIBUTE_MISSING": (3, "Review images for appropriate alternative text."),
}

def _url(value):
    if not isinstance(value, str) or not 1 <= len(value) <= 2048:
        raise ValueError("Invalid URL")
    if any(c.isspace() or ord(c) < 32 or c == "\\" for c in value):
        raise ValueError("Invalid URL characters")
    p = urlsplit(value)
    if (p.scheme != "https" or not p.hostname or p.username or p.password
            or p.port not in (None, 443) or p.query or p.fragment):
        raise ValueError("Clean HTTPS URL required")
    return p

def prepare_growth_audit(*, site_url, pages, questions, now, consent_recorded,
                         offer_id="growth_website_audit_49"):
    if consent_recorded is not True:
        raise ValueError("Recorded customer consent required")
    if not isinstance(now, datetime) or now.utcoffset() is None:
        raise ValueError("Aware clock required")
    root = _url(site_url)
    if root.path not in ("", "/"):
        raise ValueError("Site root required")
    if not isinstance(pages, (tuple, list)) or not 1 <= len(pages) <= 10:
        raise ValueError("One to ten snapshots required")
    if not isinstance(questions, (tuple, list)) or not 3 <= len(questions) <= 30:
        raise ValueError("Three to thirty customer questions required")
    seen = set()
    reports = []
    fixes = []
    total = 0
    for page in pages:
        if not isinstance(page, AuditPage):
            raise ValueError("Invalid page")
        parsed = _url(page.url)
        if parsed.hostname != root.hostname:
            raise ValueError("Page outside approved site")
        key = parsed.path or "/"
        if key in seen:
            raise ValueError("Duplicate page snapshot")
        seen.add(key)
        if type(page.status) is not int or not 100 <= page.status <= 599:
            raise ValueError("Invalid HTTP status")
        if not isinstance(page.html, str) or len(page.html) > 200_000:
            raise ValueError("Snapshot exceeds bounds")
        total += len(page.html)
        if total > 500_000:
            raise ValueError("Total snapshot size exceeds bounds")
        if (not isinstance(page.observed_at, datetime) or page.observed_at.utcoffset() is None
                or not now - timedelta(days=30) <= page.observed_at <= now):
            raise ValueError("Stale or future evidence")
        audit = search_page_review(page_url=page.url, status_code=page.status, html=page.html)
        codes = [c for c in audit["issues"] if c in _FIXES]
        reports.append({"page_url": page.url, "observed_at": page.observed_at.isoformat(),
                        "http_status": page.status, "issues": codes})
        for c in codes:
            priority, action = _FIXES[c]
            fixes.append({"priority": priority, "issue": c, "page_url": page.url,
                          "recommendation": action})
    unique = set()
    briefs = []
    for item in questions:
        if not isinstance(item, CustomerQuestion) or not isinstance(item.question, str):
            raise ValueError("Invalid question")
        question = " ".join(item.question.split())
        source = _url(item.source_url)
        if not 10 <= len(question) <= 250 or source.hostname != root.hostname:
            raise ValueError("Bounded question with in-scope evidence required")
        if (source.path or "/") not in seen:
            raise ValueError("Question evidence must refer to a supplied snapshot")
        key = question.casefold()
        if key in unique:
            raise ValueError("Duplicate question")
        unique.add(key)
        if len(briefs) < 3:
            briefs.append({"topic": question, "evidence_url": item.source_url,
                           "outline": ["Answer the question", "Explain practical options",
                                       "Add verified business-specific examples", "Review next steps"],
                           "status": "DRAFT_REQUIRES_REVIEW"})
    fixes.sort(key=lambda f: (f["priority"], f["page_url"], f["issue"]))
    calendar_package = build_marketing_calendar(
        offer_id=offer_id, article_briefs=briefs
    )
    calendar = [
        {"day": row["day"], "task": row["task"]} for row in calendar_package["days"]
    ]
    return {"status": "OWNER_REVIEW", "site_url": site_url, "source_mode": "supplied_unverified",
            "offer_id": offer_id, "pages": reports, "prioritized_fixes": fixes,
            "article_briefs": briefs, "calendar": calendar,
            "marketing_calendar": calendar_package,
            "consent_independently_verified": False,
            "source_authentication_performed": False, "search_demand_verified": False,
            "ranking_verified": False, "revenue_verified": False,
            "publication_authorized": False, "external_action_authorized": False,
            "spending_authorized": False}
