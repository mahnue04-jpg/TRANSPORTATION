"""Export a supervised growth audit package for owner review.

Produces JSON-safe and Markdown drafts. Never publishes, emails, or bills.
"""
import json

from .commerce_growth_audit_pilot import prepare_growth_audit
from .commerce_growth_competitor_intel import prepare_competitor_intel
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


def build_growth_audit_package(
    *,
    site_url,
    pages,
    questions,
    now,
    consent_recorded,
    competitor_pages=(),
    offer_costs=None,
):
    audit = prepare_growth_audit(
        site_url=site_url,
        pages=pages,
        questions=questions,
        now=now,
        consent_recorded=consent_recorded,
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
        "audit": audit,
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
