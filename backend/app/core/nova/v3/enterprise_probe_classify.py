"""Classify Enterprise/HQ HTTP probe outcomes vs scheduled authenticated traffic.

Unauthenticated agent/operator probes that receive 401/403 are auth/signature
gates — not proof that the Work & Revenue scheduled sender failed.
"""
from __future__ import annotations

from typing import Any, Mapping


PROBE_AUTH_GATE = "unauthorized_probe_auth_gate"
PROBE_SIGNATURE_GATE = "unauthorized_probe_signature_gate"
PROBE_VALIDATION = "probe_validation_error"
PROBE_TIMEOUT = "network_or_host_timeout"
PROBE_HOST_INTERRUPTION = "temporary_hosting_interruption"
UPSTREAM_PROVIDER_FAILURE = "upstream_discovery_provider_failure"
SCHEDULED_ACCEPT = "scheduled_signed_accept"
SCHEDULED_REJECT = "scheduled_signed_reject"
SCHEDULED_DUPLICATE = "scheduled_signed_duplicate_accept"
UNKNOWN = "unclassified"

# Transient hosting / network codes that must not disable the whole dashboard.
TRANSIENT_HOST_STATUS = frozenset({408, 429, 500, 502, 503, 504})


def classify_hq_evidence_http(
    *,
    method: str,
    status_code: int,
    detail: str | None = None,
    has_evidence_signature: bool = False,
    from_scheduled_sender: bool = False,
) -> dict[str, Any]:
    """Return a structured classification for an HQ evidence HTTP exchange.

    Parameters
    ----------
    method:
        HTTP method (GET/POST).
    status_code:
        Response status.
    detail:
        Optional response detail / body snippet (no secrets).
    has_evidence_signature:
        True when ``X-Nova-Evidence-Signature`` was present on the request.
    from_scheduled_sender:
        True only for the authorized WR cron publish path (not ad-hoc probes).
    """
    method_u = (method or "").upper()
    detail_l = (detail or "").lower()
    out: dict[str, Any] = {
        "method": method_u,
        "status_code": int(status_code),
        "from_scheduled_sender": bool(from_scheduled_sender),
        "treat_as_sender_failure": False,
        "class": UNKNOWN,
    }

    if method_u == "GET" and status_code in {401, 403}:
        out["class"] = PROBE_AUTH_GATE
        out["treat_as_sender_failure"] = False
        out["note"] = "Owner authentication required for evidence readback."
        return out

    if method_u == "POST" and status_code == 403 and not has_evidence_signature:
        out["class"] = PROBE_SIGNATURE_GATE
        out["treat_as_sender_failure"] = False
        out["note"] = "Missing evidence signature — expected for unsigned probes."
        return out

    if method_u == "POST" and status_code == 403 and has_evidence_signature:
        if from_scheduled_sender:
            out["class"] = SCHEDULED_REJECT
            out["treat_as_sender_failure"] = True
            out["note"] = "Signed scheduled POST rejected (invalid key or payload)."
        else:
            out["class"] = PROBE_SIGNATURE_GATE
            out["treat_as_sender_failure"] = False
            out["note"] = "Bad/test signature on non-scheduled probe."
        return out

    if method_u == "POST" and status_code == 422:
        out["class"] = PROBE_VALIDATION
        # 422 on the bridge has historically meant Request injection bugs or
        # schema validation — not an authenticated accept. Only scheduled
        # signed traffic with 422 is a sender-path failure.
        out["treat_as_sender_failure"] = bool(from_scheduled_sender and has_evidence_signature)
        out["note"] = "HTTP 422 validation — do not equate unsigned probes with cron failure."
        return out

    if method_u == "POST" and status_code == 200 and from_scheduled_sender:
        if "duplicate" in detail_l:
            out["class"] = SCHEDULED_DUPLICATE
            out["treat_as_sender_failure"] = False
            out["note"] = "Idempotent duplicate accept — not a failure."
            return out
        out["class"] = SCHEDULED_ACCEPT
        out["treat_as_sender_failure"] = False
        if "accepted" in detail_l or detail is None:
            out["note"] = "Scheduled signed accept."
        return out

    if status_code == 0 or "timeout" in detail_l or "timed out" in detail_l:
        out["class"] = PROBE_TIMEOUT
        # Scheduled path may retry; do not mark permanent sender failure from one timeout.
        out["treat_as_sender_failure"] = False
        out["recoverable"] = True
        out["note"] = "Network/host timeout — bounded retry; isolate from dashboard board."
        return out

    if status_code in TRANSIENT_HOST_STATUS:
        out["class"] = PROBE_HOST_INTERRUPTION
        out["treat_as_sender_failure"] = False
        out["recoverable"] = True
        out["note"] = "Temporary hosting interruption — soft-fail this agent only."
        return out

    if status_code == 404 and (
        "sam.gov" in detail_l or "opportunity" in detail_l or "provider" in detail_l
    ):
        out["class"] = UPSTREAM_PROVIDER_FAILURE
        out["treat_as_sender_failure"] = False
        out["recoverable"] = True
        out["note"] = "Upstream discovery provider failure — isolate; do not disable Enterprise board."
        return out

    return out


def isolate_agent_board_row(
    *,
    agent_id: str,
    http_class: str | None = None,
    treat_as_sender_failure: bool = False,
) -> dict[str, Any]:
    """One unavailable agent must not disable the Enterprise Dashboard board."""
    soft = http_class in {
        PROBE_AUTH_GATE,
        PROBE_SIGNATURE_GATE,
        PROBE_VALIDATION,
        PROBE_TIMEOUT,
        PROBE_HOST_INTERRUPTION,
        UPSTREAM_PROVIDER_FAILURE,
        SCHEDULED_DUPLICATE,
        None,
    } and not treat_as_sender_failure
    return {
        "agent_id": agent_id,
        "board_disabled": False,
        "agent_row_ok": soft or not treat_as_sender_failure,
        "soft_isolated": True,
        "http_class": http_class,
    }


def summarize_connection_states(flags: Mapping[str, Any]) -> str:
    """Map connection flag bundle to connected|degraded|disconnected|stale|unverified."""
    destination_ok = bool(flags.get("evidence_destination_resolved"))
    publish_ok = flags.get("hq_signed_publish_ok")
    session_ok = bool(flags.get("live_dashboard_session_verified"))
    dashboard_ok = bool(flags.get("dashboard_connected_flag"))

    if session_ok and dashboard_ok and destination_ok:
        return "connected"
    if publish_ok is True and destination_ok and not session_ok:
        return "degraded"  # HQ accepts work; owner dashboard session not verified
    if destination_ok and publish_ok is False:
        return "disconnected"
    if destination_ok:
        return "unverified"
    return "disconnected"
