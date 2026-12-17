"""Sanitized, credential-free hosted staging acceptance evidence for cron logs.

Printed as a single JSON line so an authorized Render operator (or ChatGPT with
Render access) can extract it from cron logs without database exposure or API
keys in this Cloud Agent environment.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
from datetime import datetime, timezone
from typing import Any, Mapping

from app.core.nova.v3.enterprise_probe_classify import summarize_connection_states
from app.core.nova.v3.hq_evidence_bridge import resolve_evidence_url

EVIDENCE_TYPE = "WR_HOSTED_ACCEPTANCE_EVIDENCE_V1"
SECRET_PATTERNS = (
    re.compile(r"(?i)(api[_-]?key|token|password|secret|authorization)\s*[:=]\s*\S+"),
    re.compile(r"(?i)\bkey\s*[:=]\s*\S+"),
    re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._\-]+"),
    re.compile(r"(?i)\bsk[_-][A-Za-z0-9]+"),
    re.compile(r"postgresql(\+[^:]+)?://[^\s\"']+"),
)


def resolve_deployed_git_commit() -> str | None:
    for key in (
        "RENDER_GIT_COMMIT",
        "RENDER_DISCOVERY_COMMIT",
        "GIT_COMMIT",
        "COMMIT_SHA",
        "SOURCE_VERSION",
    ):
        value = str(os.environ.get(key) or "").strip()
        if value:
            return value[:64]
    try:
        out = subprocess.check_output(
            ["git", "rev-parse", "HEAD"],
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=3,
        ).strip()
        return out[:64] or None
    except Exception:
        return None


def sanitize_failure_reason(text: str | None, *, limit: int = 180) -> str | None:
    if not text:
        return None
    cleaned = str(text)
    for pattern in SECRET_PATTERNS:
        cleaned = pattern.sub("[REDACTED]", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned[:limit] or None


def _infer_http_status(provider_id: str, error: str | None, explicit: Any = None) -> int | None:
    if isinstance(explicit, int):
        return explicit
    if explicit is not None:
        try:
            return int(explicit)
        except (TypeError, ValueError):
            pass
    message = str(error or "")
    low = message.lower()
    if provider_id == "sam_gov":
        if "api key missing" in low or "requires sam_gov_api_key" in low:
            return None
        if "rejected" in low or "expired" in low or "unauthorized" in low:
            return 401
        if "rate limit" in low or "429" in low:
            return 429
    match = re.search(r"\bHTTP\s*([1-5][0-9]{2})\b", message, re.I)
    if match:
        return int(match.group(1))
    match = re.search(r"\b([1-5][0-9]{2})\b", message)
    if match and any(token in low for token in ("status", "http", "returned")):
        return int(match.group(1))
    return None


def _sam_failure_class(http_status: int | None, error: str | None) -> str | None:
    low = str(error or "").lower()
    if http_status in {401, 403} or "rejected" in low or "expired" in low:
        return "AUTH_REJECTED"
    if "api key missing" in low or "requires sam_gov_api_key" in low:
        return "AUTH_REQUIRED"
    if http_status == 429 or "rate limit" in low:
        return "RATE_LIMITED"
    if http_status and http_status >= 500:
        return "UPSTREAM_5XX"
    if http_status and http_status >= 400:
        return "UPSTREAM_4XX"
    if error:
        return "PROVIDER_ERROR"
    return None


def _count_persistent(rows: list[dict[str, Any]] | None) -> dict[str, int]:
    rows = list(rows or [])
    created = sum(1 for row in rows if row.get("created") is True)
    reused = sum(1 for row in rows if row.get("persisted") and row.get("created") is False)
    return {
        "persisted_rows": len([row for row in rows if row.get("persisted")]),
        "newly_created": created,
        "historical_requalified_or_reused": reused,
    }


def build_enterprise_connection_status(
    *,
    readback: Mapping[str, Any] | None = None,
    hq_signed_publish_ok: bool | None = None,
) -> dict[str, Any]:
    """Truthful Enterprise connection indicators (never force unverified true).

    ``enterprise_api_base_configured`` historically meant only
    ``NOVA_ENTERPRISE_API_BASE`` was set, which stayed false when the live cron
    used ``NOVA_WORK_REVENUE_EVIDENCE_URL`` alone. It now reflects whether an
    allowlisted evidence destination resolves (URL or base). Explicit env
    presence is reported separately.

    ``dashboard_connected_flag`` and ``live_dashboard_session_verified`` require
    an authenticated owner dashboard session. The sender cron cannot prove that;
    they stay false unless an explicit owner-attested readback sets them.
    """
    rb = dict(readback or {})
    base_set = bool(str(os.environ.get("NOVA_ENTERPRISE_API_BASE") or "").strip())
    url_set = bool(str(os.environ.get("NOVA_WORK_REVENUE_EVIDENCE_URL") or "").strip())
    destination_resolved = bool(resolve_evidence_url())
    # Owner-attested only — never infer from HMAC POST accepts alone.
    session_verified = bool(rb.get("live_dashboard_session_verified"))
    dashboard_connected = bool(rb.get("dashboard_connected")) and session_verified
    status = {
        "nova_enterprise_api_base_configured": base_set,
        "nova_work_revenue_evidence_url_configured": url_set,
        "evidence_destination_resolved": destination_resolved,
        # Backward-compatible name: destination allowlisted via URL or base.
        "enterprise_api_base_configured": destination_resolved,
        "scheduler_job_persisted_for_dashboard": bool(rb.get("period_marker_count") == 1),
        "live_dashboard_session_verified": session_verified,
        "dashboard_connected_flag": dashboard_connected,
        "hq_signed_publish_ok": hq_signed_publish_ok,
        "connection_state": summarize_connection_states(
            {
                "evidence_destination_resolved": destination_resolved,
                "hq_signed_publish_ok": hq_signed_publish_ok,
                "live_dashboard_session_verified": session_verified,
                "dashboard_connected_flag": dashboard_connected,
            }
        ),
    }
    return status


def build_hosted_acceptance_evidence(
    *,
    cycle_result: Mapping[str, Any] | None = None,
    readback: Mapping[str, Any] | None = None,
    config: Mapping[str, str] | None = None,
    at: datetime | None = None,
) -> dict[str, Any]:
    """Assemble count-only acceptance evidence suitable for Render cron logs."""
    cycle = dict(cycle_result or {})
    rb = dict(readback or {})
    cfg = {str(k): str(v or "") for k, v in dict(config or {}).items()}
    now = at or datetime.now(timezone.utc)

    provider_errors = [
        item for item in list(cycle.get("provider_errors") or []) if isinstance(item, dict)
    ]
    sam_errors = [item for item in provider_errors if str(item.get("provider_id")) == "sam_gov"]
    sam_error = sam_errors[0] if sam_errors else None
    sam_http = _infer_http_status(
        "sam_gov",
        None if sam_error is None else str(sam_error.get("error") or ""),
        None if sam_error is None else sam_error.get("http_status"),
    )
    sam_reason = sanitize_failure_reason(
        None if sam_error is None else str(sam_error.get("error") or "")
    )
    provider_counts = {
        str(k): int(v or 0)
        for k, v in dict(cycle.get("provider_result_counts") or {}).items()
        if str(k).strip()
    }
    sam_count = int(provider_counts.get("sam_gov") or 0)
    federal = {
        "provider_id": "sam_gov",
        "result_count": sam_count,
        "http_status": sam_http if sam_error is not None else (200 if "sam_gov" in provider_counts else None),
        "failure_class": _sam_failure_class(sam_http, sam_reason),
        "sanitized_failure_reason": sam_reason,
        "auth_required": bool(
            sam_reason and ("api key missing" in sam_reason.lower() or "auth" in (sam_error or {}).get("error", "").lower())
        ) if sam_error else False,
        "observed_in_cycle": ("sam_gov" in provider_counts)
        or any(str(p) == "sam_gov" for p in list(cycle.get("providers_queried") or []))
        or bool(sam_errors),
    }
    if federal["http_status"] == 200:
        federal["failure_class"] = None
        federal["sanitized_failure_reason"] = None
        federal["auth_required"] = False

    persistence = _count_persistent(list(cycle.get("persistent_results") or []))
    qualification = {
        str(k): int(v or 0)
        for k, v in dict(cycle.get("qualification_counts") or {}).items()
    }
    if not qualification and rb.get("qualification_outcome_counts"):
        qualification = {
            str(k): int(v or 0)
            for k, v in dict(rb.get("qualification_outcome_counts") or {}).items()
        }

    evidence = {
        "evidence_type": EVIDENCE_TYPE,
        "emitted_at": now.astimezone(timezone.utc).isoformat(),
        "deployed_git_commit": resolve_deployed_git_commit(),
        "branch_expected": "cursor/nova-work-revenue-commercial-f277",
        "scheduler_execution_period": cycle.get("period") or rb.get("period"),
        "cycle_status": cycle.get("status"),
        "database_identity": {
            "approved_name": cfg.get("NOVA_WORK_AUTOPILOT_APPROVED_DATABASE") or None,
            "verified": bool(rb.get("database_identity_verified")),
            "owner_verified": bool(rb.get("owner_verified")),
            "private_network_only": True,
        },
        "persistent_execution_records": {
            "period_marker_count": rb.get("period_marker_count"),
            "period_marker_status": rb.get("period_marker_status"),
            "stored_live_opportunities": rb.get("stored_live_opportunities"),
            "application_records": rb.get("application_records"),
            "submitted_application_records": rb.get("submitted_application_records"),
            "payment_event_records": rb.get("payment_event_records"),
            **persistence,
        },
        "federal_discovery": federal,
        "source_discovery_counts": provider_counts,
        "providers_succeeded": list(cycle.get("providers_succeeded") or []),
        "providers_failed": list(cycle.get("providers_failed") or []),
        "live_search_status": (
            cycle.get("live_search_status")
            or (
                (cycle.get("discovery_evidence") or {}).get("source_status")
                if isinstance(cycle.get("discovery_evidence"), dict)
                else None
            )
        ),
        "mandatory_qualification_results": {
            "qualification_counts": qualification,
            "rejection_counts": {
                str(k): int(v or 0)
                for k, v in dict(cycle.get("rejection_counts") or {}).items()
            },
            "selected_count": int(cycle.get("selected_count") or 0),
            "ready_for_owner_review_count": int(cycle.get("ready_for_owner_review_count") or 0),
        },
        "historical_opportunity_requalification": {
            "reused_or_requalified_count": persistence["historical_requalified_or_reused"],
            "newly_created_count": persistence["newly_created"],
            "note": "Fingerprint match reuses canonical rows; qualify() re-runs on reuse.",
        },
        "duplicate_prevention": {
            "in_cycle_duplicate_rejections": int(
                (cycle.get("rejection_counts") or {}).get("duplicate") or 0
            ),
            "duplicate_fingerprint_groups_in_db": rb.get("duplicate_fingerprint_groups"),
            "missing_fingerprints_in_db": rb.get("missing_fingerprints"),
        },
        "enterprise_connection_status": build_enterprise_connection_status(
            readback=rb,
            hq_signed_publish_ok=cycle.get("hq_signed_publish_ok"),
        ),
        "external_submission": {
            "enabled": False,
            "env_nova_v3_external_submission_enabled": str(
                os.environ.get("NOVA_V3_EXTERNAL_SUBMISSION_ENABLED") or ""
            ).lower()
            == "true",
            "cycle_external_submission": bool(cycle.get("external_submission")),
            "submitted_application_records": int(rb.get("submitted_application_records") or 0),
            "production_release_authorized": False,
        },
        "production_external_execution": "disabled",
    }
    return evidence


def emit_hosted_acceptance_evidence(evidence: Mapping[str, Any]) -> str:
    """Return the exact single-line log payload (also safe to print)."""
    payload = dict(evidence)
    payload["evidence_type"] = EVIDENCE_TYPE
    line = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    for pattern in SECRET_PATTERNS:
        if pattern.search(line):
            # Fail closed: never print a line that still looks secret-bearing.
            return json.dumps(
                {
                    "evidence_type": EVIDENCE_TYPE,
                    "status": "SUPPRESSED",
                    "reason": "secret_pattern_detected_in_payload",
                    "external_submission": {"enabled": False},
                    "production_external_execution": "disabled",
                },
                sort_keys=True,
                separators=(",", ":"),
            )
    return line
