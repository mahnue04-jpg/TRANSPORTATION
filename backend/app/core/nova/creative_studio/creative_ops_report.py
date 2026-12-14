"""Lightweight Creative Studio ops snapshot on the existing Render disk.

Mirrors the Growth ops-report disk pattern under /data/onboarding_docs without
new infrastructure. Used for Enterprise Dashboard / Central Intelligence sync.
"""

from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def _persist_path() -> Path:
    configured = str(os.getenv("NOVA_CREATIVE_OPS_REPORT_PATH") or "").strip()
    if configured:
        return Path(configured)
    if Path("/data/onboarding_docs").is_dir():
        return Path("/data/onboarding_docs/nova_creative_ops_status.json")
    return Path(tempfile.gettempdir()) / "nova_creative_ops_status.json"


def store_creative_ops_report(organization_id: str, report: dict[str, Any]) -> dict[str, Any]:
    path = _persist_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "organization_id": str(organization_id),
        "received_at": datetime.now(timezone.utc).isoformat(),
        "report": report,
        "source": "nova_creative_studio",
    }
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
    tmp.replace(path)
    return payload


def get_creative_ops_report(organization_id: str | None = None) -> dict[str, Any] | None:
    path = _persist_path()
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    if organization_id and str(data.get("organization_id") or "") not in {"", str(organization_id)}:
        # Single-tenant AMICOR disk file — still return when org matches default/empty.
        if str(organization_id) not in {"AMICOR-DEFAULT", str(data.get("organization_id") or "")}:
            return data
    return data if isinstance(data, dict) else None


def build_creative_status_strip(*, media: dict[str, Any] | None = None) -> dict[str, Any]:
    from app.core.nova.creative_studio.flags import creative_guardrails
    from app.core.nova.creative_studio.media_durability import media_storage_status

    guardrails = creative_guardrails()
    media_status = media or media_storage_status()
    return {
        "product_id": "creative_studio",
        "name": "AMICOR Nova Creative Studio",
        "status": "prepare_only",
        "commercial_sale": "BLOCKED",
        "free_walking_assemble_seconds": [15, 30, 60],
        "paid_photoreal_motion": "owner_approval_required",
        "media_durable": bool(media_status.get("durable")),
        "media_root": media_status.get("media_root"),
        "owner_approval_required": True,
        "publish_ready": False,
        "external_publishing": False,
        "capability_labels": guardrails.get("CAPABILITY_LABELS"),
        "growth_preserved": True,
        "jobs_channel": "/api/nova/creative/projects/{project_id} (jobs[])",
        "owner_preview": "/api/nova/creative/projects/{project_id}/assets/{asset_id}/owner-preview",
    }
