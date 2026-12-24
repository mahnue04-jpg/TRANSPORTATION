"""Motion acceptance stays inside the $1.40 cap and does not submit the 30s commercial."""

from __future__ import annotations

from pathlib import Path

from app.core.nova.creative_studio.motion_acceptance import (
    MOTION_STAGE_CAP_USD,
    generate_five_second_clips,
    prepare_commercial_30s,
    quote_motion_acceptance,
)


def test_authenticated_style_quote_uses_stage_cap(monkeypatch):
    probe = {
        "prices": [
            {
                "endpoint_id": "fal-ai/kling-video/v3/pro/image-to-video",
                "unit_price": 0.14,
                "unit": "seconds",
                "source": "fal_authenticated_pricing_api",
            }
        ]
    }
    quote = quote_motion_acceptance(probe=probe)
    assert quote["per_clip_usd"] == 0.7
    assert quote["combined_usd"] == 1.4
    assert quote["combined_usd"] <= MOTION_STAGE_CAP_USD
    plan = prepare_commercial_30s(photoreal_reference="photoreal_still_1", spent_usd=1.421, probe=probe)
    assert plan["execute"] is False
    assert plan["blocked_until"] == "owner_visual_approval_of_5s_walking_and_talking"
    assert len(plan["segments"]) == 6


def test_motion_stops_before_submit_when_quote_exceeds_cap(monkeypatch, tmp_path):
    monkeypatch.setattr(
        "app.core.nova.creative_studio.motion_acceptance.quote_motion_acceptance",
        lambda probe=None: {
            "combined_usd": 1.41,
            "per_clip_usd": 0.705,
            "within_stage_cap": False,
        },
    )
    called = {"generate": False}

    class _Provider:
        def generate(self, *, brief):
            called["generate"] = True
            raise AssertionError("provider must not run")

    monkeypatch.setattr(
        "app.core.nova.creative_studio.motion_acceptance.FalKlingV3VideoProvider",
        _Provider,
    )
    image = tmp_path / "ref.png"
    image.write_bytes(b"png")
    result = generate_five_second_clips(cartoon_image=image, photoreal_image=image, spent_usd=0.021)
    assert result["ok"] is False
    assert result["generation_invoked"] is False
    assert called["generate"] is False
    assert "1.40" in result["blocker"]
