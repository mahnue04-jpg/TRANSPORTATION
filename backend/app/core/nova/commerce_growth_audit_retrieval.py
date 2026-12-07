"""Bounded HTTPS retrieval for consent-allowlisted growth-audit pages.

Default disabled. Single-page fetches only; no crawl. Injectable fetcher for tests.

SSRF controls: HTTPS-only, consent host allowlist, no redirects, no proxies,
literal and resolved private/loopback/link-local/metadata address rejection,
robots.txt path checks, per-host rate limits, and evidence provenance hashes.
"""
from __future__ import annotations

import hashlib
import ipaddress
import socket
import time
from datetime import datetime, timedelta
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import ProxyHandler, Request, build_opener

from .commerce_growth_audit_pilot import AuditPage

_PER_PAGE_MAX = 200_000
_TOTAL_MAX = 500_000
_MAX_PAGES = 10
_ROBOTS_MAX = 64_000
_RATE_LIMIT_PER_HOST = 10
_RATE_WINDOW_SECONDS = 60
_USER_AGENT = "AMICOR-Nova-Growth-Audit/1.0"
_BLOCKED_HOST_SUFFIXES = (".localhost", ".local", ".internal", ".intranet", ".corp")
_BLOCKED_HOSTS = frozenset(
    {
        "localhost",
        "metadata",
        "metadata.google.internal",
        "kubernetes",
        "kubernetes.default",
        "kubernetes.default.svc",
    }
)

# Process-local rate ledger keyed by host. Tests may clear via reset_rate_limits().
_RATE_EVENTS: dict[str, list[float]] = {}


class _NoRedirect:
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ARG002
        return None


def reset_rate_limits():
    """Test helper: clear in-process host rate ledger."""
    _RATE_EVENTS.clear()


def _is_blocked_ip(ip):
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return bool(
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
        or ip.is_global is False
    )


def _parse_ip(token):
    try:
        return ipaddress.ip_address(token)
    except ValueError:
        if token.isdigit():
            try:
                return ipaddress.IPv4Address(int(token))
            except (ValueError, OverflowError):
                return None
        return None


def assert_public_hostname(hostname):
    """Reject localhost, internal suffixes, and literal private/metadata IPs."""
    if not isinstance(hostname, str) or not hostname.strip():
        raise ValueError("Hostname required")
    host = hostname.strip().strip("[]").casefold().rstrip(".")
    if not host or host in _BLOCKED_HOSTS:
        raise ValueError("Host not allowed for public retrieval")
    if any(host.endswith(suffix) for suffix in _BLOCKED_HOST_SUFFIXES):
        raise ValueError("Host not allowed for public retrieval")
    if host.startswith("0x") or "0x" in host:
        raise ValueError("Hexadecimal host forms are not allowed")
    ip = _parse_ip(host)
    if ip is not None and _is_blocked_ip(ip):
        raise ValueError("Private or non-public address rejected")
    return host


def resolve_public_addresses(hostname, *, resolver=None):
    """Resolve hostname and require every address to be globally routable public."""
    host = assert_public_hostname(hostname)
    resolve = resolver or socket.getaddrinfo
    try:
        infos = resolve(host, 443, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise ValueError("DNS resolution failed") from exc
    if not infos:
        raise ValueError("DNS resolution returned no addresses")
    addresses = []
    seen = set()
    for info in infos:
        sockaddr = info[4]
        if not sockaddr:
            continue
        token = sockaddr[0]
        ip = _parse_ip(str(token))
        if ip is None:
            raise ValueError("Unresolved address form rejected")
        if _is_blocked_ip(ip):
            raise ValueError("Resolved private or non-public address rejected")
        text = str(ip)
        if text not in seen:
            seen.add(text)
            addresses.append(text)
    if not addresses:
        raise ValueError("DNS resolution returned no usable addresses")
    return tuple(addresses)


def _enforce_rate_limit(host, *, now_mono=None, limit=_RATE_LIMIT_PER_HOST, window=_RATE_WINDOW_SECONDS):
    clock = time.monotonic() if now_mono is None else float(now_mono)
    events = _RATE_EVENTS.setdefault(host, [])
    cutoff = clock - window
    events[:] = [stamp for stamp in events if stamp >= cutoff]
    if len(events) >= limit:
        raise ValueError("Host retrieval rate limit exceeded")
    events.append(clock)


def _bounded_https_fetch(url):
    opener = build_opener(ProxyHandler({}), _NoRedirect())
    request = Request(
        url,
        headers={
            "User-Agent": _USER_AGENT,
            "Accept": "text/html",
            "Accept-Encoding": "identity",
        },
        method="GET",
    )
    try:
        with opener.open(request, timeout=10) as response:
            if response.geturl() != url:
                raise ValueError("Redirect or unexpected response URL rejected")
            if response.headers.get_content_type() != "text/html":
                raise ValueError("Expected HTML")
            if response.headers.get("Content-Encoding", "identity").lower() != "identity":
                raise ValueError("Unexpected content encoding")
            raw = response.read(_PER_PAGE_MAX + 1)
            if len(raw) > _PER_PAGE_MAX:
                raise ValueError("Response too large")
            return response.status, raw.decode("utf-8", errors="replace")
    except HTTPError as exc:
        # Redirect status codes must never be followed.
        if exc.code in {301, 302, 303, 307, 308}:
            raise ValueError("HTTP redirect rejected") from exc
        return exc.code, ""


def _fetch_robots_text(site_root, *, fetcher=None):
    robots_url = site_root.rstrip("/") + "/robots.txt"
    opener_fetch = fetcher
    if opener_fetch is None:
        opener = build_opener(ProxyHandler({}), _NoRedirect())
        request = Request(
            robots_url,
            headers={
                "User-Agent": _USER_AGENT,
                "Accept": "text/plain,text/*,*/*",
                "Accept-Encoding": "identity",
            },
            method="GET",
        )

        def opener_fetch(url):  # noqa: ARG001 — signature matches injectable fetcher
            try:
                with opener.open(request, timeout=10) as response:
                    if response.geturl() != robots_url:
                        raise ValueError("robots.txt redirect rejected")
                    raw = response.read(_ROBOTS_MAX + 1)
                    if len(raw) > _ROBOTS_MAX:
                        raise ValueError("robots.txt too large")
                    return response.status, raw.decode("utf-8", errors="replace")
            except HTTPError as exc:
                if exc.code in {301, 302, 303, 307, 308}:
                    raise ValueError("robots.txt redirect rejected") from exc
                return exc.code, ""

    status, body = opener_fetch(robots_url)
    if type(status) is not int or not 100 <= status <= 599:
        raise ValueError("Invalid robots.txt response")
    if status == 404:
        return ""
    if not 200 <= status < 300:
        raise ValueError("robots.txt unavailable")
    if not isinstance(body, str) or len(body) > _ROBOTS_MAX:
        raise ValueError("Invalid robots.txt body")
    return body


def _robots_disallows(robots_text, *, user_agent=_USER_AGENT):
    """Parse Disallow rules for our UA and wildcard groups. Fail closed on Crawl-delay abuse."""
    ua = user_agent.casefold()
    groups = []
    current = {"agents": [], "disallow": [], "crawl_delay": None}
    for raw_line in robots_text.splitlines():
        line = raw_line.split("#", 1)[0].strip()
        if not line or ":" not in line:
            continue
        key, value = line.split(":", 1)
        key = key.strip().casefold()
        value = value.strip()
        if key == "user-agent":
            if current["agents"] and (current["disallow"] or current["crawl_delay"] is not None):
                groups.append(current)
                current = {"agents": [], "disallow": [], "crawl_delay": None}
            current["agents"].append(value.casefold())
        elif key == "disallow":
            current["disallow"].append(value)
        elif key == "crawl-delay":
            try:
                current["crawl_delay"] = float(value)
            except ValueError:
                current["crawl_delay"] = 86_400.0
    if current["agents"]:
        groups.append(current)

    matched = [g for g in groups if ua in g["agents"] or "*" in g["agents"]]
    if not matched:
        return frozenset(), None
    # Prefer the most specific matching group (exact UA over *).
    exact = [g for g in matched if ua in g["agents"]]
    chosen = exact[0] if exact else matched[0]
    return frozenset(p for p in chosen["disallow"] if p), chosen["crawl_delay"]


def robots_allows_path(robots_text, path, *, user_agent=_USER_AGENT):
    disallows, crawl_delay = _robots_disallows(robots_text, user_agent=user_agent)
    if crawl_delay is not None and crawl_delay > 5:
        raise ValueError("robots.txt crawl-delay too high for bounded audit")
    target = path or "/"
    for rule in disallows:
        if rule == "/":
            raise ValueError("robots.txt disallows all paths")
        if rule and target.startswith(rule):
            raise ValueError("Path disallowed by robots.txt")
    return True


def evidence_provenance(*, url, html, status, observed_at, resolved_addresses, source_mode, robots_checked):
    body = html.encode("utf-8")
    return {
        "url": url,
        "http_status": status,
        "observed_at": observed_at.isoformat(),
        "content_sha256": hashlib.sha256(body).hexdigest(),
        "content_bytes": len(body),
        "resolved_addresses": tuple(resolved_addresses),
        "source_mode": source_mode,
        "robots_checked": bool(robots_checked),
        "source_authentication_performed": False,
        "independently_verified": False,
    }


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
    host = assert_public_hostname(parsed.hostname)
    if host != allowlisted_host.casefold().rstrip("."):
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
    resolver=None,
    robots_fetcher=None,
    robots_text=None,
    check_robots=True,
    enforce_dns=True,
    rate_limit=None,
):
    if not enabled:
        return {
            "status": "DISABLED",
            "pages": (),
            "network_access_performed": False,
            "retrieval_performed": False,
            "provenance": (),
        }
    if not isinstance(now, datetime) or now.utcoffset() is None:
        raise ValueError("Aware clock required")
    if not isinstance(urls, (tuple, list)) or not 1 <= len(urls) <= _MAX_PAGES:
        raise ValueError("One to ten URLs required")

    host = assert_public_hostname(allowlisted_host)
    pages = []
    provenance = []
    total = 0
    network = fetcher is None
    source_mode = "injected_fixture" if fetcher is not None else "public_fetch"
    apply_rate_limit = network if rate_limit is None else bool(rate_limit)
    resolved = ()

    try:
        if enforce_dns:
            # Injected fixtures still validate hostname shape; DNS may be stubbed.
            if resolver is not None or fetcher is None:
                resolved = resolve_public_addresses(host, resolver=resolver)
            else:
                # Fixture path without resolver: still reject literal private hosts.
                assert_public_hostname(host)
                resolved = ()

        robots_body = ""
        if check_robots:
            if robots_text is not None:
                if not isinstance(robots_text, str) or len(robots_text) > _ROBOTS_MAX:
                    raise ValueError("Invalid robots.txt body")
                robots_body = robots_text
            elif robots_fetcher is not None:
                robots_body = _fetch_robots_text(f"https://{host}/", fetcher=robots_fetcher)
            elif fetcher is None:
                # Live network path: fetch same-site robots.txt before pages.
                robots_body = _fetch_robots_text(f"https://{host}/")
            else:
                # Injected fixture without robots fixture: empty rules (allow).
                robots_body = ""

        for url in urls:
            _clean_url(url, allowlisted_host=host)
            path = urlsplit(url).path or "/"
            if check_robots:
                robots_allows_path(robots_body, path)
            if apply_rate_limit:
                _enforce_rate_limit(host)
            status, html = (fetcher or _bounded_https_fetch)(url)
            if type(status) is not int or not 100 <= status <= 599:
                raise ValueError("Invalid HTTP status")
            if status in {301, 302, 303, 307, 308}:
                raise ValueError("HTTP redirect rejected")
            if not isinstance(html, str) or len(html) > _PER_PAGE_MAX:
                raise ValueError("Snapshot exceeds bounds")
            total += len(html)
            if total > _TOTAL_MAX:
                raise ValueError("Total snapshot size exceeds bounds")
            page = AuditPage(url=url, status=status, html=html, observed_at=now)
            pages.append(page)
            provenance.append(
                evidence_provenance(
                    url=url,
                    html=html,
                    status=status,
                    observed_at=now,
                    resolved_addresses=resolved,
                    source_mode=source_mode,
                    robots_checked=check_robots,
                )
            )
    except (OSError, ValueError, TypeError):
        return {
            "status": "FETCH_FAILED",
            "pages": (),
            "network_access_performed": network,
            "retrieval_performed": True,
            "provenance": (),
        }

    stale = [p for p in pages if not now - timedelta(days=30) <= p.observed_at <= now]
    if stale:
        return {
            "status": "FETCH_FAILED",
            "pages": (),
            "network_access_performed": network,
            "retrieval_performed": True,
            "provenance": (),
        }
    return {
        "status": "RETRIEVED",
        "pages": tuple(pages),
        "network_access_performed": network,
        "retrieval_performed": True,
        "source_mode": source_mode,
        "resolved_addresses": resolved,
        "robots_checked": bool(check_robots),
        "provenance": tuple(provenance),
    }
