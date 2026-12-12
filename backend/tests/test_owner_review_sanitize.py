"""Owner-downloadable review files must not leak provider internals."""

from __future__ import annotations

from app.core.nova.creative_studio.owner_review_sanitize import (
    owner_safe_option_c_summary,
    owner_safe_sync_summary,
    sanitize_owner_download,
)


def test_sanitize_strips_task_tokens_and_paths() -> None:
    raw = {
        "task_id": "fal-kling-lipsync:eyJ0b2tlbiI6ICJzZWNyZXQifQ==",
        "provider_source_url": "https://queue.fal.run/fal-ai/kling-video/requests/abc/status",
        "spend_ledger": [{"usd": "0.01", "note": "fal-kling-lipsync:abc"}],
        "local_path": "/agent/repos/TRANSPORTATION/evidence/clip.mp4",
        "ok": True,
    }
    cleaned = sanitize_owner_download(raw)
    assert cleaned["task_id"] == "[redacted]"
    assert cleaned["provider_source_url"] == "[redacted]"
    assert "spend_ledger" not in cleaned
    assert cleaned["local_path"] == "media/clip.mp4"
    assert cleaned["ok"] is True


def test_owner_safe_summaries_omit_secrets() -> None:
    sync = owner_safe_sync_summary(
        {
            "actual_spend_usd": "0.0140",
            "test_a": {
                "status": "GENERATED",
                "estimated_usd": "0.0140",
                "task_id": "secret",
                "human_inspection": {"verdict": "FAIL", "finding": "static mouths"},
            },
        }
    )
    blob = str(sync)
    assert "secret" not in blob
    assert sync["test_a"]["verdict"] == "FAIL"

    opt = owner_safe_option_c_summary(
        {
            "reconfirmed_5s_estimate_usd": "0.2810",
            "actual_spend_usd_estimate": "0.3314",
            "avatar": {"video_duration_seconds": 7.2, "task_id": "nope"},
            "owner_acceptance": {"verdict": "PENDING_OWNER_REVIEW", "provider_returned_video": True},
            "inspection": {"asr": {"transcript": "meet am a core", "brand_checks": {"amicor_heard": True}}},
        }
    )
    assert opt["verdict"] == "PENDING_OWNER_REVIEW"
    assert "task_id" not in opt
    assert opt["reconfirmed_5s_list_price_usd"] == "0.2810"
