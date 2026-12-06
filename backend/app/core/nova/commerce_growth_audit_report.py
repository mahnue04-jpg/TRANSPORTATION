"""Export a supervised growth audit package for owner review.

Produces JSON-safe and Markdown drafts. Never publishes, emails, or bills.
"""
import json

from .commerce_growth_audit_pilot import CustomerQuestion, prepare_growth_audit
from .commerce_growth_competitor_intel import prepare_competitor_intel
from .commerce_growth_audit_retrieval import fetch_growth_audit_pages, urls_from_intake
from .commerce_growth_seo_calendar import build_seo_report
from .commerce_growth_service_offers import prepare_growth_service_offers


_FALSE_FLAGS = (
    "consent_independently_verified",
    "source_authentication_performed",
    "search_demand_verified",
    "ranking_verified",
    "revenue_verified",
    "publication_authorized",
    "external_action_authorized",
    "spending_authorized",
)


def _markdown_section(title, lines):
    body = "\n".join(f"- {line}" for line in lines) if lines else "- None recorded"
    return f"## {title}\n{body}\n"


def resolve_growth_audit_pages(
    *,
    site_url,
    page_paths,
    allowlisted_host,
    now,
    consent_recorded,
    supplied_pages=(),
    retrieval_enabled=False,
    fetcher=None,
):
    if consent_recorded is not True:
        raise ValueError("Recorded customer consent required")
    pages = tuple(supplied_pages)
    retrieval = {"status": "SKIPPED", "retrieval_performed": False, "network_access_performed": False}
    if retrieval_enabled:
        urls = urls_from_intake(
            site_url=site_url,
            page_paths=page_paths,
            allowlisted_host=allowlisted_host,
        )
        retrieval = fetch_growth_audit_pages(
            urls=urls,
            allowlisted_host=allowlisted_host,
            now=now,
            enabled=True,
            fetcher=fetcher,
        )
        if retrieval["status"] != "RETRIEVED":
            raise ValueError("Retrieval failed")
        pages = retrieval["pages"]
    if not pages:
        raise ValueError("Pages required")
    return pages, retrieval


def build_growth_audit_package(
    *,
    site_url,
    pages,
    questions,
    now,
    consent_recorded,
    competitor_pages=(),
    offer_costs=None,
    page_paths=(),
    allowlisted_host=None,
    retrieval_enabled=False,
    fetcher=None,
    offer_id="growth_website_audit_49",
):
    retrieval_meta = {"status": "SKIPPED", "retrieval_performed": False, "network_access_performed": False}

    def _public_retrieval(meta):
        return {
            k: v
            for k, v in meta.items()
            if k != "pages"
        }

    if retrieval_enabled:
        if not allowlisted_host:
            raise ValueError("Allowlisted host required for retrieval")
        if not page_paths:
            raise ValueError("Page paths required for retrieval")
        pages, retrieval_meta = resolve_growth_audit_pages(
            site_url=site_url,
            page_paths=page_paths,
            allowlisted_host=allowlisted_host,
            now=now,
            consent_recorded=consent_recorded,
            retrieval_enabled=True,
            fetcher=fetcher,
        )
    audit = prepare_growth_audit(
        site_url=site_url,
        pages=pages,
        questions=questions,
        now=now,
        consent_recorded=consent_recorded,
        offer_id=offer_id,
    )
    seo_report = build_seo_report(
        site_url=site_url,
        pages=audit["pages"],
        prioritized_fixes=audit["prioritized_fixes"],
    )
    competitor = None
    if competitor_pages:
        competitor = prepare_competitor_intel(
            site_url=site_url,
            customer_pages=pages,
            competitor_pages=competitor_pages,
            now=now,
            consent_recorded=consent_recorded,
        )
    offers = prepare_growth_service_offers(costs=offer_costs) if offer_costs is not None else None

    package = {
        "status": "OWNER_REVIEW",
        "package_type": "supervised_growth_audit_export",
        "site_url": site_url,
        "offer_id": offer_id,
        "retrieval": _public_retrieval(retrieval_meta),
        "audit": audit,
        "seo_report": seo_report,
        "competitor_intelligence": competitor,
        "service_offers": offers,
        "export_formats": ["json", "markdown"],
        "publication_authorized": False,
        "customer_delivery_authorized": False,
        "billing_authorized": False,
        "note": (
            "Exportable owner-review draft only. Do not auto-publish customer "
            "content or activate proposed prices without explicit approval."
        ),
    }
    for key in _FALSE_FLAGS:
        package[key] = False

    md_lines = [
        f"# Supervised website growth audit — {site_url}",
        "",
        f"Status: {package['status']}",
        "Source mode: supplied_unverified (not independently authenticated).",
        "",
        _markdown_section(
            "SEO summary (unverified)",
            [
                f"Pages reviewed: {seo_report['pages_reviewed']}",
                f"Pages with issues: {seo_report['pages_with_issues']}",
                *(
                    f"{row['issue']} on {row['page_count']} page(s)"
                    for row in seo_report["top_issues"][:8]
                ),
            ],
        ),
        _markdown_section(
            "Prioritized fixes",
            [
                f"P{item['priority']} {item['issue']} on {item['page_url']}: {item['recommendation']}"
                for item in audit["prioritized_fixes"]
            ],
        ),
        _markdown_section(
            "Article briefs (draft)",
            [
                f"{brief['topic']} ({brief['status']}) — evidence {brief['evidence_url']}"
                for brief in audit["article_briefs"]
            ],
        ),
        _markdown_section(
            "30-day calendar",
            [f"Day {row['day']}: {row['task']}" for row in audit["calendar"]],
        ),
    ]
    if competitor is not None:
        md_lines.append(
            _markdown_section(
                "Competitor intelligence (draft)",
                [
                    (
                        f"{row['competitor_name']} @ {row['page_url']}: "
                        f"gaps={','.join(row['customer_gaps_vs_competitor']) or 'none'}; "
                        f"advantages={','.join(row['customer_advantages_vs_competitor']) or 'none'}"
                    )
                    for row in competitor["competitors"]
                ],
            )
        )
    if offers is not None:
        md_lines.append(
            _markdown_section(
                "Proposed service offers (not activated)",
                [
                    (
                        f"{offer['label']}: {offer['proposed_price_minor']} "
                        f"{offer['currency']} minor units — {offer['activation_status']}"
                    )
                    for offer in offers["offers"]
                ],
            )
        )
    markdown = "\n".join(md_lines).strip() + "\n"
    # Ensure the JSON export never embeds raw HTML snapshots.
    serialized = json.dumps(package, sort_keys=True)
    if "<html" in serialized.casefold() or "<body" in serialized.casefold():
        raise ValueError("Export must not include raw HTML")
    package["markdown_report"] = markdown
    package["json_report"] = serialized
    return package
