"""Nova Growth → enterprise dashboard service-to-service auth."""

from __future__ import annotations

import json

import pytest
from fastapi import HTTPException
from starlette.requests import Request

from app.auth import ROLE_ANALYTICS_READONLY
from app.core.nova.growth_enterprise_ops_report import (
    clear_ops_reports_for_tests,
    get_ops_report,
    store_ops_report,
    unattended_cron_blocked,
)
from app.core.nova.growth_enterprise_s2s import (
    SERVICE_HEADER,
    expected_nova_growth_service_token,
    normalize_service_token,
    service_auth_metadata,
    token_fingerprint,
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


def test_normalize_strips_quotes_bom_and_embedded_crlf():
    assert normalize_service_token('  "abc-token"  ') == "abc-token"
    assert normalize_service_token("\ufeffabc-token") == "abc-token"
    # Embedded CR/LF from secret managers must not wipe a configured token.
    assert normalize_service_token("abc\ntoken") == "abctoken"
    assert normalize_service_token("abc-token\r\n") == "abc-token"


def test_normalize_strips_curly_quotes_zwsp_and_mixed_wrappers():
    inner = "s2s-test-token-abcdef"
    assert normalize_service_token(f"\u201c{inner}\u201d") == inner
    assert normalize_service_token(f"\"{inner}'") == inner
    assert normalize_service_token(f"\u200b {inner} \u00a0") == inner
    assert token_fingerprint(f"\u201c{inner}\u201d") == token_fingerprint(inner)


def test_service_token_absent_returns_none(monkeypatch):
    monkeypatch.delenv("NOVA_GROWTH_ENTERPRISE_SERVICE_TOKEN", raising=False)
    monkeypatch.delenv("NOVA_ENTERPRISE_SERVICE_TOKEN", raising=False)
    monkeypatch.delenv("NOVA_GROWTH_ENTERPRISE_SERVICE_TOKEN_FILE", raising=False)
    monkeypatch.delenv("NOVA_ENTERPRISE_SERVICE_TOKEN_FILE", raising=False)
    assert expected_nova_growth_service_token() == ""
    assert try_nova_growth_service_user(_request({})) is None


def test_empty_env_falls_through_to_secret_file(monkeypatch, tmp_path):
    secret = tmp_path / "NOVA_GROWTH_ENTERPRISE_SERVICE_TOKEN"
    secret.write_text("file-s2s-token-abcdef\n", encoding="utf-8")
    monkeypatch.setenv("NOVA_GROWTH_ENTERPRISE_SERVICE_TOKEN", "   ")
    monkeypatch.setenv("NOVA_GROWTH_ENTERPRISE_SERVICE_TOKEN_FILE", str(secret))
    monkeypatch.setenv("NOVA_GROWTH_ENTERPRISE_ORG_ID", "org-test-1")
    assert expected_nova_growth_service_token() == "file-s2s-token-abcdef"
    meta = service_auth_metadata()
    assert meta["configured"] is True
    assert meta["expected_len"] > 0
    assert meta["token_source_kind"] == "token_file_env"
    assert meta["normalize_status"] == "ok"


def test_auth_metadata_reports_missing_without_secrets(monkeypatch):
    monkeypatch.delenv("NOVA_GROWTH_ENTERPRISE_SERVICE_TOKEN", raising=False)
    monkeypatch.delenv("NOVA_ENTERPRISE_SERVICE_TOKEN", raising=False)
    monkeypatch.delenv("NOVA_GROWTH_ENTERPRISE_SERVICE_TOKEN_FILE", raising=False)
    monkeypatch.delenv("NOVA_ENTERPRISE_SERVICE_TOKEN_FILE", raising=False)
    meta = service_auth_metadata()
    assert meta["configured"] is False
    assert meta["expected_len"] == 0
    assert meta["expected_token_fingerprint"] == ""
    assert meta["normalize_status"] == "missing"
    assert meta["org_scope"]["resolved"] is False
    dumped = json.dumps(meta)
    assert "file-s2s" not in dumped
    assert "abcdef" not in dumped


def test_auth_metadata_includes_fingerprint_not_secret(monkeypatch):
    monkeypatch.setenv("NOVA_GROWTH_ENTERPRISE_SERVICE_TOKEN", "s2s-test-token-abcdef")
    monkeypatch.setenv("NOVA_GROWTH_ENTERPRISE_ORG_ID", "org-test-1")
    meta = service_auth_metadata()
    assert meta["configured"] is True
    assert meta["expected_len"] == len("s2s-test-token-abcdef")
    assert meta["expected_token_fingerprint"] == token_fingerprint("s2s-test-token-abcdef")
    assert meta["expected_token_fingerprint"] != "s2s-test-token-abcdef"
    # Without db, nested org_scope cannot resolve AMICOR rows (env pin only).
    assert meta["org_scope"]["resolution_source"] in {"env", "none"}
    dumped = json.dumps(meta)
    assert "s2s-test-token-abcdef" not in dumped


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


def test_service_org_resolves_health_isf_amicor_default(monkeypatch):
    """Regression: must use HealthISFOrganization AMICOR-DEFAULT, not missing Organization model."""
    from types import SimpleNamespace

    from app.core.nova.growth_enterprise_s2s import _resolve_service_org_id_detailed

    monkeypatch.delenv("NOVA_GROWTH_ENTERPRISE_ORG_ID", raising=False)
    monkeypatch.delenv("DEFAULT_ORGANIZATION_ID", raising=False)

    amicor = SimpleNamespace(id="amicor-org-uuid-001", code="AMICOR-DEFAULT", is_active=True)

    class _Query:
        def __init__(self, rows):
            self._rows = rows

        def filter(self, *args, **kwargs):
            return self

        def order_by(self, *args, **kwargs):
            return self

        def all(self):
            return list(self._rows)

        def first(self):
            return self._rows[0] if self._rows else None

        def count(self):
            return len(self._rows)

    class _Session:
        def query(self, model):
            name = getattr(model, "__name__", "")
            assert name == "HealthISFOrganization"
            return _Query([amicor])

    org_id, source, code = _resolve_service_org_id_detailed(_Session())
    assert org_id == "amicor-org-uuid-001"
    assert source == "health_isf_amicor_code"
    assert code == "AMICOR-DEFAULT"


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


def test_ops_report_store_and_read_sanitizes_secrets(tmp_path, monkeypatch):
    monkeypatch.setenv("NOVA_GROWTH_OPS_REPORT_PATH", str(tmp_path / "reports.json"))
    clear_ops_reports_for_tests()
    stored = store_ops_report(
        "org-test-1",
        {
            "genuine_prospects": 5,
            "followups_queued": 2,
            "stripe_live_authorized": True,
            "automatic_outreach_authorized": False,
            "service_token": "should-never-persist",
            "api_key": "nope",
        },
    )
    assert stored["organization_id"] == "org-test-1"
    assert stored.get("durable") is True
    assert "service_token" not in stored["report"]
    assert "api_key" not in stored["report"]
    assert stored["report"]["genuine_prospects"] == 5
    assert stored["report"]["stripe_live_authorized"] is True
    loaded = get_ops_report("org-test-1")
    assert loaded is not None
    assert loaded["report"]["followups_queued"] == 2
    meta = service_auth_metadata()
    assert meta["stripe_live_authorized"] is False  # Enterprise never grants
    assert meta["enterprise_grants_growth_stripe_live"] is False
    assert meta["growth_ops_echo"]["ops_report_present"] is True
    assert meta["growth_ops_echo"]["stripe_live_authorized"] is True
    assert meta["growth_ops_echo"]["automatic_outreach_authorized"] is False
    clear_ops_reports_for_tests()


def test_unattended_cron_diagnostic_never_invents_or_overwrites_growth_operations(tmp_path, monkeypatch):
    monkeypatch.setenv("NOVA_GROWTH_OPS_REPORT_PATH", str(tmp_path / "reports.json"))
    clear_ops_reports_for_tests()
    try:
        status = unattended_cron_blocked()
        assert status["ok"] is False
        assert status["code"] == "growth_machine_access_required"
        assert status["growth_tick_executed"] is False
        assert status["operations_report_written"] is False
        assert status["stripe_live_authorized"] is False
        assert status["automatic_outreach_authorized"] is False
        assert status["customer_charged"] is False
        assert get_ops_report("org-test-1") is None

        original = store_ops_report("org-test-1", {"autonomous_runs": 7, "genuine_prospects": 3})
        assert unattended_cron_blocked()["growth_tick_executed"] is False
        assert get_ops_report("org-test-1") == original
    finally:
        clear_ops_reports_for_tests()


def test_growth_persistence_failure_keeps_last_snapshot(tmp_path, monkeypatch):
    from app.core.nova import growth_enterprise_ops_report as ops

    monkeypatch.setenv("NOVA_GROWTH_OPS_REPORT_PATH", str(tmp_path / "growth.json"))
    monkeypatch.setattr(ops, "_REPORTS", {})
    prior = ops.store_ops_report("A", {"autonomous_runs": 1, "service_token": "redacted"})
    assert "service_token" not in prior["report"]
    ops._REPORTS.clear()
    ops._load_persisted()
    assert ops.get_ops_report("A") == prior
    assert ops.get_ops_report("B") is None
    with monkeypatch.context() as failure:
        def fail_write(fd):
            raise OSError("disk unavailable")
        failure.setattr(ops.os, "fsync", fail_write)
        with pytest.raises(OSError):
            ops.store_ops_report("A", {"autonomous_runs": 2})
    assert ops.get_ops_report("A") == prior
    ops._REPORTS.clear()
    ops._load_persisted()
    assert ops.get_ops_report("A") == prior
    monkeypatch.setattr(ops, "_MAX_BYTES", 10)
    with pytest.raises(OSError):
        ops.store_ops_report("B", {"autonomous_runs": 1})
    assert ops.get_ops_report("B") is None


def test_growth_dir_fsync_failure_restores_previous_snapshot(tmp_path, monkeypatch):
    from app.core.nova import growth_enterprise_ops_report as ops

    monkeypatch.setenv("NOVA_GROWTH_OPS_REPORT_PATH", str(tmp_path / "growth.json"))
    monkeypatch.setattr(ops, "_REPORTS", {})
    prior = ops.store_ops_report("A", {"autonomous_runs": 1})
    real_fsync = ops.os.fsync
    calls = 0

    def fail_dir_fsync(fd):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise OSError("dir fsync failed")
        return real_fsync(fd)

    with monkeypatch.context() as failure:
        failure.setattr(ops.os, "fsync", fail_dir_fsync)
        with pytest.raises(OSError):
            ops.store_ops_report("A", {"autonomous_runs": 2})

    assert ops.get_ops_report("A") == prior
    ops._REPORTS.clear()
    ops._load_persisted()
    assert ops.get_ops_report("A") == prior


def test_growth_default_path_requires_mounted_disk(tmp_path, monkeypatch):
    from app.core.nova import growth_enterprise_ops_report as ops

    monkeypatch.delenv("NOVA_GROWTH_OPS_REPORT_PATH", raising=False)
    unmounted_dir = tmp_path / "onboarding_docs"
    monkeypatch.setattr(ops, "_persist_path", lambda: unmounted_dir / "nova_growth_ops_reports.json")
    monkeypatch.setattr(ops, "_REPORTS", {})

    with pytest.raises(OSError):
        ops.store_ops_report("A", {"autonomous_runs": 1})
    assert not unmounted_dir.exists()

    unmounted_dir.mkdir()
    with pytest.raises(OSError):
        ops.store_ops_report("A", {"autonomous_runs": 1})


def test_growth_store_sanitizes_non_finite_floats(tmp_path, monkeypatch):
    from app.core.nova import growth_enterprise_ops_report as ops

    monkeypatch.setenv("NOVA_GROWTH_OPS_REPORT_PATH", str(tmp_path / "growth.json"))
    monkeypatch.setattr(ops, "_REPORTS", {})
    stored = ops.store_ops_report(
        "A",
        {
            "autonomous_runs": 1,
            "nan_metric": float("nan"),
            "inf_metric": float("inf"),
            "neg_inf_metric": float("-inf"),
            "ok_metric": 1.5,
        },
    )
    assert stored["report"]["nan_metric"] is None
    assert stored["report"]["inf_metric"] is None
    assert stored["report"]["neg_inf_metric"] is None
    assert stored["report"]["ok_metric"] == 1.5
