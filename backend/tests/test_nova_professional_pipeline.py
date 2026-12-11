"""Honesty + character identity + selective revision tests. No LIVE / no paid submit."""

from __future__ import annotations

import os

from app.core.nova.creative_studio.character_identity import (
    amicor_commercial_presenter_profile,
    character_identity_store,
    create_character_profile,
    profiles_consistency_check,
)
from app.core.nova.creative_studio.export import commercial_complete_allowed
from app.core.nova.creative_studio.professional_pipeline import (
    classify_visual_mode,
    honesty_labels_for_class,
    pipeline_audit_report,
    provider_capability_matrix,
)
from app.core.nova.creative_studio.scene_revision import (
    customer_workflow_checklist,
    reorder_scenes,
    revise_scene,
    selective_regenerate_plan,
)


def setup_function() -> None:
    character_identity_store().reset()
    for key in list(os.environ):
        if "LIVE_ENABLED" in key and "NOVA_CREATIVE" in key:
            os.environ[key] = "0"
    os.environ["NOVA_CREATIVE_STRIPE_LIVE_ENABLED"] = "0"
    os.environ["OWNER_APPROVED_LIVE_CHECKOUT"] = "0"


def test_visual_mode_classification_honesty() -> None:
    assert classify_visual_mode("genova_photoreal_plate") == "local_plate_illusion"
    assert classify_visual_mode("local_studio_plate_walk_illusion") == "local_plate_illusion"
    assert classify_visual_mode("local_procedural_character_animation") == "local_procedural"
    labels = honesty_labels_for_class("local_plate_illusion")
    assert labels["realistic_human_performance"] is False
    assert labels["real_motion"] is False
    assert labels["provider_cinematic"] is False


def test_plate_and_procedural_never_commercial_complete() -> None:
    for mode in (
        "local_studio_plate_walk_illusion",
        "local_procedural_character_animation",
        "illustrated_fallback",
    ):
        meta = {
            "pipeline": "presenter_30s",
            "presenter_used": True,
            "lip_sync": True,
            "visual_mode": mode,
            "illustrated_fallback": True,
            "true_ai_motion_synthesis": False,
            "real_motion": False,
            "license_status": "GREEN",
            "provider_clearance": True,
            "av_quality_ok": True,
            "commercial_approval_allowed": True,
            "lip_sync_verified": True,
            "caption_alignment_ok": True,
            "sync_timing_ok": True,
            "lip_sync_evidence_source": "AUDIO_RMS_FROM_MEDIA",
            "mouth_envelope": [0.1] * 10,
            "rms_envelope": [0.1] * 10,
        }
        assert commercial_complete_allowed(meta) is False


def test_provider_matrix_keeps_live_off() -> None:
    matrix = provider_capability_matrix()
    assert matrix["paid_provider_charges"] is False
    assert matrix["live_customer_payments"] is False
    assert matrix["available_paid_providers"] == []
    audit = pipeline_audit_report()
    assert "local_substitute_stages" in audit
    assert "character_animation" in audit["local_substitute_stages"]


def test_character_profile_crud_and_consistency() -> None:
    store = character_identity_store()
    a = create_character_profile(
        "owner-1",
        {
            "name": "Maya",
            "appearance": "sharp features",
            "clothing": "midnight coat",
            "voice": "coral",
            "physical_characteristics": "tall",
        },
    )
    b = create_character_profile(
        "owner-1",
        {
            "name": "Eli",
            "appearance": "calm eyes",
            "clothing": "charcoal suit",
            "voice": "ash",
            "physical_characteristics": "broad shoulders",
        },
    )
    assert store.get(a.id, "owner-1") is not None
    assert store.get(a.id, "other") is None
    store.attach_to_project(a.id, "owner-1", "proj_1")
    assert "proj_1" in store.get(a.id, "owner-1").project_ids
    check = profiles_consistency_check([a, b])
    assert check["ok"] is True
    assert check["has_clothing"] is True
    presenter = amicor_commercial_presenter_profile()
    assert "African-American" in presenter.appearance
    assert "navy" in presenter.clothing.lower()


def test_selective_scene_revision_preserves_siblings() -> None:
    scenes = [
        {"id": "s1", "dialogue": "One", "status": "APPROVED"},
        {"id": "s2", "dialogue": "Two", "status": "APPROVED"},
        {"id": "s3", "dialogue": "Three", "status": "APPROVED"},
    ]
    updated = revise_scene(scenes[1], {"dialogue": "Two revised", "voice": "nova"})
    assert updated["dialogue"] == "Two revised"
    assert updated["status"] == "NEEDS_REGENERATE"
    assert updated["revision"]["full_production_regenerate"] is False
    reordered = reorder_scenes(scenes, ["s3", "s1", "s2"])
    assert [s["id"] for s in reordered] == ["s3", "s1", "s2"]
    plan = selective_regenerate_plan(
        [scenes[0], updated, scenes[2]],
        regenerate_ids=["s2"],
    )
    assert plan["regenerate_scene_ids"] == ["s2"]
    assert "s1" in plan["preserve_scene_ids"]
    assert plan["full_production_regenerate"] is False
    checklist = customer_workflow_checklist()
    assert checklist["cursor_or_chatgpt_required"] is False
    assert "export_and_download" in checklist["steps"]
