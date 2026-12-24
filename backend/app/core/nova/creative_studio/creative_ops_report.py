"""Lightweight Creative Studio ops snapshot on the existing Render disk.

Mirrors the Growth ops-report disk pattern under /data/onboarding_docs without
new infrastructure. Used for Enterprise Dashboard / Central Intelligence sync.
"""

from __future__ import annotations

import json
import os
import tempfile
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

try:
    import fcntl
except ImportError:  # pragma: no cover - non-POSIX fallback
    fcntl = None  # type: ignore[assignment]

_STORE_LOCK = threading.Lock()


def _persist_path() -> Path:
    configured = str(os.getenv("NOVA_CREATIVE_OPS_REPORT_PATH") or "").strip()
    if configured:
        return Path(configured)
    if Path("/data/onboarding_docs").is_dir():
        return Path("/data/onboarding_docs/nova_creative_ops_status.json")
    return Path(tempfile.gettempdir()) / "nova_creative_ops_status.json"


def _read_records(path: Path) -> dict[str, dict[str, Any]]:
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    if not isinstance(data, dict):
        return {}
    if "report" in data and isinstance(data.get("organization_id"), str):
        stored_org = str(data.get("organization_id") or "").strip()
        return {stored_org: data} if stored_org else {}
    return {
        str(k).strip(): v
        for k, v in data.items()
        if str(k).strip() and isinstance(v, dict) and isinstance(v.get("report"), dict)
    }


def store_creative_ops_report(organization_id: str | None, report: dict[str, Any]) -> dict[str, Any]:
    path = _persist_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    org_id = (
        str(organization_id or "").strip()
        or str(os.getenv("AMICOR_DEFAULT_ORG_ID") or "AMICOR-DEFAULT").strip()
        or "AMICOR-DEFAULT"
    )
    payload = {
        "organization_id": org_id,
        "received_at": datetime.now(timezone.utc).isoformat(),
        "report": report,
        "source": "nova_creative_studio",
    }
    lock_path = path.with_suffix(path.suffix + ".lock")
    with _STORE_LOCK:
        with lock_path.open("a+", encoding="utf-8") as lock_file:
            if fcntl is not None:
                fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
            try:
                records = _read_records(path)
                records[org_id] = payload
                serialized = json.dumps(records, indent=2, sort_keys=True)
                tmp_path: str | None = None
                try:
                    with tempfile.NamedTemporaryFile(
                        mode="w",
                        encoding="utf-8",
                        dir=path.parent,
                        prefix=f".{path.name}.",
                        suffix=".tmp",
                        delete=False,
                    ) as tmp_file:
                        tmp_path = tmp_file.name
                        tmp_file.write(serialized)
                        tmp_file.flush()
                        os.fsync(tmp_file.fileno())
                    os.replace(tmp_path, path)
                    tmp_path = None
                finally:
                    if tmp_path is not None:
                        try:
                            os.unlink(tmp_path)
                        except OSError:
                            pass
            finally:
                if fcntl is not None:
                    fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)
    return payload


def get_creative_ops_report(organization_id: str | None = None) -> dict[str, Any] | None:
    records = _read_records(_persist_path())
    if not records:
        return None
    requested_org = str(organization_id or "").strip()
    if requested_org:
        return records.get(requested_org)
    return max(records.values(), key=lambda row: str(row.get("received_at") or ""))


def clear_creative_ops_reports_for_tests() -> None:
    """Test helper: wipe the configured Creative ops-report file."""
    path = _persist_path()
    lock_path = path.with_suffix(path.suffix + ".lock")
    with _STORE_LOCK:
        for candidate in (path, lock_path):
            try:
                if candidate.is_file():
                    candidate.unlink()
            except OSError:
                pass


def build_creative_status_strip(*, media: dict[str, Any] | None = None) -> dict[str, Any]:
    from app.core.nova.creative_studio.flags import creative_guardrails
    from app.core.nova.creative_studio.media_durability import media_storage_status

    guardrails = creative_guardrails()
    media_status = media or media_storage_status()
    try:
        from app.core.nova.creative_studio.conversion_tracking import conversion_summary

        interactive = conversion_summary()
    except Exception:
        interactive = {"total_clicks": 0, "by_intent": {}}
    return {
        "product_id": "creative_studio",
        "name": "AMICOR Creative Studio",
        "status": "prepare_only",
        "commercial_sale": "BLOCKED",
        "free_walking_assemble_seconds": [15, 30, 60],
        "free_walking_assemble_is_preview_only": True,
        "genuine_motion_available_without_spend": False,
        "paid_photoreal_motion": "owner_approval_required",
        "media_durable": bool(media_status.get("durable")),
        "media_root": media_status.get("media_root"),
        "owner_approval_required": True,
        "publish_ready": False,
        "external_publishing": False,
        "paid_advertising": False,
        "interactive_commercial": {
            "player_overlays": True,
            "burned_mp4_text_clickable": False,
            "default_website": "https://getamicor.com/",
            "conversion_summary": interactive,
        },
        "capability_labels": guardrails.get("CAPABILITY_LABELS"),
        "soundtrack_mix_ducking": True,
        "original_soundtrack_implemented": False,
        "still_preview_is_not_genuine_motion": True,
        "owner_visual_review": "failed",
        "commercial_approved": False,
        "five_second_walking_talking_accepted": True,
        "five_second_checksum_sha256": "f3ad41b6c86ce3c1e6a0676459617dd5dc5296943f0159148b629974ddf50192",
        "full_length_commercial_accepted": False,
        "thirty_second_commercial_blocked": True,
        "production_sequence": [
            "script",
            "narration",
            "character_reference",
            "storyboard",
            "motion",
            "lip_synchronization",
            "audio_mixing",
            "captions",
            "quality_verification",
            "owner_approval",
        ],
        "growth_preserved": True,
        "jobs_channel": "/api/nova/creative/projects/{project_id} (jobs[])",
        "owner_preview": "/api/nova/creative/projects/{project_id}/assets/{asset_id}/owner-preview",
    }


def build_creative_production_cost_report(
    organization_id: str | None,
    *,
    scene_count: int = 6,
    duration_target: int = 30,
) -> dict[str, Any]:
    """Tenant-scoped sandbox production status and planning-only cost report."""
    from app.core.nova.creative_studio.commercial_rights import commercial_release_cost_quote
    from app.core.nova.creative_studio.genuine_motion import estimate_genuine_commercial_usd, genuine_motion_readiness
    from app.core.nova.creative_studio.preflight import quote_project_render

    org_id = str(organization_id or "").strip() or "AMICOR-DEFAULT"
    quote = quote_project_render(scene_count=scene_count, duration_target=duration_target)
    genuine = genuine_motion_readiness()
    ops = get_creative_ops_report(org_id)
    return {
        "organization_id": org_id,
        "tenant_scoped": True,
        "sandbox": True,
        "product_id": "creative_studio",
        "production_status": "prepare_only",
        "ops_report_present": bool(ops and isinstance(ops.get("report"), dict)),
        "planning_quote": {
            "quote_kind": quote.get("quote_kind"),
            "estimated_total_usd": quote.get("estimated_total_usd"),
            "currency": quote.get("currency"),
            "line_items": quote.get("line_items"),
            "paid_render_allowed": False,
            "purchasing_enabled": False,
            "auto_top_up": False,
        },
        "genuine_motion_estimate": genuine.get("estimate"),
        "genuine_motion_billable_allowed": False,
        "live_flags_honored_off": True,
        "stripe_live_authorized": False,
        "external_publishing_authorized": False,
        "still_preview_is_not_genuine_motion": True,
        "visual_styles": ["photorealistic", "cartoon"],
        "unified_visual_production": True,
        "cost_source": "existing_sandbox_preflight_and_genuine_motion_planning_rates",
        "commercial_release_cost": commercial_release_cost_quote(),
        "revenue_classification": "synthetic_test_not_actual_revenue",
        "actual_revenue_usd": 0.0,
        "licensing_gate": "customer_delivery_blocked_until_narration_and_soundtrack_rights_are_verified",
    }
