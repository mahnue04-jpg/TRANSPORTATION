from datetime import datetime, timedelta, timezone
from dataclasses import replace
import json
import pytest
from app.core.nova.commerce_growth_audit_pilot import AuditPage, CustomerQuestion, prepare_growth_audit

NOW = datetime(2026, 12, 5, tzinfo=timezone.utc)
SITE = "https://example.org"
PAGE = AuditPage(SITE + "/", 200, '<html><head><meta name="robots" content="noindex"></head><body><img src="x"><h1>Services</h1></body></html>', NOW)
QUESTIONS = [CustomerQuestion(q, PAGE.url) for q in (
    "How do I request a quote?", "What services are available?", "How long does delivery take?")]

def run(**overrides):
    return prepare_growth_audit(**({"site_url": SITE, "pages": [PAGE], "questions": QUESTIONS,
                                    "now": NOW, "consent_recorded": True} | overrides))

def test_complete_serializable_draft():
    result = run()
    assert result["status"] == "OWNER_REVIEW"
    assert len(result["article_briefs"]) == 3
    assert result["calendar"][-1]["day"] == 30
    fixes = result["prioritized_fixes"]
    assert fixes[0]["issue"] == "NOINDEX"
    assert "MISSING_TITLE" in result["pages"][0]["issues"]
    assert "PURCHASE_LINK_NOT_OBSERVED" not in result["pages"][0]["issues"]
    assert all(result[key] is False for key in ("consent_independently_verified",
        "source_authentication_performed", "search_demand_verified", "ranking_verified",
        "revenue_verified", "publication_authorized", "external_action_authorized",
        "spending_authorized"))
    assert "<html>" not in json.dumps(result)

@pytest.mark.parametrize("overrides", [
    {"consent_recorded": False}, {"consent_recorded": 1}, {"site_url": "http://example.org"},
    {"site_url": "https://example.org/private"},
    {"pages": []}, {"pages": [PAGE, PAGE]},
    {"pages": [replace(PAGE, url="https://other.org/")]},
    {"pages": [replace(PAGE, url="https://example.org/?secret=1")]},
    {"pages": [replace(PAGE, url="https://example.org:444/")]},
    {"pages": [replace(PAGE, status=True)]},
    {"pages": [replace(PAGE, html="x"*200001)]},
    {"pages": [replace(PAGE, observed_at=NOW-timedelta(days=31))]},
    {"pages": [replace(PAGE, observed_at=NOW+timedelta(seconds=1))]},
    {"questions": QUESTIONS[:2]}, {"questions": QUESTIONS[:2]+[QUESTIONS[0]]},
    {"questions": QUESTIONS[:2]+[CustomerQuestion("What is the price?", SITE+"/not-observed")]},
    {"questions": QUESTIONS[:2]+[CustomerQuestion("What is the price?", "https://other.org/")]},
])
def test_reject_invalid_inputs(overrides):
    with pytest.raises(ValueError):
        run(**overrides)

def test_total_size_limit():
    pages = [replace(PAGE, url=SITE+"/"+str(i), html="x"*180000) for i in range(3)]
    with pytest.raises(ValueError, match="Total snapshot"):
        run(pages=pages)
