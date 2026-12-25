"""Store for Nova Growth → Enterprise operational reports.

Bidirectional Growth ↔ Enterprise link without new infrastructure:
Growth POSTs an authorized S2S ops snapshot; the enterprise dashboard
reads it into the `nova_growth` panel.

Persistence uses an existing writable data directory when available so
reports survive process restarts on the Render web service. Secret-looking
fields are never persisted.
"""
from __future__ import annotations

import json
import os
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from typing import Any

_LOCK = Lock()
_REPORTS: dict[str, dict[str, Any]] = {}

# Hard caps — reject runaway payloads.
_MAX_KEYS = 64
_MAX_STRING = 4000
_MAX_LIST = 40
_MAX_BYTES = 256_000


def _persist_path() -> Path:
    configured = (os.environ.get("NOVA_GROWTH_OPS_REPORT_PATH") or "").strip()
    if configured:
        return Path(configured)
    for candidate in (
        Path("/data/nova_growth_ops_reports.json"),
        Path("/data/onboarding_docs/nova_growth_ops_reports.json"),
        Path("/tmp/nova_growth_ops_reports.json"),
    ):
        parent = candidate.parent
        try:
            if parent.is_dir() and os.access(parent, os.W_OK):
                return candidate
        except OSError:
            continue
    return Path("/tmp/nova_growth_ops_reports.json")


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
            lowered = safe_key.lower()
            if any(token in lowered for token in ("token", "secret", "password", "authorization", "api_key")):
                continue
            out[safe_key] = _sanitize(item, depth=depth + 1)
        return out
    return str(value)[:_MAX_STRING]


def _load_persisted() -> None:
    path = _persist_path()
    try:
        if not path.is_file():
            return
        raw = path.read_text(encoding="utf-8")[:_MAX_BYTES]
        data = json.loads(raw)
        if not isinstance(data, dict):
            return
        cleaned: dict[str, dict[str, Any]] = {}
        for key, value in list(data.items())[:200]:
            if isinstance(value, dict) and value.get("organization_id"):
                cleaned[str(key)] = value
        with _LOCK:
            _REPORTS.update(cleaned)
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return


def _save_persisted() -> None:
    path = _persist_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with _LOCK:
            payload = deepcopy(_REPORTS)
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
        tmp.replace(path)
    except OSError:
        return


_load_persisted()


def unattended_ops_snapshot() -> dict[str, Any]:
    """Honest Health ISF heartbeat when the Cursor Growth app is private-gated.

    Never invents buyers, outreach, or LIVE charges. Used by the public
    Render cron JSON route so Enterprise can link operations without the
    Grok Build sign-in shell.
    """
    echo = latest_ops_authorization_echo()
    return {
        "source": "health_isf_unattended_cron",
        "unattended": True,
        "token_reentry_required": False,
        "stripe_live_authorized": False,
        "automatic_outreach_authorized": False,
        "customer_charged": False,
        "genuine_prospects": echo.get("genuine_prospects") if echo.get("ops_report_present") else 0,
        "followups_queued": echo.get("followups_queued") if echo.get("ops_report_present") else 0,
        "autonomous_runs": (int(echo.get("autonomous_runs") or 0) + 1)
        if echo.get("ops_report_present")
        else 1,
        "pilot_host_gated": True,
        "pilot_url": "https://nova-growth-pilot.apps.grok.bot",
    }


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
        "durable": True,
    }
    with _LOCK:
        _REPORTS[org] = record
    _save_persisted()
    return deepcopy(record)


def get_ops_report(org_id: str | None) -> dict[str, Any] | None:
    org = str(org_id or "").strip()
    if not org:
        return None
    with _LOCK:
        row = _REPORTS.get(org)
        return deepcopy(row) if row else None


def latest_ops_authorization_echo() -> dict[str, Any]:
    """Safe Growth authorization echoes from the newest ops report (no secrets)."""
    with _LOCK:
        rows = list(_REPORTS.values())
    if not rows:
        return {
            "ops_report_present": False,
            "stripe_live_authorized": False,
            "automatic_outreach_authorized": False,
            "received_at": None,
        }
    rows.sort(key=lambda r: str(r.get("received_at") or ""), reverse=True)
    top = rows[0]
    report = top.get("report") if isinstance(top.get("report"), dict) else {}
    return {
        "ops_report_present": True,
        "stripe_live_authorized": bool(report.get("stripe_live_authorized")),
        "automatic_outreach_authorized": bool(report.get("automatic_outreach_authorized")),
        "received_at": top.get("received_at"),
        "genuine_prospects": report.get("genuine_prospects"),
        "followups_queued": report.get("followups_queued"),
        "autonomous_runs": report.get("autonomous_runs"),
        "deploy_sha_short": report.get("deploy_sha_short") or (
            str(report.get("deploy_sha") or "")[:12] or None
        ),
    }


def clear_ops_reports_for_tests() -> None:
    with _LOCK:
        _REPORTS.clear()
    path = _persist_path()
    try:
        if path.is_file():
            path.unlink()
    except OSError:
        pass
