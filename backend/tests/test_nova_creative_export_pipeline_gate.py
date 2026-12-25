"""Export package must honor pipeline_verify ship gates."""

from __future__ import annotations

from app.core.nova.creative_studio.export import export_project_package


def _payload(*, pipeline_ok: bool, pipeline_verify: dict | None) -> dict:
    return {
        "project": {"title": "Gate", "platform": "TikTok", "status": "ACTIVE", "duration_target": 30},
        "brief": {},
        "brand": {},
        "scenes": [],
        "assets": [
            {
                "id": "vid",
                "kind": "video",
                "title": "Commercial",
                "status": "GENERATED",
                "url": "/media/walk.mp4",
                "metadata": {
                    "final_promo": True,
                    "captions_burned_in": True,
                    "audio_present": True,
                    "duration_seconds": 30,
                    "lip_sync": True,
                    "body_lipsync": True,
                    "true_ai_motion_synthesis": True,
                    "preview_only": False,
                    "render_mode": "fal_kling_v3_pro_i2v_plus_lipsync_30s",
                    "license_status": "GREEN",
                    "pipeline_ok": pipeline_ok,
                    "pipeline_verify": pipeline_verify,
                    "click_destination": {
                        "website_field_url": "https://getamicor.com/nova-today/?utm_source=tiktok",
                        "http_status": 200,
                        "verified": True,
                    },
                },
            },
            {
                "id": "aud",
                "kind": "audio",
                "title": "Narration",
                "status": "GENERATED",
                "url": "/media/walk.wav",
            },
        ],
    }


def test_export_blocks_commercial_ready_when_pipeline_verify_fails():
    bad = {
        "sync_ok": False,
        "speech_complete": True,
        "pronunciation_amicor_ok": True,
        "captions_ok": True,
    }
    package = export_project_package(_payload(pipeline_ok=False, pipeline_verify=bad))["package"]
    social = package["social_media_package"]
    assert social["commercial_ready_candidate"] is False
    assert social["production_ready"] is False
    assert social["readiness"]["av_pipeline"] == "RED"


def test_export_allows_commercial_ready_when_pipeline_verify_passes():
    good = {
        "sync_ok": True,
        "speech_complete": True,
        "pronunciation_amicor_ok": True,
        "captions_ok": True,
    }
    package = export_project_package(_payload(pipeline_ok=True, pipeline_verify=good))["package"]
    social = package["social_media_package"]
    assert social["commercial_ready_candidate"] is True
    assert social["readiness"]["av_pipeline"] == "GREEN"
