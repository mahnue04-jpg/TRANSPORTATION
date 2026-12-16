"""HQ evidence bridge: allowlisted URL resolution, retries, and durable outbox."""
from __future__ import annotations

import io
import json
import urllib.error

import pytest

from app.core.nova.v3 import hq_evidence_bridge as bridge


VALID_KEY = "ab" * 32
STAGING_HOST = "nova-central-intelligence-staging.onrender.com"
STAGING_URL = f"https://{STAGING_HOST}/api/nova/work/enterprise/work-revenue-evidence"


def _eligible_evidence(period: str = "2026-12-15T22Z") -> dict:
    return {
        "cycle_status": "STAGING_CYCLE_COMPLETED",
        "scheduler_execution_period": period,
        "emitted_at": "2026-12-15T22:05:00+00:00",
        "live_search_status": "ok",
        "source_discovery_counts": {"sam_gov": 2, "remotive": 1},
        "database_identity": {"verified": True, "owner_verified": True},
        "persistent_execution_records": {
            "period_marker_count": 1,
            "period_marker_status": "PREPARED",
            "stored_live_opportunities": 3,
            "persisted_rows": 2,
        },
        "mandatory_qualification_results": {
            "selected_count": 2,
            "ready_for_owner_review_count": 1,
            "qualification_counts": {"QUALIFIED": 1, "NEEDS_OWNER_REVIEW": 1},
        },
        "federal_discovery": {"http_status": 200},
        "external_submission": {
            "enabled": False,
            "cycle_external_submission": False,
            "env_nova_v3_external_submission_enabled": False,
        },
    }


class _FakeResponse:
    def __init__(self, body: dict, status: int = 200):
        self.status = status
        self._body = json.dumps(body).encode()

    def read(self, _n: int = -1) -> bytes:
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class _SequenceOpener:
    def __init__(self, outcomes: list):
        self.outcomes = list(outcomes)
        self.calls = 0
        self.timeouts: list[float] = []

    def open(self, request, timeout=None):
        self.calls += 1
        self.timeouts.append(timeout)
        if not self.outcomes:
            raise AssertionError("unexpected open")
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome


def test_resolve_explicit_allowlisted_url(monkeypatch):
    monkeypatch.delenv("NOVA_WORK_REVENUE_EVIDENCE_URL", raising=False)
    monkeypatch.delenv("NOVA_ENTERPRISE_API_BASE", raising=False)
    assert bridge.resolve_evidence_url(explicit_url=STAGING_URL) == STAGING_URL


def test_resolve_from_enterprise_api_base(monkeypatch):
    monkeypatch.delenv("NOVA_WORK_REVENUE_EVIDENCE_URL", raising=False)
    base = f"https://{STAGING_HOST}/"
    assert (
        bridge.resolve_evidence_url(explicit_url="", enterprise_api_base=base) == STAGING_URL
    )


def test_resolve_prefers_explicit_over_base(monkeypatch):
    production = "https://nova-central-intelligence.onrender.com/api/nova/work/enterprise/work-revenue-evidence"
    assert (
        bridge.resolve_evidence_url(
            explicit_url=production,
            enterprise_api_base=f"https://{STAGING_HOST}",
        )
        == production
    )


def test_reject_non_allowlisted_host():
    assert (
        bridge.resolve_evidence_url(
            explicit_url="https://evil.example/api/nova/work/enterprise/work-revenue-evidence"
        )
        is None
    )


def test_reject_non_https():
    assert (
        bridge.resolve_evidence_url(
            explicit_url=f"http://{STAGING_HOST}/api/nova/work/enterprise/work-revenue-evidence"
        )
        is None
    )


def test_reject_missing_url_config(monkeypatch):
    monkeypatch.delenv("NOVA_WORK_REVENUE_EVIDENCE_URL", raising=False)
    monkeypatch.delenv("NOVA_ENTERPRISE_API_BASE", raising=False)
    assert bridge.resolve_evidence_url() is None


def test_retry_on_503_then_accept(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("NOVA_WORK_REVENUE_EVIDENCE_BRIDGE_ENABLED", "true")
    monkeypatch.setenv("NOVA_WORK_REVENUE_EVIDENCE_KEY", VALID_KEY)
    monkeypatch.setenv("NOVA_WORK_REVENUE_EVIDENCE_URL", STAGING_URL)
    sleeps: list[float] = []
    opener = _SequenceOpener(
        [
            urllib.error.HTTPError(STAGING_URL, 503, "cold", {}, io.BytesIO(b"")),
            _FakeResponse({"accepted": True}),
        ]
    )
    bridge.publish_hq_evidence(
        _eligible_evidence(),
        outbox_directory=tmp_path / "outbox",
        opener=opener,
        sleep=sleeps.append,
    )
    assert opener.calls == 2
    assert opener.timeouts == [60, 60]
    assert sleeps == [2]
    out = capsys.readouterr().out
    assert "WR_HQ_EVIDENCE_HTTP_503" in out
    assert "WR_HQ_EVIDENCE_ACCEPTED" in out


def test_duplicate_accepted_is_success(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("NOVA_WORK_REVENUE_EVIDENCE_BRIDGE_ENABLED", "true")
    monkeypatch.setenv("NOVA_WORK_REVENUE_EVIDENCE_KEY", VALID_KEY)
    monkeypatch.setenv("NOVA_WORK_REVENUE_EVIDENCE_URL", STAGING_URL)
    opener = _SequenceOpener([_FakeResponse({"accepted": True, "duplicate": True})])
    bridge.publish_hq_evidence(
        _eligible_evidence(),
        outbox_directory=tmp_path / "outbox",
        opener=opener,
        sleep=lambda _s: None,
    )
    assert opener.calls == 1
    assert "WR_HQ_EVIDENCE_ACCEPTED" in capsys.readouterr().out


def test_outbox_write_on_failure_then_drain_on_success(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("NOVA_WORK_REVENUE_EVIDENCE_BRIDGE_ENABLED", "true")
    monkeypatch.setenv("NOVA_WORK_REVENUE_EVIDENCE_KEY", VALID_KEY)
    monkeypatch.setenv("NOVA_WORK_REVENUE_EVIDENCE_URL", STAGING_URL)
    outbox = tmp_path / "hq_evidence_outbox"
    period = "2026-12-15T20Z"

    fail_opener = _SequenceOpener(
        [
            urllib.error.HTTPError(STAGING_URL, 503, "cold", {}, io.BytesIO(b"")),
            urllib.error.HTTPError(STAGING_URL, 503, "cold", {}, io.BytesIO(b"")),
            urllib.error.HTTPError(STAGING_URL, 503, "cold", {}, io.BytesIO(b"")),
        ]
    )
    bridge.publish_hq_evidence(
        _eligible_evidence(period),
        outbox_directory=outbox,
        opener=fail_opener,
        sleep=lambda _s: None,
    )
    files = list(outbox.glob("*.json"))
    assert len(files) == 1
    assert period.replace(":", "_") in files[0].name or period in files[0].name
    stored = json.loads(files[0].read_text(encoding="utf-8"))
    assert stored["period"] == period
    assert "signature" in stored and "body" in stored
    assert "WR_HQ_EVIDENCE_DELIVERY_UNAVAILABLE" in capsys.readouterr().out

    success_opener = _SequenceOpener(
        [
            # drain prior outbox
            _FakeResponse({"accepted": True, "duplicate": True}),
            # current period
            _FakeResponse({"accepted": True}),
        ]
    )
    bridge.publish_hq_evidence(
        _eligible_evidence("2026-12-15T22Z"),
        outbox_directory=outbox,
        opener=success_opener,
        sleep=lambda _s: None,
    )
    assert success_opener.calls == 2
    assert list(outbox.glob("*.json")) == []
    out = capsys.readouterr().out
    assert out.count("WR_HQ_EVIDENCE_ACCEPTED") == 2


def test_does_not_retry_http_401(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("NOVA_WORK_REVENUE_EVIDENCE_BRIDGE_ENABLED", "true")
    monkeypatch.setenv("NOVA_WORK_REVENUE_EVIDENCE_KEY", VALID_KEY)
    monkeypatch.setenv("NOVA_WORK_REVENUE_EVIDENCE_URL", STAGING_URL)
    opener = _SequenceOpener(
        [urllib.error.HTTPError(STAGING_URL, 401, "auth", {}, io.BytesIO(b""))]
    )
    bridge.publish_hq_evidence(
        _eligible_evidence(),
        outbox_directory=tmp_path / "outbox",
        opener=opener,
        sleep=lambda _s: pytest.fail("should not sleep/retry 401"),
    )
    assert opener.calls == 1
    out = capsys.readouterr().out
    assert "WR_HQ_EVIDENCE_HTTP_401" in out
    assert "WR_HQ_EVIDENCE_DELIVERY_UNAVAILABLE" in out
    assert list((tmp_path / "outbox").glob("*.json"))


def test_retry_timeout_then_accept(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("NOVA_WORK_REVENUE_EVIDENCE_BRIDGE_ENABLED", "true")
    monkeypatch.setenv("NOVA_WORK_REVENUE_EVIDENCE_KEY", VALID_KEY)
    monkeypatch.setenv("NOVA_WORK_REVENUE_EVIDENCE_URL", STAGING_URL)
    opener = _SequenceOpener(
        [
            urllib.error.URLError(TimeoutError("timed out")),
            _FakeResponse({"accepted": True}),
        ]
    )
    bridge.publish_hq_evidence(
        _eligible_evidence(),
        outbox_directory=tmp_path / "outbox",
        opener=opener,
        sleep=lambda _s: None,
    )
    assert opener.calls == 2
    assert "WR_HQ_EVIDENCE_ACCEPTED" in capsys.readouterr().out


def test_outbox_trim_keeps_newest(tmp_path, capsys):
    outbox = tmp_path / "outbox"
    outbox.mkdir()
    for i in range(26):
        period = f"2026-12-{i + 1:02d}T00Z"
        bridge.write_outbox_entry(
            period=period,
            observed_at="2026-12-15T00:00:00+00:00",
            raw_body=b'{"period":"%s"}' % period.encode(),
            signature="cd" * 32,
            directory=outbox,
        )
    files = sorted(p.name for p in outbox.glob("*.json"))
    assert len(files) == 24
    assert "WR_HQ_EVIDENCE_OUTBOX_TRIMMED" in capsys.readouterr().out


def test_publish_fails_closed_without_url(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("NOVA_WORK_REVENUE_EVIDENCE_BRIDGE_ENABLED", "true")
    monkeypatch.setenv("NOVA_WORK_REVENUE_EVIDENCE_KEY", VALID_KEY)
    monkeypatch.delenv("NOVA_WORK_REVENUE_EVIDENCE_URL", raising=False)
    monkeypatch.delenv("NOVA_ENTERPRISE_API_BASE", raising=False)
    bridge.publish_hq_evidence(
        _eligible_evidence(),
        outbox_directory=tmp_path / "outbox",
        opener=_SequenceOpener([]),
        sleep=lambda _s: None,
    )
    assert "WR_HQ_EVIDENCE_CONFIGURATION_REQUIRED" in capsys.readouterr().out
