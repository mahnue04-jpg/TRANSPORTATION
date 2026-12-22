"""HTTP fail-closed containment for soundtrack mix and export validation."""

from __future__ import annotations

import importlib
import os
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.auth import UserContext, get_current_user_context
from app.core.nova.creative_studio.router import router
from app.core.nova.creative_studio.service import CreativeStudioService
from app.core.nova.creative_studio.soundtrack import write_synthetic_tone_wav
from app.core.nova.creative_studio.store import CreativeStudioStore
from app.core.nova.router import require_nova_access
from app.db.session import get_db


def _owner_client(monkeypatch, service, user_id="owner-media"):
    holder = {
        "user": UserContext(
            user_id=user_id,
            email=f"{user_id}@example.invalid",
            role="owner",
            organization_id="org-media",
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


def _prefix_url(name: str) -> str:
    return f"/media/nova-creative/{name}"


@pytest.fixture
def studio_media(monkeypatch, tmp_path):
    monkeypatch.setenv("NOVA_CREATIVE_MEDIA_DIR", str(tmp_path))
    monkeypatch.setenv("NOVA_CREATIVE_MEDIA_PUBLIC_PREFIX", "/media/nova-creative")
    service = CreativeStudioService(CreativeStudioStore())
    project = service.create_project(
        "owner-media",
        {"title": "Contained media", "project_type": "short_video", "platform": "TikTok", "duration_target": 30},
    )
    other = service.create_project(
        "owner-other",
        {"title": "Other owner", "project_type": "short_video", "platform": "TikTok", "duration_target": 30},
    )
    narration = tmp_path / "owned-narration.wav"
    write_synthetic_tone_wav(narration, seconds=1.0, frequency=440.0, amplitude=0.3)
    owned = service._save_text_asset(
        owner_id="owner-media",
        project_id=project["id"],
        kind="audio",
        title="Narration",
        content="narration",
        status="GENERATED",
        metadata={"preview_only": True},
        url=_prefix_url(narration.name),
    )
    foreign = service._save_text_asset(
        owner_id="owner-other",
        project_id=other["id"],
        kind="audio",
        title="Foreign narration",
        content="foreign",
        status="GENERATED",
        metadata={"preview_only": True},
        url=_prefix_url(narration.name),
    )
    client, holder = _owner_client(monkeypatch, service)
    return {
        "service": service,
        "project": project,
        "other": other,
        "owned": owned,
        "foreign": foreign,
        "client": client,
        "holder": holder,
        "media": tmp_path,
    }


def test_mix_accepts_owned_asset_and_hides_server_paths(studio_media):
    client = studio_media["client"]
    project_id = studio_media["project"]["id"]
    response = client.post(
        f"/api/nova/creative/projects/{project_id}/soundtrack/mix",
        json={
            "narration_asset_id": studio_media["owned"].id,
            "bed_source": "synthetic_test",
            "bed_seconds": 1.0,
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["ok"] is True
    assert "output_wav" not in body
    assert str(studio_media["media"]) not in str(body)
    assert body["url"].startswith("/media/nova-creative/")
    assert body["commercial_approval"] is False


def test_mix_rejects_cross_project_asset_traversal_symlink_and_nonfinite_duration(studio_media, tmp_path):
    client = studio_media["client"]
    project_id = studio_media["project"]["id"]
    foreign = client.post(
        f"/api/nova/creative/projects/{project_id}/soundtrack/mix",
        json={"narration_asset_id": studio_media["foreign"].id, "bed_source": "synthetic_test", "bed_seconds": 1.0},
    )
    assert foreign.status_code == 404

    traversal_file = tmp_path / "traversal.wav"
    write_synthetic_tone_wav(traversal_file, seconds=0.4, frequency=330.0)
    traversal = studio_media["service"]._save_text_asset(
        owner_id="owner-media",
        project_id=project_id,
        kind="audio",
        title="Traversal",
        content="bad",
        status="GENERATED",
        metadata={},
        url="/media/nova-creative/../etc/passwd",
    )
    rejected = client.post(
        f"/api/nova/creative/projects/{project_id}/soundtrack/mix",
        json={"narration_asset_id": traversal.id, "bed_source": "synthetic_test", "bed_seconds": 1.0},
    )
    assert rejected.status_code in {404, 422}

    outside = tmp_path / "outside.wav"
    write_synthetic_tone_wav(outside, seconds=0.4, frequency=220.0)
    link = tmp_path / "linked-narration.wav"
    os.symlink(outside, link)
    linked = studio_media["service"]._save_text_asset(
        owner_id="owner-media",
        project_id=project_id,
        kind="audio",
        title="Linked",
        content="link",
        status="GENERATED",
        metadata={},
        url=_prefix_url(link.name),
    )
    symlink_result = client.post(
        f"/api/nova/creative/projects/{project_id}/soundtrack/mix",
        json={"narration_asset_id": linked.id, "bed_source": "synthetic_test", "bed_seconds": 1.0},
    )
    assert symlink_result.status_code == 422

    for bad in ("NaN", "Infinity", "-Infinity", "61"):
        bad_seconds = client.post(
            f"/api/nova/creative/projects/{project_id}/soundtrack/mix",
            content=(
                '{"narration_asset_id":"%s","bed_source":"synthetic_test","bed_seconds":%s}'
                % (studio_media["owned"].id, bad)
            ),
            headers={"content-type": "application/json"},
        )
        assert bad_seconds.status_code in {400, 422}
        assert "NaN" not in bad_seconds.text or bad_seconds.status_code != 500
        assert not list(studio_media["media"].glob("*synthetic-bed.wav")) or bad == "61"


def test_concurrent_mix_outputs_do_not_collide(studio_media):
    client = studio_media["client"]
    project_id = studio_media["project"]["id"]
    payload = {
        "narration_asset_id": studio_media["owned"].id,
        "bed_source": "synthetic_test",
        "bed_seconds": 1.0,
    }
    first = client.post(f"/api/nova/creative/projects/{project_id}/soundtrack/mix", json=payload)
    second = client.post(f"/api/nova/creative/projects/{project_id}/soundtrack/mix", json=payload)
    assert first.status_code == 200 and second.status_code == 200
    assert first.json()["url"] != second.json()["url"]
    assert (studio_media["media"] / Path(first.json()["url"]).name).is_file()
    assert (studio_media["media"] / Path(second.json()["url"]).name).is_file()


def test_export_validate_rejects_forged_client_metadata_and_foreign_assets(studio_media, monkeypatch):
    pytest.importorskip("edge_tts")
    service = studio_media["service"]
    project_id = studio_media["project"]["id"]
    client = studio_media["client"]
    service.generate_storyboard("owner-media", project_id)
    monkeypatch.setenv("NOVA_CREATIVE_EXISTING_ASSET_COMMERCIAL", "0")
    rendered = service.render_walking_commercial(
        "owner-media",
        project_id,
        duration_seconds=30,
    )
    asset_id = rendered["asset"]["id"]
    # Persist the rendered file URL if the studio stored a contained media URL.
    assert rendered["asset"]["url"]
    forged = client.post(
        f"/api/nova/creative/projects/{project_id}/export/validate",
        json={
            "video_asset_id": asset_id,
            "duration_seconds": 30,
            "metadata": {
                "true_ai_motion_synthesis": True,
                "preview_only": False,
                "lip_sync": True,
                "render_mode": "fal_kling_v3_pro_i2v_plus_lipsync_30s",
            },
        },
    )
    # Extra client metadata is ignored; FastAPI drops unknown fields, and the
    # server certifies only persisted preview metadata.
    assert forged.status_code == 200, forged.text
    body = forged.json()
    assert body["technical_validation"] is True
    assert body["commercial_approval"] is False
    assert body["genuine_motion_certified"] is False
    assert body["still_preview"] is True
    assert "probe" not in body

    foreign = client.post(
        f"/api/nova/creative/projects/{studio_media['other']['id']}/export/validate",
        json={"video_asset_id": asset_id, "duration_seconds": 30},
    )
    assert foreign.status_code == 404
