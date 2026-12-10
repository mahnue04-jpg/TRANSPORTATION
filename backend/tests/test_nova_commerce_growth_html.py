import pytest
from app.core.nova.commerce_growth_html import inspect_html

def inspect(html, **overrides):
    args = dict(page_url="https://getamicor.com/", status_code=200, html=html,
                approved_purchase_urls=["https://getamicor.com/buy/"])
    args.update(overrides)
    return inspect_html(**args)

def test_complete_page():
    result = inspect('<title>AMICOR &amp; Nova</title><meta name="description" content="Services"><link rel="canonical" href="/"><a href="/buy/">Buy</a>')
    assert result["title"] == "AMICOR & Nova"
    assert result["issues"] == []
    assert result["approved_purchase_links_observed"] == ["https://getamicor.com/buy/"]
    assert not result["checkout_verified"]
    assert not result["network_access_performed"]

def test_missing_metadata():
    result = inspect("")
    assert set(result["issues"]) == {"MISSING_TITLE", "MISSING_DESCRIPTION", "INVALID_CANONICAL", "PURCHASE_LINK_NOT_OBSERVED"}

def test_noindex_and_cross_host():
    result = inspect('<meta name="robots" content="nofollow, NOINDEX"><link rel="canonical" href="https://other.example/">')
    assert "NOINDEX" in result["issues"]
    assert "CROSS_HOST_CANONICAL" in result["issues"]

def test_unapproved_link():
    result = inspect('<a href="https://other.example/buy/">Buy</a><a href="/buy/?extra=1">Buy</a>')
    assert not result["approved_purchase_links_observed"]

@pytest.mark.parametrize("overrides", [{"page_url":"http://getamicor.com/"},{"page_url":"https://user@getamicor.com/"},{"approved_purchase_urls":["javascript:alert(1)"]}])
def test_invalid_urls(overrides):
    with pytest.raises(ValueError):
        inspect("", **overrides)

def test_large_snapshot():
    with pytest.raises(ValueError):
        inspect("a" * 2_000_001)
