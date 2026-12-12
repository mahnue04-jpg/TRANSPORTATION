"""In-process store for Nova Growth → Enterprise operational reports.

Bidirectional Growth ↔ Enterprise link without new infrastructure:
Growth POSTs an authorized S2S ops snapshot; the enterprise dashboard
reads it into the `nova_growth` panel. Process-local store is sufficient
for the single Render web service; a restart clears stale state.
"""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
from threading import Lock
from typing import Any

_LOCK = Lock()
_REPORTS: dict[str, dict[str, Any]] = {}

# Hard caps — reject runaway payloads.
_MAX_KEYS = 64
_MAX_STRING = 4000
_MAX_LIST = 40


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


def _sanitize(value: Any, *, depth: int = 0) -> Any:
    if depth > 4:
        return None
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        return value[:_MAX_STRING]
    if isinstance(value, list):
        return [_sanitize(item, depth=depth + 1) for item in value[:_MAX_LIST]]
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for idx, (key, item) in enumerate(value.items()):
            if idx >= _MAX_KEYS:
                break
            safe_key = str(key)[:80]
            # Never persist secret-looking fields.
            lowered = safe_key.lower()
            if any(token in lowered for token in ("token", "secret", "password", "authorization", "api_key")):
                continue
            out[safe_key] = _sanitize(item, depth=depth + 1)
        return out
    return str(value)[:_MAX_STRING]


def store_ops_report(org_id: str, payload: dict[str, Any] | None) -> dict[str, Any]:
    org = str(org_id or "").strip()
    if not org:
        raise ValueError("organization_id required")
    body = _sanitize(payload if isinstance(payload, dict) else {})
    if not isinstance(body, dict):
        body = {}
    record = {
        "organization_id": org,
        "received_at": _utcnow(),
        "report": body,
        "source": "nova_growth_pilot_s2s",
    }
    with _LOCK:
        _REPORTS[org] = record
    return deepcopy(record)


def get_ops_report(org_id: str | None) -> dict[str, Any] | None:
    org = str(org_id or "").strip()
    if not org:
        return None
    with _LOCK:
        row = _REPORTS.get(org)
        return deepcopy(row) if row else None


def clear_ops_reports_for_tests() -> None:
    with _LOCK:
        _REPORTS.clear()
