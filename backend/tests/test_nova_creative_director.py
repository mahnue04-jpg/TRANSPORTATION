"""Nova AI Creative Director — modes, plans, next-action, button audit, stages.

No paid providers, no LIVE Stripe, no publish.
"""
from __future__ import annotations

import pytest

from pathlib import Path

from app.core.nova.creative_studio.creative_director import (
    AUTOMATIC_SAFE_STAGES,
    BUTTON_AUDIT,
    audit_workspace_buttons,
    build_production_plan,
    build_project_context,
    director_turn,
    list_button_audit,
    plan_automatic_studio_run,
    plan_stage_execution,
    prepare_selective_scene_regeneration,
    recommend_next_action,
    validate_production_journeys,
)


def test_production_modes_and_button_audit_cover_journey_controls():
    audit = list_button_audit()
    assert audit["count"] >= 35
    ids = {row["button_id"] for row in audit["buttons"]}
    for required in (
        "project-create-btn",
        "creative-director-apply-plan",
        "creative-director-execute-stage",
        "creative-director-auto-run",
        "creative-director-import-growth",
        "creative-director-regen-scene",
        "build-walking-presenter",
        "build-walking-commercial-30s",
        "submit-first-shot",
        "studio-assistant-send",
        "action-script",
        "drama-plan",
        "genova-upload-image",
    ):
        assert required in ids
    assert audit["paid_generation_authorized"] is False
    assert "local_5s_preview" in audit["automatic_safe_stages"]
    paid = [row for row in BUTTON_AUDIT if row["paid"] is True]
    assert any(row["button_id"] == "submit-first-shot" for row in paid)
    assert all(row["button_id"] not in {
        "build-walking-presenter",
        "creative-director-auto-run",
        "creative-director-import-growth",
    } for row in paid)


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


def test_approve_presenter_maps_to_genova_upload():
    mapped = plan_stage_execution(
        stage="approve_presenter",
        context={"project_id": "proj-1"},
    )
    assert mapped["status"] == "READY"
    assert mapped["button_id"] == "genova-upload-image"
    assert mapped["target"]["path"] == "#genova-upload-image"


def test_automatic_studio_runs_only_safe_prepare_stages():
    context = {
        "project_id": "proj-1",
        "script_present": True,
        "scene_count": 0,
        "duration_seconds": 30,
        "timeline": {"video_count": 0, "interrupted_jobs": 0},
        "actors": {"presenter_images": 1},
        "narration": {},
        "production_status": {},
    }
    blocked_mode = plan_automatic_studio_run(context=context, mode="guided_studio")
    assert blocked_mode["status"] == "BLOCKED"
    assert "AUTOMATIC_MODE_REQUIRED" in blocked_mode["blockers"]

    ready = plan_automatic_studio_run(context=context, mode="automatic_studio")
    assert ready["status"] == "READY"
    assert ready["paid_generation_authorized"] is False
    assert ready["publication_authorized"] is False
    assert ready["max_stages_per_invocation"] == 1
    assert ready["next_action"]["stage"] in AUTOMATIC_SAFE_STAGES
    assert ready["auto_click_button_id"] == "build-walking-presenter"

    paid_context = {
        **context,
        "timeline": {"video_count": 1, "interrupted_jobs": 0},
        "narration": {"lip_sync_verified": True},
        "production_status": {
            "av_quality_ok": True,
            "commercial_approval_allowed": True,
        },
    }
    # Export prepare is safe; still not publish.
    export_run = plan_automatic_studio_run(context=paid_context, mode="automatic_studio")
    assert export_run["publication_authorized"] is False
    assert export_run["paid_generation_authorized"] is False


def test_selective_scene_regeneration_is_prepare_only():
    blocked = prepare_selective_scene_regeneration(context={})
    assert blocked["status"] == "BLOCKED"
    ready = prepare_selective_scene_regeneration(
        context={
            "project_id": "proj-1",
            "scenes": [{"index": 1, "heading": "Hook"}],
        },
        scene_index=1,
    )
    assert ready["status"] == "READY_FOR_OWNER_REVIEW"
    assert ready["paid_generation_authorized"] is False
    assert ready["provider_submission_authorized"] is False
    assert ready["quality_requirements"]["media_backed_validation"] is True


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


def test_production_journeys_reach_owner_review_for_all_modes():
    report = validate_production_journeys()
    assert report["status"] == "PASS"
    assert report["paid_generation_authorized"] is False
    for mode in ("automatic_studio", "guided_studio", "professional_studio"):
        journey = report["journeys"][mode]
        assert journey["reaches_owner_review"] is True
        assert journey["includes_acceptance_prepare"] is True
        assert journey["includes_commercial_prepare"] is True
        assert journey["includes_exports_prepare"] is True
        assert journey["never_authorizes_paid_generation"] is True


def test_workspace_button_audit_finds_director_controls():
    root = Path(__file__).resolve().parents[1] / "static" / "nova-creative"
    html = (root / "index.html").read_text(encoding="utf-8")
    javascript = "\n".join(
        (root / name).read_text(encoding="utf-8")
        for name in ("creative.js", "calendar.js", "director.js")
    )
    audit = audit_workspace_buttons(html=html, javascript=javascript)
    assert "creative-director-short-acceptance" not in audit["missing_html_ids"]
    assert "creative-director-commercial-30s" not in audit["missing_html_ids"]
    assert "creative-director-exports" not in audit["missing_html_ids"]
    assert audit["ok"] is True


def test_quality_ready_path_recommends_short_acceptance_before_exports():
    action = recommend_next_action(
        context={
            "project_id": "proj-1",
            "script_present": True,
            "scene_count": 6,
            "duration_seconds": 30,
            "timeline": {"video_count": 1, "interrupted_jobs": 0},
            "actors": {"presenter_images": 1},
            "narration": {"lip_sync_verified": True},
            "production_status": {
                "av_quality_ok": True,
                "commercial_approval_allowed": True,
            },
        },
        mode="guided_studio",
    )
    assert action["stage"] == "short_acceptance_prepare"
    assert action["highlight_button_id"] == "creative-director-short-acceptance"


def test_growth_package_attaches_to_editable_director_plan():
    from app.core.nova.creative_studio.growth_creative_bridge import (
        build_commercial_brief_from_growth,
    )

    package = {
        "owner_approved": True,
        "status": "READY_FOR_CREATIVE_OWNER_REVIEW",
        "creative_brief_request": {
            "topic": "Convert website audit findings into booked demos",
            "objective": "Supervised 30s Growth commercial",
            "duration_target": 30,
            "cta": "Request a supervised Nova Growth review",
        },
        "seo_recommendations": [{"title": "Clarify service pages"}],
        "article_briefs": [{"title": "Local trust content outline"}],
        "marketing_calendar": [{"day": 1, "task": "Publish audit summary"}],
        "site_url": "https://example.com",
        "paid_generation_authorized": False,
        "publication_authorized": False,
    }
    bridge = build_commercial_brief_from_growth(
        growth_package=package, owner_approved=True
    )
    assert bridge["status"].startswith("READY")
    assert bridge["nci_summary"]["paid_execution_authorized"] is False
    plan = build_production_plan(
        description=f"{bridge['brief']['topic']}. {bridge['brief']['narration']}",
        mode="automatic_studio",
        duration_seconds=30,
        growth_package=package,
    )
    assert plan["growth_strategy_attached"] is True
    assert plan["paid_generation_authorized"] is False
    assert plan["publication_authorized"] is False
    assert plan["next_action"]["highlight_button_id"] == "creative-director-apply-plan"
