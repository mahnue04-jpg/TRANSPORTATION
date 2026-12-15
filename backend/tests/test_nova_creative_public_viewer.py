"""Public viewer commercials — no owner login, no owner-preview tokens."""

from __future__ import annotations

from pathlib import Path

from app.core.nova.creative_studio.public_viewer import (
    register_public_viewer,
    resolve_public_viewer,
    revoke_public_viewer,
)
from app.core.nova.creative_studio.service import CreativeStudioError, CreativeStudioService
from app.core.nova.creative_studio.store import CreativeStudioStore


def test_public_viewer_registry_requires_enabled(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("NOVA_CREATIVE_PUBLIC_VIEWER_PATH", str(tmp_path / "public.json"))
    record = register_public_viewer(
        owner_id="owner-1",
        project_id="cproj_1",
        asset_id="casset_1",
    )
    assert record["slug"].startswith("pub_")
    assert record["owner_preview_token"] is None
    assert resolve_public_viewer(record["slug"])["enabled"] is True
    revoke_public_viewer(slug=record["slug"])
    assert resolve_public_viewer(record["slug"]) is None


def test_approve_and_public_config_hides_owner_preview(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("NOVA_CREATIVE_PUBLIC_VIEWER_PATH", str(tmp_path / "public.json"))
    monkeypatch.setenv("NOVA_CREATIVE_MEDIA_DIR", str(tmp_path / "media"))
    monkeypatch.setenv("NOVA_CREATIVE_CLICK_EVENTS_PATH", str(tmp_path / "clicks.json"))
    media = tmp_path / "media"
    media.mkdir()
    video = media / "approved.mp4"
    video.write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 64)

    svc = CreativeStudioService(CreativeStudioStore())
    project = svc.create_project(
        "owner-pub",
        {
            "title": "Public CTA commercial",
            "project_type": "short_video",
            "platform": "TikTok",
            "duration_target": 30,
        },
    )
    asset = svc._save_text_asset(
        owner_id="owner-pub",
        project_id=project["id"],
        kind="video",
        title="Approved walking commercial",
        content="Visit getamicor.com",
        status="GENERATED",
        metadata={"final_promo": True},
        url="/media/nova-creative/approved.mp4",
    )
    approved = svc.approve_public_viewer_commercial("owner-pub", project["id"], asset.id)
    assert approved["owner_preview_token"] is None
    assert approved["unauthorized_checkout"] is False
    assert approved["viewer_page"].startswith("/static/nova-creative/public-commercial.html?slug=pub_")

    config = svc.public_commercial_config(approved["slug"])
    assert config["owner_preview_token"] is None
    assert config["authorized_checkout"] is False
    assert config["consent_required_for_tracking"] is True
    assert any(row["intent"] == "buy_now" for row in config["overlays"])
    buy = next(row for row in config["overlays"] if row["intent"] == "buy_now")
    assert buy["authorized_checkout"] is False
    assert "getamicor.com" in buy["destination"]

    denied = svc.record_public_conversion(
        approved["slug"],
        cta_intent="visit_website",
        destination="https://getamicor.com/",
        consent_granted=False,
    )
    assert denied["recorded"] is False
    allowed = svc.record_public_conversion(
        approved["slug"],
        cta_intent="buy_now",
        destination=buy["destination"],
        consent_granted=True,
    )
    assert allowed["recorded"] is True


def test_unapproved_slug_is_not_found(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("NOVA_CREATIVE_PUBLIC_VIEWER_PATH", str(tmp_path / "public.json"))
    svc = CreativeStudioService(CreativeStudioStore())
    try:
        svc.public_commercial_config("pub_missing")
        raise AssertionError("expected missing public commercial")
    except CreativeStudioError as exc:
        assert exc.code == "PUBLIC_VIEWER_NOT_FOUND"
