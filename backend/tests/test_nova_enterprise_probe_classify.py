"""Regression: unauthorized 401/403 probes are not scheduled-sender failures."""

from __future__ import annotations

from app.core.nova.v3.enterprise_probe_classify import (
    PROBE_AUTH_GATE,
    PROBE_HOST_INTERRUPTION,
    PROBE_SIGNATURE_GATE,
    PROBE_TIMEOUT,
    PROBE_VALIDATION,
    SCHEDULED_ACCEPT,
    SCHEDULED_DUPLICATE,
    classify_hq_evidence_http,
    isolate_agent_board_row,
    summarize_connection_states,
)
from app.core.nova.v3.hosted_cycle_evidence import build_enterprise_connection_status


def test_get_401_is_auth_gate_not_sender_failure():
    row = classify_hq_evidence_http(method="GET", status_code=401)
    assert row["class"] == PROBE_AUTH_GATE
    assert row["treat_as_sender_failure"] is False


def test_post_403_without_signature_is_probe_gate():
    row = classify_hq_evidence_http(
        method="POST",
        status_code=403,
        detail="Evidence signature required",
        has_evidence_signature=False,
    )
    assert row["class"] == PROBE_SIGNATURE_GATE
    assert row["treat_as_sender_failure"] is False


def test_post_422_unsigned_probe_is_not_sender_failure():
    row = classify_hq_evidence_http(
        method="POST",
        status_code=422,
        detail="query.request",
        has_evidence_signature=False,
        from_scheduled_sender=False,
    )
    assert row["class"] == PROBE_VALIDATION
    assert row["treat_as_sender_failure"] is False


def test_scheduled_signed_200_is_accept():
    row = classify_hq_evidence_http(
        method="POST",
        status_code=200,
        detail='{"accepted":true}',
        has_evidence_signature=True,
        from_scheduled_sender=True,
    )
    assert row["class"] == SCHEDULED_ACCEPT
    assert row["treat_as_sender_failure"] is False


def test_connection_status_uses_evidence_url_not_only_api_base(monkeypatch):
    monkeypatch.delenv("NOVA_ENTERPRISE_API_BASE", raising=False)
    monkeypatch.setenv(
        "NOVA_WORK_REVENUE_EVIDENCE_URL",
        "https://nova-central-intelligence-staging.onrender.com/api/nova/work/enterprise/work-revenue-evidence",
    )
    status = build_enterprise_connection_status(
        readback={"period_marker_count": 1, "dashboard_connected": False},
        hq_signed_publish_ok=True,
    )
    assert status["nova_work_revenue_evidence_url_configured"] is True
    assert status["nova_enterprise_api_base_configured"] is False
    assert status["evidence_destination_resolved"] is True
    # Backward-compatible field now means destination resolved, not base-only.
    assert status["enterprise_api_base_configured"] is True
    assert status["live_dashboard_session_verified"] is False
    assert status["dashboard_connected_flag"] is False
    assert status["connection_state"] == "degraded"
    assert status["hq_signed_publish_ok"] is True


def test_dashboard_flags_not_forced_true_from_publish_alone(monkeypatch):
    monkeypatch.setenv(
        "NOVA_ENTERPRISE_API_BASE",
        "https://nova-central-intelligence-staging.onrender.com",
    )
    monkeypatch.delenv("NOVA_WORK_REVENUE_EVIDENCE_URL", raising=False)
    status = build_enterprise_connection_status(
        readback={"period_marker_count": 1, "dashboard_connected": True},
        hq_signed_publish_ok=True,
    )
    # dashboard_connected without session verification stays false.
    assert status["dashboard_connected_flag"] is False
    assert status["live_dashboard_session_verified"] is False


def test_summarize_connection_states():
    assert (
        summarize_connection_states(
            {
                "evidence_destination_resolved": True,
                "hq_signed_publish_ok": True,
                "live_dashboard_session_verified": False,
                "dashboard_connected_flag": False,
            }
        )
        == "degraded"
    )


def test_timeout_and_host_interruption_are_recoverable():
    timeout = classify_hq_evidence_http(
        method="POST",
        status_code=0,
        detail="timed out waiting for HQ",
        from_scheduled_sender=True,
        has_evidence_signature=True,
    )
    assert timeout["class"] == PROBE_TIMEOUT
    assert timeout["treat_as_sender_failure"] is False
    assert timeout.get("recoverable") is True

    host = classify_hq_evidence_http(method="GET", status_code=503, detail="Service Unavailable")
    assert host["class"] == PROBE_HOST_INTERRUPTION
    assert host["treat_as_sender_failure"] is False


def test_duplicate_accept_is_not_failure():
    row = classify_hq_evidence_http(
        method="POST",
        status_code=200,
        detail='{"accepted":true,"duplicate":true}',
        has_evidence_signature=True,
        from_scheduled_sender=True,
    )
    assert row["class"] == SCHEDULED_DUPLICATE
    assert row["treat_as_sender_failure"] is False


def test_one_agent_interruption_does_not_disable_board():
    row = isolate_agent_board_row(
        agent_id="operations",
        http_class=PROBE_HOST_INTERRUPTION,
        treat_as_sender_failure=False,
    )
    assert row["board_disabled"] is False
    assert row["soft_isolated"] is True
    assert row["agent_row_ok"] is True


def test_upstream_provider_404_does_not_fail_sender():
    from app.core.nova.v3.enterprise_probe_classify import UPSTREAM_PROVIDER_FAILURE

    row = classify_hq_evidence_http(
        method="GET",
        status_code=404,
        detail="sam.gov opportunities not found",
    )
    assert row["class"] == UPSTREAM_PROVIDER_FAILURE
    assert row["treat_as_sender_failure"] is False
