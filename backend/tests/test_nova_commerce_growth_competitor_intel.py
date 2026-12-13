from datetime import datetime, timedelta, timezone
from dataclasses import replace
import json
import pytest
from app.core.nova.commerce_growth_audit_pilot import AuditPage
from app.core.nova.commerce_growth_competitor_intel import CompetitorPage, prepare_competitor_intel

NOW = datetime(2026, 12, 5, tzinfo=timezone.utc)
SITE = "https://example.org"
CUSTOMER = AuditPage(
    SITE + "/",
    200,
    '<html><head><title>Example</title></head><body><h1>Home</h1><img src="x"></body></html>',
    NOW,
)
COMPETITOR = CompetitorPage(
    "Rival Co",
    "https://rival.example/",
    200,
    '<html><head><title>Rival</title><meta name="description" content="Services">'
    '<meta name="viewport" content="width=device-width"></head>'
    '<body><h1>Rival</h1><img alt="ok" src="y"></body></html>',
    NOW,
)


def run(**overrides):
    return prepare_competitor_intel(**({
        "site_url": SITE,
        "customer_pages": [CUSTOMER],
        "competitor_pages": [COMPETITOR],
        "now": NOW,
        "consent_recorded": True,
    } | overrides))


def test_competitor_draft_is_serializable():
    result = run()
    assert result["status"] == "OWNER_REVIEW"
    assert result["competitors"][0]["competitor_name"] == "Rival Co"
    assert "MISSING_DESCRIPTION" in result["competitors"][0]["customer_gaps_vs_competitor"]
    assert result["backlink_claims_authorized"] is False
    assert "<html>" not in json.dumps(result)


@pytest.mark.parametrize("overrides", [
    {"consent_recorded": False},
    {"competitor_pages": []},
    {"competitor_pages": [replace(COMPETITOR, url="https://example.org/other")]},
    {"competitor_pages": [replace(COMPETITOR, competitor_name="x")]},
    {"competitor_pages": [COMPETITOR, COMPETITOR]},
    {"competitor_pages": [replace(COMPETITOR, observed_at=NOW - timedelta(days=31))]},
])
def test_reject_invalid_competitor_inputs(overrides):
    with pytest.raises(ValueError):
        run(**overrides)
