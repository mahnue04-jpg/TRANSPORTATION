"""Bounded read-only fetch of explicitly approved public AMICOR pages."""
from urllib.request import Request, build_opener, HTTPRedirectHandler, ProxyHandler
from urllib.error import HTTPError
from .commerce_growth_html import inspect_html

APPROVED_PAGES = frozenset({"https://getamicor.com/", "https://getamicor.com/nova-growth/"})
MAX_BYTES = 1_000_000

class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

def _fetch(url):
    opener = build_opener(ProxyHandler({}), _NoRedirect())
    request = Request(url, headers={"User-Agent": "AMICOR-Nova-Website-Audit/1.0", "Accept": "text/html", "Accept-Encoding": "identity"}, method="GET")
    with opener.open(request, timeout=10) as response:
        if response.geturl() != url:
            raise ValueError("Unexpected response URL")
        if response.headers.get_content_type() != "text/html":
            raise ValueError("Expected HTML")
        if response.headers.get("Content-Encoding", "identity").lower() != "identity":
            raise ValueError("Unexpected content encoding")
        raw = response.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise ValueError("Response too large")
        return response.status, raw.decode("utf-8", errors="replace")

def audit_approved_page(url, approved_purchase_urls=(), *, enabled=False, fetcher=None):
    if url not in APPROVED_PAGES:
        raise ValueError("Page not approved")
    if not enabled:
        return {"page_url": url, "status": "DISABLED", "network_access_performed": False}
    try:
        status, html = (fetcher or _fetch)(url)
        if not 200 <= status < 300:
            return {"page_url": url, "status": "HTTP_ERROR", "http_status": status, "network_access_performed": fetcher is None}
        result = inspect_html(page_url=url, status_code=status, html=html, approved_purchase_urls=approved_purchase_urls)
    except HTTPError as exc:
        return {"page_url": url, "status": "HTTP_ERROR", "http_status": exc.code, "network_access_performed": fetcher is None}
    except (OSError, ValueError):
        return {"page_url": url, "status": "FETCH_OR_PARSE_FAILED", "network_access_performed": fetcher is None}
    result.update(status="OBSERVED", network_access_performed=fetcher is None, source_mode="public_fetch" if fetcher is None else "injected_fixture")
    return result
