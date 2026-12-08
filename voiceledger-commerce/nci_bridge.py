"""Nova Central Intelligence–compatible event reporter for VoiceLedger commerce.

Emits the same field shape as ``NovaOperationalEvent`` so operators can ingest
verified delivery/entitlement activity into Nova Central Intelligence without
live payments. Never prints secrets. Commercial sale remains BLOCKED.
"""
from __future__ import annotations

import json
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from staging_runtime import COMMERCIAL_SALE

SOURCE = "nova.voiceledger_commerce"


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def build_event(
    *,
    event_type: str,
    session_id: str | None = None,
    detail: dict[str, Any] | None = None,
    severity: str = "info",
) -> dict[str, Any]:
    safe_detail = dict(detail or {})
    for banned in (
        "token",
        "secret",
        "api_key",
        "password",
        "authorization",
        "access_key",
        "d1_token",
    ):
        safe_detail.pop(banned, None)
    return {
        "event_id": f"vl-{uuid.uuid4().hex[:16]}",
        "event_type": event_type,
        "severity": severity,
        "source": SOURCE,
        "timestamp": _utc_now_iso(),
        "correlation_id": session_id,
        "operational_context": {
            "product": "voiceledger_pro",
            "session_id": session_id,
            "commercial_sale": COMMERCIAL_SALE,
            "live_payments": False,
            "values_exposed": False,
            "verified": True,
            "detail": safe_detail,
        },
        "recommended_action": "Owner review delivery entitlement in staging validation only.",
        "recovery_hint": "Use recovery.py with an operator review reference.",
        "replay_safe": True,
        "websocket_compatible": True,
    }


def report_path() -> Path | None:
    raw = (os.environ.get("NOVA_NCI_REPORT_PATH") or "").strip()
    if not raw:
        return None
    return Path(raw)


def publish_commerce_event(
    event_type: str,
    *,
    session_id: str | None = None,
    detail: dict[str, Any] | None = None,
    severity: str = "info",
) -> dict[str, Any]:
    """Append one NCI-shaped event to NOVA_NCI_REPORT_PATH when configured."""
    event = build_event(
        event_type=event_type,
        session_id=session_id,
        detail=detail,
        severity=severity,
    )
    path = report_path()
    if path is None:
        event["persisted"] = False
        return event
    path.parent.mkdir(parents=True, exist_ok=True)
    existing: list[dict[str, Any]] = []
    if path.is_file():
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(loaded, list):
                existing = loaded
        except json.JSONDecodeError:
            existing = []
    existing.append(event)
    path.write_text(json.dumps(existing, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    event["persisted"] = True
    event["path"] = str(path)
    return event
