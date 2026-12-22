"""Durable MoneyMaker ops snapshots for Enterprise and Central dashboards."""

from __future__ import annotations

import json
import os
import tempfile
import threading
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_LOCK = threading.Lock()
_REPORTS: dict[str, dict[str, Any]] = {}


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


def _persist_path() -> Path:
    configured = str(os.getenv("NOVA_MONEYMAKER_OPS_REPORT_PATH") or "").strip()
    if configured:
        return Path(configured)
    if Path("/data/onboarding_docs").is_dir():
        return Path("/data/onboarding_docs/nova_moneymaker_ops_status.json")
    return Path(tempfile.gettempdir()) / "nova_moneymaker_ops_status.json"


def _load() -> None:
    path = _persist_path()
    try:
        if not path.is_file():
            return
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            with _LOCK:
                _REPORTS.update({str(k): v for k, v in data.items() if isinstance(v, dict)})
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return


def _save() -> None:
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


_load()


def _sanitize(value: Any, *, depth: int = 0) -> Any:
    if depth > 4:
        return None
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        return value[:4000]
    if isinstance(value, list):
        return [_sanitize(item, depth=depth + 1) for item in value[:40]]
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for idx, (key, item) in enumerate(value.items()):
            if idx >= 64:
                break
            safe_key = str(key)[:80]
            lowered = safe_key.lower()
            if any(token in lowered for token in ("token", "secret", "password", "authorization", "api_key")):
                continue
            out[safe_key] = _sanitize(item, depth=depth + 1)
        return out
    return str(value)[:4000]


def store_ops_report(organization_id: str, report: dict[str, Any]) -> dict[str, Any]:
    org = str(organization_id or "").strip()
    if not org:
        raise ValueError("organization_id required")
    cleaned = _sanitize(report if isinstance(report, dict) else {})
    record = {
        "organization_id": org,
        "received_at": _utcnow(),
        "source": "nova_moneymaker",
        "durable": True,
        "report": cleaned if isinstance(cleaned, dict) else {},
    }
    with _LOCK:
        _REPORTS[org] = record
    _save()
    return deepcopy(record)


def get_ops_report(organization_id: str | None) -> dict[str, Any] | None:
    org = str(organization_id or "").strip()
    if not org:
        return None
    with _LOCK:
        row = _REPORTS.get(org)
        return deepcopy(row) if row else None


def clear_ops_reports_for_tests() -> None:
    with _LOCK:
        _REPORTS.clear()
    path = _persist_path()
    try:
        if path.is_file():
            path.unlink()
    except OSError:
        return


def build_enterprise_strip(organization_id: str | None = None) -> dict[str, Any]:
    ops = get_ops_report(organization_id) if organization_id else None
    report = ops.get("report") if isinstance(ops, dict) else {}
    if not isinstance(report, dict):
        report = {}
    return {
        "product_id": "amicor_moneymaker",
        "connected": True,
        "source": "nova.moneymaker + durable disk ops snapshot",
        "status": report.get("status") or "ready_for_owner_review",
        "discovered_count": report.get("discovered_count", 0),
        "qualified_count": report.get("qualified_count", 0),
        "actual_revenue_cents": report.get("actual_revenue_cents", 0),
        "verified_test_revenue_cents": report.get("verified_test_revenue_cents", 0),
        "simulated_revenue_cents": report.get("simulated_revenue_cents", 0),
        "refunded_cents": report.get("refunded_cents", 0),
        "live_settled_revenue_cents": report.get("live_settled_revenue_cents"),
        "mix_simulated_into_test": False,
        "mix_test_into_actual": False,
        "mix_simulated_into_actual": False,
        "stripe_live_authorized": False,
        "automatic_outreach_authorized": False,
        "customer_charged_live": False,
        "fabricated": False,
        "operations_linked": bool(ops),
        "operations_received_at": (ops or {}).get("received_at"),
        "operations": report or None,
        "bidirectional": bool(ops),
        "commercial_sale": "OWNER_GATED",
        "growth_catalog_connected": True,
        "operations_agent_linked": True,
    }
