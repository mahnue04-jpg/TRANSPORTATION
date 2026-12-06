"""Compare a customer site against supplied competitor page snapshots.

No network fetching, ranking claims, backlinks, or publication. Callers must
authenticate consent and verify evidence before relying on the draft.
"""
from dataclasses import dataclass
from datetime import datetime, timedelta
from urllib.parse import urlsplit

from .commerce_growth_search import search_page_review


@dataclass(frozen=True)
class CompetitorPage:
    competitor_name: str
    url: str
    status: int
    html: str
    observed_at: datetime


def _clean_https(value: str):
    if not isinstance(value, str) or not 1 <= len(value) <= 2048:
        raise ValueError("Invalid URL")
    if any(c.isspace() or ord(c) < 32 or c == "\\" for c in value):
        raise ValueError("Invalid URL characters")
    parsed = urlsplit(value)
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username
            or parsed.password or parsed.port not in (None, 443)
            or parsed.query or parsed.fragment):
        raise ValueError("Clean HTTPS URL required")
    return parsed


def prepare_competitor_intel(*, site_url, customer_pages, competitor_pages, now, consent_recorded):
    if consent_recorded is not True:
        raise ValueError("Recorded customer consent required")
    if not isinstance(now, datetime) or now.utcoffset() is None:
        raise ValueError("Aware clock required")
    root = _clean_https(site_url)
    if root.path not in ("", "/"):
        raise ValueError("Site root required")
    if not isinstance(customer_pages, (tuple, list)) or not 1 <= len(customer_pages) <= 10:
        raise ValueError("One to ten customer snapshots required")
    if not isinstance(competitor_pages, (tuple, list)) or not 1 <= len(competitor_pages) <= 10:
        raise ValueError("One to ten competitor snapshots required")

    customer_issues = set()
    customer_reports = []
    total = 0
    seen_customer = set()
    for page in customer_pages:
        parsed = _clean_https(page.url)
        if parsed.hostname != root.hostname:
            raise ValueError("Customer page outside approved site")
        key = parsed.path or "/"
        if key in seen_customer:
            raise ValueError("Duplicate customer page")
        seen_customer.add(key)
        if type(page.status) is not int or not 100 <= page.status <= 599:
            raise ValueError("Invalid HTTP status")
        if not isinstance(page.html, str) or len(page.html) > 200_000:
            raise ValueError("Snapshot exceeds bounds")
        total += len(page.html)
        if total > 700_000:
            raise ValueError("Total snapshot size exceeds bounds")
        if (not isinstance(page.observed_at, datetime) or page.observed_at.utcoffset() is None
                or not now - timedelta(days=30) <= page.observed_at <= now):
            raise ValueError("Stale or future evidence")
        review = search_page_review(page_url=page.url, status_code=page.status, html=page.html)
        customer_issues.update(review["issues"])
        customer_reports.append({
            "page_url": page.url,
            "http_status": page.status,
            "issues": list(review["issues"]),
            "observed_at": page.observed_at.isoformat(),
        })

    competitors = []
    seen_competitors = set()
    for page in competitor_pages:
        if not isinstance(page, CompetitorPage):
            raise ValueError("Invalid competitor page")
        name = " ".join(str(page.competitor_name).split())
        if not 2 <= len(name) <= 80:
            raise ValueError("Competitor name out of bounds")
        parsed = _clean_https(page.url)
        if parsed.hostname == root.hostname:
            raise ValueError("Competitor host must differ from customer site")
        key = (name.casefold(), parsed.hostname, parsed.path or "/")
        if key in seen_competitors:
            raise ValueError("Duplicate competitor page")
        seen_competitors.add(key)
        if type(page.status) is not int or not 100 <= page.status <= 599:
            raise ValueError("Invalid HTTP status")
        if not isinstance(page.html, str) or len(page.html) > 200_000:
            raise ValueError("Snapshot exceeds bounds")
        total += len(page.html)
        if total > 700_000:
            raise ValueError("Total snapshot size exceeds bounds")
        if (not isinstance(page.observed_at, datetime) or page.observed_at.utcoffset() is None
                or not now - timedelta(days=30) <= page.observed_at <= now):
            raise ValueError("Stale or future evidence")
        review = search_page_review(page_url=page.url, status_code=page.status, html=page.html)
        gaps = sorted(customer_issues - set(review["issues"]))
        advantages = sorted(set(review["issues"]) - customer_issues)
        competitors.append({
            "competitor_name": name,
            "page_url": page.url,
            "http_status": page.status,
            "observed_at": page.observed_at.isoformat(),
            "issues": list(review["issues"]),
            "customer_gaps_vs_competitor": gaps,
            "customer_advantages_vs_competitor": advantages,
            "comparison_status": "DRAFT_REQUIRES_REVIEW",
        })

    return {
        "status": "OWNER_REVIEW",
        "site_url": site_url,
        "source_mode": "supplied_unverified",
        "customer_pages": customer_reports,
        "competitors": competitors,
        "consent_independently_verified": False,
        "source_authentication_performed": False,
        "ranking_verified": False,
        "backlink_claims_authorized": False,
        "publication_authorized": False,
        "external_action_authorized": False,
        "spending_authorized": False,
    }
