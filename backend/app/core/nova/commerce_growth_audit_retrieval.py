"""Bounded HTTPS retrieval for consent-allowlisted growth-audit pages.

Default disabled. Single-page fetches only; no crawl. Injectable fetcher for tests.
"""
from datetime import datetime, timedelta
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import ProxyHandler, Request, build_opener

from .commerce_growth_audit_pilot import AuditPage

_PER_PAGE_MAX = 200_000
_TOTAL_MAX = 500_000
_MAX_PAGES = 10


class _NoRedirect:
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _bounded_https_fetch(url):
    opener = build_opener(ProxyHandler({}), _NoRedirect())
    request = Request(
        url,
        headers={
            "User-Agent": "AMICOR-Nova-Growth-Audit/1.0",
            "Accept": "text/html",
            "Accept-Encoding": "identity",
        },
        method="GET",
    )
    try:
        with opener.open(request, timeout=10) as response:
            if response.geturl() != url:
                raise ValueError("Unexpected response URL")
            if response.headers.get_content_type() != "text/html":
                raise ValueError("Expected HTML")
            if response.headers.get("Content-Encoding", "identity").lower() != "identity":
                raise ValueError("Unexpected content encoding")
            raw = response.read(_PER_PAGE_MAX + 1)
            if len(raw) > _PER_PAGE_MAX:
                raise ValueError("Response too large")
            return response.status, raw.decode("utf-8", errors="replace")
    except HTTPError as exc:
        return exc.code, ""


def _clean_url(value, *, allowlisted_host):
    if not isinstance(value, str) or not 1 <= len(value) <= 2048:
        raise ValueError("Invalid URL")
    if any(c.isspace() or ord(c) < 32 or c == "\\" for c in value):
        raise ValueError("Invalid URL characters")
    parsed = urlsplit(value)
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.port not in (None, 443)
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("Clean HTTPS URL required")
    if parsed.hostname.casefold() != allowlisted_host.casefold():
        raise ValueError("Host not allowlisted by consent")
    return value


def urls_from_intake(*, site_url, page_paths, allowlisted_host):
    root = _clean_url(site_url, allowlisted_host=allowlisted_host)
    parsed_root = urlsplit(root)
    if parsed_root.path not in ("", "/"):
        raise ValueError("Site root required")
    root = root.rstrip("/") + "/"
    if not isinstance(page_paths, (tuple, list)) or not 1 <= len(page_paths) <= _MAX_PAGES:
        raise ValueError("One to ten page paths required")
    urls = []
    seen = set()
    for path in page_paths:
        if not isinstance(path, str) or not path.startswith("/"):
            raise ValueError("Invalid page path")
        full = root if path == "/" else root.rstrip("/") + path
        _clean_url(full, allowlisted_host=allowlisted_host)
        key = urlsplit(full).path or "/"
        if key in seen:
            raise ValueError("Duplicate page path")
        seen.add(key)
        urls.append(full)
    return tuple(urls)


def fetch_growth_audit_pages(
    *,
    urls,
    allowlisted_host,
    now,
    enabled=False,
    fetcher=None,
):
    if not enabled:
        return {
            "status": "DISABLED",
            "pages": (),
            "network_access_performed": False,
            "retrieval_performed": False,
        }
    if not isinstance(now, datetime) or now.utcoffset() is None:
        raise ValueError("Aware clock required")
    if not isinstance(urls, (tuple, list)) or not 1 <= len(urls) <= _MAX_PAGES:
        raise ValueError("One to ten URLs required")
    pages = []
    total = 0
    network = fetcher is None
    for url in urls:
        _clean_url(url, allowlisted_host=allowlisted_host)
        try:
            status, html = (fetcher or _bounded_https_fetch)(url)
        except (OSError, ValueError, TypeError):
            return {
                "status": "FETCH_FAILED",
                "pages": (),
                "network_access_performed": network,
                "retrieval_performed": True,
            }
        if type(status) is not int or not 100 <= status <= 599:
            return {
                "status": "FETCH_FAILED",
                "pages": (),
                "network_access_performed": network,
                "retrieval_performed": True,
            }
        if not isinstance(html, str) or len(html) > _PER_PAGE_MAX:
            return {
                "status": "FETCH_FAILED",
                "pages": (),
                "network_access_performed": network,
                "retrieval_performed": True,
            }
        total += len(html)
        if total > _TOTAL_MAX:
            return {
                "status": "FETCH_FAILED",
                "pages": (),
                "network_access_performed": network,
                "retrieval_performed": True,
            }
        pages.append(
            AuditPage(
                url=url,
                status=status,
                html=html,
                observed_at=now,
            )
        )
    stale = [p for p in pages if not now - timedelta(days=30) <= p.observed_at <= now]
    if stale:
        return {
            "status": "FETCH_FAILED",
            "pages": (),
            "network_access_performed": network,
            "retrieval_performed": True,
        }
    return {
        "status": "RETRIEVED",
        "pages": tuple(pages),
        "network_access_performed": network,
        "retrieval_performed": True,
        "source_mode": "injected_fixture" if fetcher is not None else "public_fetch",
    }