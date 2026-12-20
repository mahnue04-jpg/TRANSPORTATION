"""Fail-closed commercial completion, fulfillment, and publication gates."""

from __future__ import annotations

from app.core.nova.creative_studio.export import (
    commercial_complete_allowed,
    export_project_package,
    genuine_motion_certified,
    presenter_publish_ready,
)
from app.core.nova.creative_studio.service import CreativeStudioService
from app.core.nova.creative_studio.store import CreativeStudioStore
from app.core.nova.creative_studio.studio_checkout import (
    create_studio_checkout_order,
    fulfill_paid_order,
    reset_studio_orders_for_tests,
)


def _genuine_meta(**overrides):
    meta = {
        "final_promo": True,
        "render_mode": "fal_kling_v3_pro_i2v_plus_lipsync_30s",
        "true_ai_motion_synthesis": True,
        "preview_only": False,
        "lip_sync": True,
        "commercial_slideshow": False,
        "captions_burned_in": True,
        "audio_present": True,
        "duration_seconds": 30,
        "license_status": "GREEN",
        "narration": {"engine": "nova-neural", "license": "commercial-cleared"},
        "soundtrack_source": "amicor_original",
        "soundtrack_provenance": "amicor-original-instrumental",
        "soundtrack_commercial_use": True,
        "owner_visual_review": "approved",
        "full_body_walking": True,
        "stationary_talking_head": False,
        "audible_narration": True,
        "click_destination": {
            "website_field_url": "https://getamicor.com/nova-today/?utm_source=tiktok&utm_medium=profile_website&utm_campaign=nova_30s_commercial",
            "http_status": 200,
            "verified": True,
        },
    }
    meta.update(overrides)
    return meta


def _export(meta: dict) -> dict:
    payload = {
        "project": {"title": "Gate", "platform": "TikTok", "status": "ACTIVE", "duration_target": 30},
        "brief": {},
        "brand": {},
        "scenes": [],
        "assets": [
            {
                "id": "vid",
                "kind": "video",
                "title": "Final",
                "status": "GENERATED",
                "url": "/media/final.mp4",
                "metadata": meta,
            },
            {"id": "aud", "kind": "audio", "title": "Voice", "status": "GENERATED", "url": "/media/voice.wav"},
            {
                "id": "pres",
                "kind": "presenter_video",
                "title": "Presenter",
                "status": "GENERATED",
                "url": "/media/presenter.mp4",
                "metadata": {"publish_ready": True, "quality_state": "PUBLISH_READY"},
            },
        ],
    }
    return export_project_package(payload)["package"]["social_media_package"]


def test_genuine_motion_certified_requires_explicit_true_ai_and_rejects_conflicts():
    assert genuine_motion_certified(_genuine_meta()) is True
    assert genuine_motion_certified({"commercial_slideshow": False, "lip_sync": True}) is False
    assert genuine_motion_certified(_genuine_meta(preview_only=True)) is False
    assert genuine_motion_certified(_genuine_meta(true_ai_motion_synthesis=False, real_motion=True)) is False
    assert genuine_motion_certified(_genuine_meta(render_mode="local_walking_commercial_30s")) is False
    assert genuine_motion_certified(_genuine_meta(quality_state="PREVIEW_ONLY")) is False
    assert genuine_motion_certified({}) is False


def test_static_preview_cannot_complete_fulfill_or_publish():
    preview = {
        "final_promo": True,
        "render_mode": "local_walking_commercial_30s",
        "milestone": "30s_walking_commercial",
        "preview_only": True,
        "true_ai_motion_synthesis": False,
        "lip_sync": False,
        "commercial_slideshow": False,
        "captions_burned_in": True,
        "audio_present": True,
        "duration_seconds": 30,
        "license_status": "GREEN",
        "quality_state": "PREVIEW_ONLY",
        "click_destination": {
            "website_field_url": "https://getamicor.com/nova-today/?utm_source=tiktok&utm_medium=profile_website&utm_campaign=nova_30s_commercial",
            "http_status": 200,
            "verified": True,
        },
    }
    social = _export(preview)
    assert social["commercial_ready_candidate"] is False
    assert social["production_ready"] is False
    assert social["commercial_complete"] is False
    assert social["slideshow_blocked"] is False
    assert social["motion_blocked"] is True
    assert social["genuine_motion_certified"] is False
    assert commercial_complete_allowed(preview) is False
    assert presenter_publish_ready({"publish_ready": True, "preview_only": True, "quality_state": "PUBLISH_READY"}) is False


def test_legacy_and_conflicting_assets_fail_closed_while_genuine_path_stays_open():
    legacy = _export(
        {
            "final_promo": True,
            "commercial_slideshow": False,
            "captions_burned_in": True,
            "audio_present": True,
            "duration_seconds": 30,
            "license_status": "GREEN",
            "click_destination": {
                "website_field_url": "https://getamicor.com/nova-today/?utm_source=tiktok&utm_medium=profile_website&utm_campaign=nova_30s_commercial",
                "http_status": 200,
                "verified": True,
            },
        }
    )
    assert legacy["production_ready"] is False
    assert legacy["commercial_ready_candidate"] is False

    conflict = _export(_genuine_meta(preview_only=True, true_ai_motion_synthesis=True, lip_sync=True))
    assert conflict["production_ready"] is False
    assert genuine_motion_certified(_genuine_meta(preview_only=True)) is False

    genuine = _export(_genuine_meta())
    assert genuine["commercial_ready_candidate"] is True
    assert genuine["production_ready"] is True
    assert genuine_motion_certified(_genuine_meta()) is True


def test_fulfillment_does_not_treat_static_preview_as_commercial_download(monkeypatch, tmp_path):
    reset_studio_orders_for_tests()
    monkeypatch.setenv("NOVA_CREATIVE_MEDIA_DIR", str(tmp_path))
    store = CreativeStudioStore()
    monkeypatch.setattr("app.core.nova.creative_studio.store.get_store", lambda db=None: store)
    svc = CreativeStudioService(store)
    project = svc.create_project(
        "owner-fulfill",
        {"title": "Static preview order", "project_type": "short_video", "platform": "TikTok", "duration_target": 30},
    )
    preview = svc._save_text_asset(
        owner_id="owner-fulfill",
        project_id=project["id"],
        kind="video",
        title="30s presenter preview",
        content="preview",
        status="GENERATED",
        metadata={
            "final_promo": True,
            "render_mode": "local_walking_commercial_30s",
            "milestone": "30s_walking_commercial",
            "preview_only": True,
            "true_ai_motion_synthesis": False,
            "lip_sync": False,
            "commercial_slideshow": False,
        },
        url="/media/preview.mp4",
    )
    started = create_studio_checkout_order(
        owner_id="owner-fulfill",
        project_id=project["id"],
        success_url="https://example.test/success",
        cancel_url="https://example.test/cancel",
        estimated_render_cost_usd=1.0,
    )
    order = dict(started["order"])
    order["status"] = "paid"
    fulfilled = fulfill_paid_order(order)
    fulfillment = fulfilled["fulfillment"]
    assert fulfillment["ready_for_download"] is False
    assert fulfillment["linked_asset_id"] is None
    assert fulfillment["commercial_complete"] is False
    assert fulfillment["preview_download_is_not_fulfillment"] is True
    assert preview.id != fulfillment.get("linked_asset_id")

    genuine = svc._save_text_asset(
        owner_id="owner-fulfill",
        project_id=project["id"],
        kind="presenter_video",
        title="Genuine 30s",
        content="genuine",
        status="GENERATED",
        metadata=_genuine_meta(),
        url="/media/genuine.mp4",
    )
    order["fulfillment"] = {}
    order["job_status"] = "paid"
    relinked = fulfill_paid_order(order)
    assert relinked["fulfillment"]["ready_for_download"] is True
    assert relinked["fulfillment"]["linked_asset_id"] == genuine.id
    assert relinked["fulfillment"]["commercial_complete"] is False
    reset_studio_orders_for_tests()
