"""Owner visual rejection stays closed. Walking commercial prompts stay full-body."""

from __future__ import annotations

from app.core.nova.creative_studio.commercial_acceptance import (
    PRESENTER_NEGATIVE,
    PRESENTER_PROMPT,
    REJECTED_COMMERCIAL_CHECKSUM,
    WALKING_COMMERCIAL_STORYBOARD,
    rejected_commercial_status,
)
from app.core.nova.creative_studio.export import (
    commercial_complete_allowed,
    export_project_package,
)
from app.core.nova.creative_studio.motion_acceptance import (
    CARTOON_MOTION_PROMPT,
    PHOTOREAL_MOTION_PROMPT,
)


def _rejected_commercial_metadata() -> dict:
    return {
        "pipeline": "presenter_30s",
        "presenter_used": True,
        "presenter": True,
        "lip_sync": True,
        "render_mode": "fal_kling_v3_pro_i2v_plus_lipsync_30s",
        "quality_state": "OWNER_REVIEW_READY",
        "visual_mode": "provider_motion",
        "illustrated_fallback": False,
        "preview_only": False,
        "commercial_slideshow": False,
        "true_ai_motion_synthesis": True,
        "license_status": "GREEN",
        "provider_clearance": True,
        "narration": {"engine": "nova-neural", "license": "commercial-cleared"},
        "soundtrack_source": "amicor_original",
        "soundtrack_provenance": "amicor-original-instrumental",
        "soundtrack_commercial_use": True,
        "audio_present": True,
        "audible_narration": False,
        "owner_visual_review": "failed",
        "full_body_walking": False,
        "stationary_talking_head": True,
        "checksum_sha256": REJECTED_COMMERCIAL_CHECKSUM,
    }


def test_rejected_commercial_cannot_complete_or_publish():
    status = rejected_commercial_status()
    assert status["owner_visual_review"] == "failed"
    assert status["commercial_complete"] is False
    assert status["publish_ready"] is False
    assert status["full_body_walking"] is False
    assert status["checksum_sha256"] == REJECTED_COMMERCIAL_CHECKSUM
    assert commercial_complete_allowed(_rejected_commercial_metadata()) is False

    payload = {
        "project": {"title": "Rejected", "platform": "TikTok", "status": "ACTIVE", "duration_target": 30},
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
                "metadata": {
                    **_rejected_commercial_metadata(),
                    "final_promo": True,
                    "captions_burned_in": True,
                    "duration_seconds": 30,
                    "click_destination": {
                        "website_field_url": "https://getamicor.com/nova-today/?utm_source=tiktok&utm_medium=profile_website&utm_campaign=nova_30s_commercial",
                        "http_status": 200,
                        "verified": True,
                    },
                },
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
    social = export_project_package(payload)["package"]["social_media_package"]
    assert social["production_ready"] is False
    assert social["commercial_complete"] is False


def test_future_prompts_require_full_body_walking_and_locked_cartoon_hair():
    assert "full-body walking presenter" in PRESENTER_PROMPT
    assert "natural arm swing" in PRESENTER_PROMPT
    assert "chest-up crop" in PRESENTER_NEGATIVE
    assert "talking head only" in PRESENTER_NEGATIVE
    assert "full-body walking presenter" in PHOTOREAL_MOTION_PROMPT
    assert "full body" in CARTOON_MOTION_PROMPT
    assert "hairstyle change" in CARTOON_MOTION_PROMPT
    assert len(WALKING_COMMERCIAL_STORYBOARD) == 6
    assert WALKING_COMMERCIAL_STORYBOARD[0]["beat"].startswith("Full-body entrance")
