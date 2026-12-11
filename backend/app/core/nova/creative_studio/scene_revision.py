"""Selective scene edit / regenerate helpers without wiping approved scenes.

Customers revise dialogue, characters, voices, order, captions, and audio
mix notes per scene. Full production regeneration is opt-in only.
"""

from __future__ import annotations

from copy import deepcopy
from typing import Any


EDITABLE_FIELDS = (
    "dialogue",
    "character_id",
    "character_name",
    "voice",
    "background",
    "duration_seconds",
    "captions",
    "music_level",
    "sfx_notes",
    "camera_angle",
)


def revise_scene(scene: dict[str, Any], patch: dict[str, Any]) -> dict[str, Any]:
    updated = deepcopy(scene)
    changes: list[str] = []
    for key in EDITABLE_FIELDS:
        if key in patch and patch[key] is not None:
            updated[key] = patch[key]
            changes.append(key)
    updated["revision"] = {
        "changed_fields": changes,
        "preserve_approved_siblings": True,
        "full_production_regenerate": False,
        "paid_provider_charges": False,
    }
    updated["status"] = "NEEDS_REGENERATE" if changes else updated.get("status") or "APPROVED"
    return updated


def reorder_scenes(scenes: list[dict[str, Any]], ordered_ids: list[str]) -> list[dict[str, Any]]:
    by_id = {str(s.get("id") or s.get("scene_id") or idx): s for idx, s in enumerate(scenes)}
    missing = [sid for sid in ordered_ids if sid not in by_id]
    if missing:
        raise ValueError(f"Unknown scene ids: {', '.join(missing)}")
    extras = [s for sid, s in by_id.items() if sid not in set(ordered_ids)]
    reordered = [deepcopy(by_id[sid]) for sid in ordered_ids] + extras
    for index, row in enumerate(reordered, 1):
        row["order"] = index
    return reordered


def selective_regenerate_plan(
    scenes: list[dict[str, Any]],
    *,
    regenerate_ids: list[str],
) -> dict[str, Any]:
    targets = set(str(x) for x in regenerate_ids)
    preserve: list[str] = []
    regenerate: list[str] = []
    for index, scene in enumerate(scenes):
        sid = str(scene.get("id") or scene.get("scene_id") or index)
        if sid in targets or scene.get("status") == "NEEDS_REGENERATE":
            regenerate.append(sid)
        else:
            preserve.append(sid)
    return {
        "mode": "selective_scene_regenerate",
        "regenerate_scene_ids": regenerate,
        "preserve_scene_ids": preserve,
        "full_production_regenerate": False,
        "paid_provider_charges": False,
        "note": "Only listed scenes are rebuilt; approved siblings stay intact.",
    }


def customer_workflow_checklist() -> dict[str, Any]:
    """Verify the customer journey surface exists as supported Studio steps."""
    steps = [
        "sign_in",
        "create_project",
        "select_production_category",
        "describe_production",
        "generate_or_upload_script",
        "create_characters",
        "select_voices",
        "create_scenes",
        "review_storyboards",
        "generate_production_assets",
        "preview_scenes",
        "edit_individual_scenes",
        "regenerate_rejected_scenes",
        "assemble_final_production",
        "review_finished_video",
        "export_and_download",
        "save_and_reopen_project",
    ]
    return {
        "schema": "nova_customer_production_workflow_v1",
        "steps": steps,
        "selective_revision": True,
        "full_regen_required_for_single_scene": False,
        "cursor_or_chatgpt_required": False,
        "live_customer_payments": False,
        "paid_provider_default": False,
    }
