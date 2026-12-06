from datetime import datetime, timezone
import json
import pytest
from app.core.nova.commerce_growth_audit_pilot import AuditPage, CustomerQuestion
from app.core.nova.commerce_growth_audit_report import build_growth_audit_package
from app.core.nova.commerce_growth_competitor_intel import CompetitorPage
from app.core.nova.commerce_growth_service_offers import OfferCostInputs

NOW = datetime(2026, 12, 5, tzinfo=timezone.utc)
SITE = "https://example.org"
PAGE = AuditPage(
    SITE + "/",
    200,
    '<html><head><meta name="robots" content="noindex"></head>'
    '<body><img src="x"><h1>Services</h1></body></html>',
    NOW,
)
QUESTIONS = [
    CustomerQuestion(q, PAGE.url)
    for q in (
        "How do I request a quote?",
        "What services are available?",
        "How long does delivery take?",
    )
]
COMPETITOR = CompetitorPage(
    "Rival Co",
    "https://rival.example/",
    200,
    '<html><head><title>Rival</title><meta name="description" content="Services">'
    '<meta name="viewport" content="width=device-width"></head>'
    '<body><h1>Rival</h1><img alt="ok" src="y"></body></html>',
    NOW,
)
COSTS = OfferCostInputs(
    currency="usd",
    direct_cost_minor=800,
    labor_cost_minor=1500,
    platform_fee_minor=200,
    refund_reserve_minor=100,
    marketing_cost_minor=0,
    approved_budget_remaining_minor=50_000,
    estimates_complete=True,
)


def test_exportable_owner_review_package():
    package = build_growth_audit_package(
        site_url=SITE,
        pages=[PAGE],
        questions=QUESTIONS,
        now=NOW,
        consent_recorded=True,
        competitor_pages=[COMPETITOR],
        offer_costs=COSTS,
    )
    assert package["status"] == "OWNER_REVIEW"
    assert package["publication_authorized"] is False
    assert package["billing_authorized"] is False
    assert "Prioritized fixes" in package["markdown_report"]
    assert "Proposed service offers" in package["markdown_report"]
    assert "Rival Co" in package["markdown_report"]
    assert package["service_offers"]["offers"][0]["price_live"] is False
    loaded = json.loads(package["json_report"])
    assert loaded["audit"]["calendar"][-1]["day"] == 30
    assert "<html>" not in package["json_report"].casefold()
    assert "<html>" not in package["markdown_report"].casefold()


def test_package_requires_consent():
    with pytest.raises(ValueError):
        build_growth_audit_package(
            site_url=SITE,
            pages=[PAGE],
            questions=QUESTIONS,
            now=NOW,
            consent_recorded=False,
        )


def test_package_can_build_from_consented_retrieval():
    package = build_growth_audit_package(
        site_url=SITE,
        pages=[],
        questions=QUESTIONS,
        now=NOW,
        consent_recorded=True,
        page_paths=("/",),
        allowlisted_host="example.org",
        retrieval_enabled=True,
        fetcher=lambda _: (200, PAGE.html),
    )
    assert package["retrieval"]["status"] == "RETRIEVED"
    assert package["audit"]["pages"][0]["page_url"] == SITE + "/"
