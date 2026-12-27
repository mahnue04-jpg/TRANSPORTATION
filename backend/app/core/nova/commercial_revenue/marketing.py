"""Marketing attribution, indexing readiness, and unpublished visibility drafts.

Does not publish, post, or contact customers.
"""

from __future__ import annotations

import os
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

from sqlalchemy.orm import Session

from app.core.nova.commercial_revenue.db_models import NovaCommercialAttribution
from app.core.nova.commercial_revenue.schema_ensure import ensure_nova_commercial_revenue_schema
from app.core.nova.commercial_revenue.service_catalog import commercial_service_catalog

ALLOWED_SOURCES = {
    "facebook",
    "instagram",
    "tiktok",
    "youtube",
    "pinterest",
    "twitter",
    "google",
    "linkedin",
    "email",
    "referral",
    "direct",
}
def website_root() -> Path:
    """Find the public website tree in repo, backend-sibling, or packaged layouts."""
    override = str(os.getenv("AMICOR_WEBSITE_ROOT") or "").strip()
    if override:
        return Path(override).resolve()
    here = Path(__file__).resolve()
    candidates: list[Path] = []
    for parent in here.parents:
        candidates.append(parent / "website")
    candidates.append(Path.cwd() / "website")
    candidates.append(Path.cwd().parent / "website")
    seen: set[Path] = set()
    for candidate in candidates:
        resolved = candidate.resolve()
        if resolved in seen:
            continue
        seen.add(resolved)
        if (resolved / "sitemap.xml").is_file() and (resolved / "robots.txt").is_file():
            return resolved
    return here.parents[min(5, len(here.parents) - 1)] / "website"


WEBSITE_ROOT = website_root()
COMMERCIAL_ROUTES = (
    "/commercial-services/",
    "/website-assessment/",
    "/spreadsheet-services/",
    "/workflow-assessment/",
)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _clean(value: str, limit: int) -> str:
    return re.sub(r"[^a-zA-Z0-9_.:/-]+", "", str(value or "").strip())[:limit]


def record_attribution(
    db: Session,
    organization_id: str,
    *,
    source: str = "",
    medium: str = "",
    campaign: str = "",
    referral: str = "",
    landing_path: str = "",
    offer_id: str = "",
    lead_recorded: bool = False,
) -> dict[str, Any]:
    ensure_nova_commercial_revenue_schema(db.get_bind())
    cleaned_source = _clean(source, 40).lower()
    if cleaned_source and cleaned_source not in ALLOWED_SOURCES:
        cleaned_source = ""
    row = NovaCommercialAttribution(
        id=f"cat_{uuid.uuid4().hex[:12]}",
        organization_id=organization_id,
        source=cleaned_source,
        medium=_clean(medium, 40).lower(),
        campaign=_clean(campaign, 80).lower(),
        referral=_clean(referral, 80).lower(),
        landing_path=_clean(landing_path, 240),
        offer_id=_clean(offer_id, 80),
        lead_recorded=bool(lead_recorded),
        created_at=_now(),
    )
    db.add(row)
    db.commit()
    return {
        "id": row.id,
        "source": row.source,
        "medium": row.medium,
        "campaign": row.campaign,
        "referral": row.referral,
        "landing_path": row.landing_path,
        "offer_id": row.offer_id,
        "lead_recorded": bool(row.lead_recorded),
        "outreach_sent": False,
    }


def marketing_performance(db: Session, organization_id: str) -> dict[str, Any]:
    ensure_nova_commercial_revenue_schema(db.get_bind())
    rows = (
        db.query(NovaCommercialAttribution)
        .filter(NovaCommercialAttribution.organization_id == organization_id)
        .all()
    )
    by_source: dict[str, dict[str, int]] = {}
    for row in rows:
        key = row.source or "unattributed"
        bucket = by_source.setdefault(key, {"visits": 0, "leads": 0})
        bucket["visits"] += 1
        if row.lead_recorded:
            bucket["leads"] += 1
    return {
        "organization_id": organization_id,
        "fabricated": False,
        "published": False,
        "visit_count": len(rows),
        "lead_count": sum(1 for row in rows if row.lead_recorded),
        "by_source": by_source,
        "referrals": sum(1 for row in rows if row.referral),
        "campaigns": sorted({row.campaign for row in rows if row.campaign}),
        "actual_revenue_claimed": False,
    }


def indexing_readiness() -> dict[str, Any]:
    site_root = website_root()
    sitemap_path = site_root / "sitemap.xml"
    robots_path = site_root / "robots.txt"
    issues: list[str] = []
    pages = []
    sitemap_locs: list[str] = []
    if not site_root.is_dir() or not sitemap_path.is_file() or not robots_path.is_file():
        issues.append("website_tree_missing")
    if not sitemap_path.is_file():
        issues.append("sitemap_missing")
    else:
        try:
            sitemap_root = ElementTree.parse(sitemap_path).getroot()
            sitemap_locs = [
                (node.text or "").strip()
                for node in sitemap_root.iter()
                if str(node.tag).endswith("loc")
            ]
        except ElementTree.ParseError:
            issues.append("sitemap_invalid_xml")
    robots = robots_path.read_text(encoding="utf-8") if robots_path.is_file() else ""
    if "Sitemap: https://getamicor.com/sitemap.xml" not in robots:
        issues.append("robots_sitemap_missing")
    for route in COMMERCIAL_ROUTES:
        loc = f"https://getamicor.com{route}"
        page = site_root / route.strip("/") / "index.html"
        html = page.read_text(encoding="utf-8") if page.is_file() else ""
        title = re.search(r"<title>(.*?)</title>", html, re.I | re.S)
        description = re.search(r'<meta name="description" content="([^"]+)"', html)
        canonical = f'rel="canonical" href="{loc}"' in html
        structured = "application/ld+json" in html
        indexed = 'content="index,follow"' in html
        page_ok = bool(html and title and description and canonical and structured and indexed and loc in sitemap_locs)
        if not page_ok:
            issues.append(f"page_not_ready:{route}")
        pages.append(
            {
                "route": route,
                "file_present": page.is_file(),
                "title": title.group(1).strip() if title else "",
                "description_present": bool(description),
                "canonical": canonical,
                "structured_data": structured,
                "index_follow": indexed,
                "in_sitemap": loc in sitemap_locs,
                "ready": page_ok,
            }
        )
    return {
        "fabricated": False,
        "published": False,
        "indexing_submitted": False,
        "robots_ok": "robots_sitemap_missing" not in issues,
        "sitemap_url_count": len(sitemap_locs),
        "website_root": str(site_root),
        "pages": pages,
        "issues": issues,
        "ready": not issues,
    }


def visibility_drafts() -> dict[str, Any]:
    catalog = commercial_service_catalog()
    proposed = catalog["proposed_offers"]
    social = [
        {
            "channel": "prepared_draft",
            "text": (
                f"AMICOR can prepare a {row['name'].lower()} for ${row['price_cents'] / 100:.0f}. "
                "Request a quote. LIVE checkout stays off until owner authorization."
            )
            if row["price_cents"]
            else "AMICOR prepares custom quotations after scope review. LIVE checkout stays off.",
            "published": False,
        }
        for row in proposed
    ]
    return {
        "published": False,
        "outreach_sent": False,
        "social_drafts": social,
        "openai_business_hub": {
            "prepared": True,
            "submitted": False,
            "products": [
                {
                    "name": row["name"],
                    "price_cents": row["price_cents"],
                    "deliverables": row["deliverables"],
                    "availability": "proposed_owner_gated",
                }
                for row in proposed
            ],
        },
        "google_business_visibility": {
            "eligible_to_prepare": True,
            "listing_updated": False,
            "requires_owner_login": True,
            "note": "No Google Business profile change is made from this branch.",
        },
        "testimonials_fabricated": False,
    }
