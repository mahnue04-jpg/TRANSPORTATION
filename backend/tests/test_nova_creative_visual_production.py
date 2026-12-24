"""Unified visual-production workflow, identity, honesty, and tenant isolation."""

from __future__ import annotations

import importlib
import os
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.auth import UserContext, get_current_user_context
from app.core.nova.creative_studio.export import genuine_motion_certified
from app.core.nova.creative_studio.router import router
from app.core.nova.creative_studio.service import CreativeStudioService
from app.core.nova.creative_studio.store import CreativeStudioStore
from app.core.nova.creative_studio.visual_production import (
    apply_style_and_identity,
    character_reference,
    generation_blockers,
    normalize_visual_style,
)
from app.core.nova.router import require_nova_access
from app.db.session import get_db


def _owner_client(monkeypatch, service, user_id="owner-visual"):
    holder = {
        "user": UserContext(
            user_id=user_id,
            email=f"{user_id}@example.invalid",
            role="owner",
            organization_id="org-visual",
        )
    }
    studio_router = importlib.import_module("app.core.nova.creative_studio.router")
    monkeypatch.setattr(studio_router, "get_service", lambda db=None: service)
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[require_nova_access] = lambda: None
    app.dependency_overrides[get_current_user_context] = lambda: holder["user"]
    app.dependency_overrides[get_db] = lambda: None
    return TestClient(app), holder


def test_photoreal_and_cartoon_prompts_lock_character_identity():
    photoreal = character_reference(
        name="Genova",
        description="Adult presenter in a navy suit",
        voice="coral",
        visual_style="photorealistic",
    )
    cartoon = character_reference(
        name="Genova",
        description="Adult presenter in a navy suit",
        voice="coral",
        visual_style="cartoon",
    )
    assert photoreal["identity_key"] != cartoon["identity_key"]
    photo_prompt = apply_style_and_identity("Studio portrait", visual_style="photorealistic", character=photoreal)
    cartoon_prompt = apply_style_and_identity("Studio portrait", visual_style="cartoon", character=cartoon)
    assert "Photorealistic" in photo_prompt
    assert "Not cartoon" in photo_prompt
    assert "cartoon illustration" in cartoon_prompt
    assert "Not photorealistic" in cartoon_prompt
    assert photoreal["identity_key"] in photo_prompt
    assert cartoon["genuine_generation"] is False
    with pytest.raises(ValueError):
        normalize_visual_style("oil-paint")


def test_visual_status_reports_blockers_without_paid_generation(monkeypatch):
    monkeypatch.delenv("NOVA_CREATIVE_IMAGE_LIVE_ENABLED", raising=False)
    monkeypatch.delenv("NOVA_CREATIVE_VIDEO_LIVE_ENABLED", raising=False)
    monkeypatch.delenv("NOVA_CREATIVE_KLING_LIVE_ENABLED", raising=False)
    service = CreativeStudioService(CreativeStudioStore())
    client, _holder = _owner_client(monkeypatch, service)
    response = client.get("/api/nova/creative/visual-production/status")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["genuine_stills_available_without_spend"] is False
    assert body["genuine_motion_available_without_spend"] is False
    assert body["purchases_credits"] is False
    capabilities = {row["capability"] for row in body["blockers"]}
    assert "prompt_to_original_image" in capabilities
    assert "image_to_video_5s" in capabilities
    assert "two_character_animation" in capabilities
    assert body["inventory"]["live_generation_invoked"] is False
    html = (Path(__file__).resolve().parents[1] / "static/nova-creative/index.html").read_text(encoding="utf-8")
    js = (Path(__file__).resolve().parents[1] / "static/nova-creative/creative.js").read_text(encoding="utf-8")
    assert 'id="visual-production-form"' in html
    assert "photorealistic" in html and "cartoon" in html
    assert "/visual-production" in js
    assert "Preview files are not genuine generation" in js


def test_unified_workflow_plans_preview_and_rejects_foreign_delivery(monkeypatch, tmp_path):
    pytest.importorskip("edge_tts")
    monkeypatch.setenv("NOVA_CREATIVE_MEDIA_DIR", str(tmp_path))
    monkeypatch.setenv("NOVA_CREATIVE_MEDIA_PUBLIC_PREFIX", "/media/nova-creative")
    monkeypatch.delenv("NOVA_CREATIVE_IMAGE_LIVE_ENABLED", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    service = CreativeStudioService(CreativeStudioStore())
    project = service.create_project(
        "owner-visual",
        {"title": "Visual batch", "project_type": "short_video", "platform": "TikTok", "duration_target": 15},
    )
    other = service.create_project(
        "owner-other",
        {"title": "Other", "project_type": "short_video", "platform": "TikTok", "duration_target": 15},
    )
    client, holder = _owner_client(monkeypatch, service)
    planned = client.post(
        f"/api/nova/creative/projects/{project['id']}/visual-production",
        json={
            "visual_style": "cartoon",
            "character_name": "Genova",
            "character_description": "Adult cartoon presenter with a navy jacket and consistent face",
            "character_voice": "coral",
            "duration_seconds": 15,
            "assemble_preview": False,
        },
    )
    assert planned.status_code == 200, planned.text
    plan_body = planned.json()
    assert plan_body["visual_style"] == "cartoon"
    assert plan_body["preview_only"] is True
    assert plan_body["genuine_generation"] is False
    assert plan_body["genuine_motion_certified"] is False
    assert plan_body["paid_provider_charges"] is False
    scenes = ((plan_body.get("steps") or {}).get("storyboard") or {}).get("scenes") or []
    assert scenes
    assert all(plan_body["character"]["identity_key"] in str(scene.get("visual_prompt") or "") for scene in scenes)
    image_step = (plan_body.get("steps") or {}).get("image") or {}
    assert image_step.get("genuine_generation") is not True
    assert ((image_step.get("provider") or {}).get("asset_generated") is not True)

    rendered = client.post(
        f"/api/nova/creative/projects/{project['id']}/visual-production",
        json={
            "visual_style": "photorealistic",
            "character_name": "Genova",
            "character_description": "Adult photoreal presenter with a navy jacket and consistent face",
            "character_voice": "coral",
            "duration_seconds": 15,
            "assemble_preview": True,
        },
    )
    assert rendered.status_code == 200, rendered.text
    body = rendered.json()
    assert body["still_preview"] is True
    assert body["commercial_approval"] is False
    delivery = body.get("delivery") or {}
    assert delivery.get("authenticated") is True
    assert delivery.get("download_url", "").startswith("/api/nova/creative/projects/")
    export_check = ((body.get("steps") or {}).get("export_validation") or {})
    assert export_check.get("genuine_motion_certified") is False
    assert export_check.get("commercial_approval") is False

    download = client.get(delivery["download_url"])
    assert download.status_code == 200
    assert download.headers["content-type"].startswith("video/")

    holder["user"] = UserContext(
        user_id="owner-other",
        email="owner-other@example.invalid",
        role="owner",
        organization_id="org-other",
    )
    foreign = client.get(delivery["download_url"])
    assert foreign.status_code == 404
    stolen = client.post(
        f"/api/nova/creative/projects/{other['id']}/visual-production",
        json={
            "visual_style": "photorealistic",
            "character_name": "Genova",
            "character_description": "Adult presenter",
            "duration_seconds": 15,
            "assemble_preview": False,
        },
    )
    # Other owner can run only on a project they own; this project belongs to owner-other.
    assert stolen.status_code == 200
    foreign_project = client.post(
        f"/api/nova/creative/projects/{project['id']}/visual-production",
        json={
            "visual_style": "photorealistic",
            "character_name": "Genova",
            "character_description": "Adult presenter",
            "duration_seconds": 15,
            "assemble_preview": False,
        },
    )
    assert foreign_project.status_code == 404


def test_job_poll_does_not_claim_lipsync_for_preview_assemble(monkeypatch, tmp_path):
    pytest.importorskip("edge_tts")
    monkeypatch.setenv("NOVA_CREATIVE_MEDIA_DIR", str(tmp_path))
    monkeypatch.setenv("NOVA_CREATIVE_MEDIA_PUBLIC_PREFIX", "/media/nova-creative")
    service = CreativeStudioService(CreativeStudioStore())
    project = service.create_project(
        "owner-visual",
        {"title": "Preview poll", "project_type": "short_video", "platform": "TikTok", "duration_target": 15},
    )
    service.generate_storyboard("owner-visual", project["id"])
    service._save_text_asset(
        owner_id="owner-visual",
        project_id=project["id"],
        kind="presenter_script",
        title="Short commercial script",
        content="Meet AMICOR. Growth Agent plans marketing. Explore AMICOR at getamicor.com.",
        status="GENERATED",
    )
    rendered = service.render_walking_commercial("owner-visual", project["id"], duration_seconds=15)
    job_id = rendered["job"]["id"]
    polled = service.get_generation_job("owner-visual", project["id"], job_id)
    assert polled["lip_sync"] is False
    assert polled["genuine_motion_certified"] is False
    assert genuine_motion_certified((rendered.get("asset") or {}).get("metadata") or {}) is False


def test_download_rejects_symlinked_owned_media(monkeypatch, tmp_path):
    monkeypatch.setenv("NOVA_CREATIVE_MEDIA_DIR", str(tmp_path))
    monkeypatch.setenv("NOVA_CREATIVE_MEDIA_PUBLIC_PREFIX", "/media/nova-creative")
    service = CreativeStudioService(CreativeStudioStore())
    project = service.create_project(
        "owner-visual",
        {"title": "Symlink download", "project_type": "short_video", "platform": "TikTok", "duration_target": 15},
    )
    outside = tmp_path / "outside.wav"
    outside.write_bytes(b"RIFF" + b"\x00" * 64)
    link = tmp_path / "linked.wav"
    os.symlink(outside, link)
    asset = service._save_text_asset(
        owner_id="owner-visual",
        project_id=project["id"],
        kind="audio",
        title="Linked",
        content="link",
        status="GENERATED",
        metadata={},
        url="/media/nova-creative/linked.wav",
    )
    client, _holder = _owner_client(monkeypatch, service)
    response = client.get(f"/api/nova/creative/projects/{project['id']}/assets/{asset.id}/file")
    assert response.status_code == 422


def test_generation_blockers_include_image_and_motion():
    blockers = generation_blockers()
    assert any(row["capability"] == "prompt_to_original_image" for row in blockers)
    assert any(row["capability"] == "image_to_video_5s" for row in blockers)
