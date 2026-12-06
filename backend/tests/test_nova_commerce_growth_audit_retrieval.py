from datetime import datetime, timezone
import ipaddress
import pytest
from app.core.nova.commerce_growth_fetch import audit_approved_page
from app.core.nova.commerce_growth_audit_retrieval import (
    assert_public_hostname,
    evidence_provenance,
    fetch_growth_audit_pages,
    reset_rate_limits,
    resolve_public_addresses,
    robots_allows_path,
    urls_from_intake,
)

NOW = datetime(2026, 12, 5, tzinfo=timezone.utc)
SITE = "https://example.org/"
HTML = '<html><head><title>Example</title></head><body><h1>Services</h1></body></html>'


@pytest.fixture(autouse=True)
def _clear_rates():
    reset_rate_limits()
    yield
    reset_rate_limits()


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
        robots_text="User-agent: *\nAllow: /\n",
    )
    assert result["status"] == "RETRIEVED"
    assert len(result["pages"]) == 1
    assert result["network_access_performed"] is False
    assert result["source_mode"] == "injected_fixture"
    assert result["robots_checked"] is True
    assert len(result["provenance"]) == 1
    assert result["provenance"][0]["content_sha256"]
    assert result["provenance"][0]["independently_verified"] is False


def test_amicor_fetch_module_still_disabled_by_default():
    assert audit_approved_page("https://getamicor.com/")["status"] == "DISABLED"


@pytest.mark.parametrize(
    "host",
    [
        "127.0.0.1",
        "10.0.0.8",
        "192.168.1.1",
        "169.254.169.254",
        "localhost",
        "metadata.google.internal",
        "service.local",
        "::1",
        "0.0.0.0",
    ],
)
def test_malicious_hosts_rejected(host):
    with pytest.raises(ValueError):
        assert_public_hostname(host)


def test_dns_rejects_private_resolution():
    def resolver(host, port, type=None):  # noqa: A002
        assert host == "example.org"
        return [(None, None, None, None, ("10.1.2.3", port))]

    with pytest.raises(ValueError, match="private|non-public"):
        resolve_public_addresses("example.org", resolver=resolver)


def test_dns_accepts_public_resolution():
    def resolver(host, port, type=None):  # noqa: A002
        return [(None, None, None, None, ("93.184.216.34", port))]

    addrs = resolve_public_addresses("example.org", resolver=resolver)
    assert addrs == ("93.184.216.34",)
    assert not ipaddress.ip_address(addrs[0]).is_private


def test_robots_disallow_blocks_path():
    robots = "User-agent: *\nDisallow: /private\n"
    robots_allows_path(robots, "/")
    with pytest.raises(ValueError, match="disallowed"):
        robots_allows_path(robots, "/private/admin")


def test_retrieval_fails_closed_on_robots_disallow():
    urls = urls_from_intake(site_url=SITE, page_paths=("/secret",), allowlisted_host="example.org")
    result = fetch_growth_audit_pages(
        urls=urls,
        allowlisted_host="example.org",
        now=NOW,
        enabled=True,
        fetcher=lambda _: pytest.fail("must not fetch disallowed path"),
        robots_text="User-agent: *\nDisallow: /secret\n",
    )
    assert result["status"] == "FETCH_FAILED"
    assert result["pages"] == ()


def test_retrieval_rejects_redirect_status_from_fetcher():
    urls = urls_from_intake(site_url=SITE, page_paths=("/",), allowlisted_host="example.org")
    result = fetch_growth_audit_pages(
        urls=urls,
        allowlisted_host="example.org",
        now=NOW,
        enabled=True,
        fetcher=lambda _: (302, ""),
        robots_text="",
    )
    assert result["status"] == "FETCH_FAILED"


def test_rate_limit_blocks_burst():
    urls = urls_from_intake(site_url=SITE, page_paths=("/",), allowlisted_host="example.org")
    for _ in range(10):
        result = fetch_growth_audit_pages(
            urls=urls,
            allowlisted_host="example.org",
            now=NOW,
            enabled=True,
            fetcher=lambda _: (200, HTML),
            robots_text="",
            rate_limit=True,
        )
        assert result["status"] == "RETRIEVED"
    blocked = fetch_growth_audit_pages(
        urls=urls,
        allowlisted_host="example.org",
        now=NOW,
        enabled=True,
        fetcher=lambda _: (200, HTML),
        robots_text="",
        rate_limit=True,
    )
    assert blocked["status"] == "FETCH_FAILED"


def test_evidence_provenance_is_deterministic():
    first = evidence_provenance(
        url=SITE,
        html=HTML,
        status=200,
        observed_at=NOW,
        resolved_addresses=("93.184.216.34",),
        source_mode="injected_fixture",
        robots_checked=True,
    )
    second = evidence_provenance(
        url=SITE,
        html=HTML,
        status=200,
        observed_at=NOW,
        resolved_addresses=("93.184.216.34",),
        source_mode="injected_fixture",
        robots_checked=True,
    )
    assert first == second
    assert first["content_bytes"] == len(HTML.encode("utf-8"))
