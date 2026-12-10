import pytest
from urllib.error import HTTPError
from app.core.nova.commerce_growth_fetch import audit_approved_page, _NoRedirect

URL = "https://getamicor.com/"

def test_disabled_never_calls_fetcher():
    def forbidden(url):
        pytest.fail("Disabled adapter attempted retrieval")
    assert audit_approved_page(URL, fetcher=forbidden)["status"] == "DISABLED"

@pytest.mark.parametrize("url", ["http://getamicor.com/", "https://getamicor.com.evil.example/", "https://getamicor.com/private/", "https://getamicor.com/?x=1", "https://getamicor.com@other.example/"])
def test_nonapproved_page_refused(url):
    with pytest.raises(ValueError):
        audit_approved_page(url, enabled=True, fetcher=lambda _: pytest.fail("Unexpected fetch"))

def test_fixture_audit():
    result = audit_approved_page(URL, enabled=True, fetcher=lambda _: (200, "<title>AMICOR</title>"))
    assert result["status"] == "OBSERVED"
    assert result["title"] == "AMICOR"
    assert result["source_mode"] == "injected_fixture"
    assert not result["network_access_performed"]
    assert not result["checkout_verified"]

def test_http_failure():
    assert audit_approved_page(URL, enabled=True, fetcher=lambda _: (503, ""))["status"] == "HTTP_ERROR"

def test_redirect_refused():
    assert _NoRedirect().redirect_request(None, None, 302, "", {}, "https://other.example/") is None

def test_network_failure():
    def fail(url):
        raise OSError("Unavailable")
    assert audit_approved_page(URL, enabled=True, fetcher=fail)["status"] == "FETCH_OR_PARSE_FAILED"

def test_redirect_http_error():
    def fail(url):
        raise HTTPError(url, 302, "Redirect", {}, None)
    result = audit_approved_page(URL, enabled=True, fetcher=fail)
    assert result["http_status"] == 302
    assert result["status"] == "HTTP_ERROR"
