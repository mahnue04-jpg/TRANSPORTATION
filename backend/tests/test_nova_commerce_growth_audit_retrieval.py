from datetime import datetime, timezone
import pytest
from app.core.nova.commerce_growth_fetch import audit_approved_page
from app.core.nova.commerce_growth_audit_retrieval import (
    fetch_growth_audit_pages,
    urls_from_intake,
)

NOW = datetime(2026, 12, 5, tzinfo=timezone.utc)
SITE = "https://example.org/"
HTML = '<html><head><title>Example</title></head><body><h1>Services</h1></body></html>'


def test_retrieval_disabled_by_default():
    result = fetch_growth_audit_pages(
        urls=(SITE,),
        allowlisted_host="example.org",
        now=NOW,
        enabled=False,
        fetcher=lambda _: pytest.fail("must not fetch"),
    )
    assert result["status"] == "DISABLED"
    assert result["network_access_performed"] is False


def test_retrieval_rejects_non_allowlisted_host():
    with pytest.raises(ValueError):
        urls_from_intake(site_url=SITE, page_paths=("/",), allowlisted_host="other.example")


def test_retrieval_injected_fixture():
    urls = urls_from_intake(site_url=SITE, page_paths=("/",), allowlisted_host="example.org")
    result = fetch_growth_audit_pages(
        urls=urls,
        allowlisted_host="example.org",
        now=NOW,
        enabled=True,
        fetcher=lambda _: (200, HTML),
    )
    assert result["status"] == "RETRIEVED"
    assert len(result["pages"]) == 1
    assert result["network_access_performed"] is False
    assert result["source_mode"] == "injected_fixture"


def test_amicor_fetch_module_still_disabled_by_default():
    assert audit_approved_page("https://getamicor.com/")["status"] == "DISABLED"