"""Nova Growth → enterprise dashboard service-to-service auth."""

from __future__ import annotations

import pytest
from fastapi import HTTPException
from starlette.requests import Request

from app.auth import ROLE_ANALYTICS_READONLY
from app.core.nova.growth_enterprise_ops_report import (
    clear_ops_reports_for_tests,
    get_ops_report,
    store_ops_report,
)
from app.core.nova.growth_enterprise_s2s import (
    SERVICE_HEADER,
    expected_nova_growth_service_token,
    normalize_service_token,
    try_nova_growth_service_user,
)


def _request(headers: dict[str, str]) -> Request:
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "https",
        "path": "/api/enterprise/dashboard",
        "raw_path": b"/api/enterprise/dashboard",
        "query_string": b"",
        "headers": [(k.lower().encode(), v.encode()) for k, v in headers.items()],
        "client": ("127.0.0.1", 12345),
        "server": ("test", 443),
    }
    return Request(scope)


def test_normalize_strips_quotes_and_bom():
    assert normalize_service_token('  "abc-token"  ') == "abc-token"
    assert normalize_service_token("\ufeffabc-token") == "abc-token"
    assert normalize_service_token("abc\ntoken") == ""


def test_service_token_absent_returns_none(monkeypatch):
    monkeypatch.delenv("NOVA_GROWTH_ENTERPRISE_SERVICE_TOKEN", raising=False)
    monkeypatch.delenv("NOVA_ENTERPRISE_SERVICE_TOKEN", raising=False)
    assert expected_nova_growth_service_token() == ""
    assert try_nova_growth_service_user(_request({})) is None


def test_service_token_match_returns_readonly_context(monkeypatch):
    monkeypatch.setenv("NOVA_GROWTH_ENTERPRISE_SERVICE_TOKEN", "s2s-test-token-abcdef")
    monkeypatch.setenv("NOVA_GROWTH_ENTERPRISE_ORG_ID", "org-test-1")
    user = try_nova_growth_service_user(
        _request({SERVICE_HEADER: "s2s-test-token-abcdef"}),
    )
    assert user is not None
    assert user.role == ROLE_ANALYTICS_READONLY
    assert user.organization_id == "org-test-1"
    assert user.user_id.startswith("svc:")


def test_service_token_quoted_env_still_matches(monkeypatch):
    monkeypatch.setenv("NOVA_GROWTH_ENTERPRISE_SERVICE_TOKEN", '"s2s-test-token-abcdef"')
    monkeypatch.setenv("NOVA_GROWTH_ENTERPRISE_ORG_ID", "org-test-1")
    user = try_nova_growth_service_user(
        _request({SERVICE_HEADER: "s2s-test-token-abcdef"}),
    )
    assert user is not None


def test_service_token_mismatch_raises_structured_detail(monkeypatch):
    monkeypatch.setenv("NOVA_GROWTH_ENTERPRISE_SERVICE_TOKEN", "s2s-test-token-abcdef")
    monkeypatch.setenv("NOVA_GROWTH_ENTERPRISE_ORG_ID", "org-test-1")
    with pytest.raises(HTTPException) as exc:
        try_nova_growth_service_user(_request({SERVICE_HEADER: "wrong-token-zzzzzzzz"}))
    assert exc.value.status_code == 401
    detail = exc.value.detail
    assert isinstance(detail, dict)
    assert detail["code"] == "service_token_mismatch"
    assert detail["fingerprint_match"] is False
    assert "owner_action_required" in detail


def test_ops_report_store_and_read_sanitizes_secrets():
    clear_ops_reports_for_tests()
    stored = store_ops_report(
        "org-test-1",
        {
            "genuine_prospects": 5,
            "followups_queued": 2,
            "service_token": "should-never-persist",
            "api_key": "nope",
        },
    )
    assert stored["organization_id"] == "org-test-1"
    assert "service_token" not in stored["report"]
    assert "api_key" not in stored["report"]
    assert stored["report"]["genuine_prospects"] == 5
    loaded = get_ops_report("org-test-1")
    assert loaded is not None
    assert loaded["report"]["followups_queued"] == 2
    clear_ops_reports_for_tests()
