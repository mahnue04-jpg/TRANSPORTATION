"""Nova AI Creative Director — modes, plans, next-action, button audit, stages.

No paid providers, no LIVE Stripe, no publish.
"""
from __future__ import annotations

import pytest

from app.core.nova.creative_studio.creative_director import (
    BUTTON_AUDIT,
    build_production_plan,
    build_project_context,
    director_turn,
    list_button_audit,
    plan_stage_execution,
    recommend_next_action,
)


def test_production_modes_and_button_audit_cover_journey_controls():
    audit = list_button_audit()
    assert audit["count"] >= 15
    ids = {row["button_id"] for row in audit["buttons"]}
    for required in (
        "project-create-btn",
        "creative-director-apply-plan",
        "creative-director-execute-stage",
        "build-walking-presenter",
        "build-walking-commercial-30s",
        "submit-first-shot",
        "studio-assistant-send",
    ):
        assert required in ids
    assert audit["paid_generation_authorized"] is False
    paid = [row for row in BUTTON_AUDIT if row["paid"] is True]
    assert paid and all(row["button_id"] == "submit-first-shot" for row in paid)


def test_production_plan_from_commercial_description():
    plan = build_production_plan(
        description="Create a 30-second AMICOR Nova commercial for local service buyers with a clear CTA.",
        mode="guided_studio",
        brand_name="AMICOR",
    )
    assert plan["status"] == "EDITABLE_DRAFT"
    assert plan["duration_seconds"] == 30
    assert plan["content_mode"] in {"faceless", "presenter", "education", "drama"}
    assert len(plan["scenes"]) >= 4
    assert plan["quality_requirements"]["media_backed_validation"] is True
    assert plan["quality_requirements"]["synthetic_fixture_not_acceptance"] is True
    assert plan["paid_generation_authorized"] is False
    assert plan["next_action"]["highlight_button_id"] == "creative-director-apply-plan"


def test_drama_and_social_hints_choose_format():
    drama = build_production_plan(
        description="Write a short drama movie scene about two founders resolving a conflict at midnight.",
        mode="professional_studio",
    )
    assert drama["content_mode"] == "drama"
    social = build_production_plan(
        description="Make a 15-second social media video that teaches owners how to clear paperwork.",
        mode="automatic_studio",
    )
    assert social["duration_seconds"] == 15
    assert social["content_mode"] in {"education", "faceless", "presenter"}


def test_next_action_progresses_through_customer_journey():
    empty = recommend_next_action(context={}, mode="guided_studio")
    assert empty["stage"] == "create_project"
    assert empty["highlight_button_id"] == "project-create-btn"

    needs_script = recommend_next_action(
        context={
            "project_id": "proj-1",
            "script_present": False,
            "scene_count": 0,
            "duration_seconds": 30,
            "timeline": {"video_count": 0, "interrupted_jobs": 0},
            "actors": {"presenter_images": 0},
            "narration": {},
            "production_status": {},
        },
        mode="guided_studio",
    )
    assert needs_script["stage"] == "plan_production"

    has_script = recommend_next_action(
        context={
            "project_id": "proj-1",
            "script_present": True,
            "scene_count": 0,
            "duration_seconds": 30,
            "timeline": {"video_count": 0, "interrupted_jobs": 0},
            "actors": {"presenter_images": 1},
            "narration": {},
            "production_status": {},
        },
        mode="automatic_studio",
    )
    assert has_script["stage"] == "local_5s_preview"
    assert has_script["automatic_execution_allowed"] is True

    quality_block = recommend_next_action(
        context={
            "project_id": "proj-1",
            "script_present": True,
            "scene_count": 6,
            "duration_seconds": 30,
            "timeline": {"video_count": 1, "interrupted_jobs": 0},
            "actors": {"presenter_images": 1},
            "narration": {"lip_sync_verified": False},
            "production_status": {"av_quality_ok": False},
        },
        mode="professional_studio",
    )
    assert quality_block["stage"] == "media_quality_gate"


def test_paid_stage_requires_exact_owner_phrase():
    blocked = plan_stage_execution(
        stage="short_real_video_acceptance",
        context={"project_id": "proj-1"},
    )
    assert blocked["status"] == "BLOCKED"
    assert "OWNER_APPROVAL_PHRASE_REQUIRED" in blocked["blockers"]
    assert blocked["paid_generation_authorized"] is False

    ready = plan_stage_execution(
        stage="short_real_video_acceptance",
        context={"project_id": "proj-1"},
        owner_approval_phrase=(
            "Approve one five-second Creative Studio generation at or below "
            "$1.00 USD on staging only"
        ),
    )
    assert ready["status"] == "READY"
    assert ready["provider_submission_authorized"] is True
    assert ready["publication_authorized"] is False


def test_director_turn_builds_plan_and_highlights_control():
    context = build_project_context()
    turn = director_turn(
        message="Help me plan a 30-second AMICOR commercial for operations owners.",
        mode="guided_studio",
        context=context,
        allow_model=False,
    )
    assert turn["mode"] == "guided_studio"
    assert turn["model_called"] is False
    assert turn["paid_generation_authorized"] is False
    assert turn["production_plan"] is not None
    assert turn["highlight_button_id"]
    assert "Creative Director" in turn["reply"] or "Director" in turn["reply"]


def test_invalid_mode_rejected():
    with pytest.raises(ValueError):
        recommend_next_action(context={}, mode="chaos_mode")
