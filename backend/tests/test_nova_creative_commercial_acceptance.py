"""Commercial acceptance quotes the full cost and does not regenerate the cartoon clip."""

from __future__ import annotations

from app.core.nova.creative_studio.commercial_acceptance import (
    PRIOR_QUOTED_USD,
    investigate_cartoon_motion_drift,
    quote_commercial,
)


def test_complete_commercial_quote_uses_per_second_lipsync():
    probe = {
        "balance_confirmed": True,
        "credits": {"current_balance": 6.89},
        "prices": [
            {
                "endpoint_id": "fal-ai/kling-video/v3/pro/image-to-video",
                "unit_price": 0.14,
                "unit": "seconds",
            },
            {
                "endpoint_id": "fal-ai/kling-video/lipsync/audio-to-video",
                "unit_price": 0.014,
                "unit": "units",
            },
        ],
    }
    quote = quote_commercial(probe=probe)
    assert quote["motion_usd"] == 4.2
    assert quote["lipsync_usd"] == 0.42
    assert quote["narration_usd"] == 0.0
    assert quote["commercial_usd"] == 4.62
    assert quote["prior_quoted_reserved_usd"] == PRIOR_QUOTED_USD
    assert quote["within_remaining_allowance"] is False
    drift = investigate_cartoon_motion_drift()
    assert drift["paid_regeneration"] is False
    assert "side ponytail" in drift["cause"]


def test_commercial_quote_stops_when_lipsync_would_exceed_allowance():
    probe = {
        "balance_confirmed": True,
        "credits": {"current_balance": 6.89},
        "prices": [
            {
                "endpoint_id": "fal-ai/kling-video/v3/pro/image-to-video",
                "unit_price": 0.14,
                "unit": "seconds",
            },
            {
                "endpoint_id": "fal-ai/kling-video/lipsync/audio-to-video",
                "unit_price": 0.08,
                "unit": "units",
            },
        ],
    }
    quote = quote_commercial(probe=probe)
    assert quote["lipsync_usd"] == 2.4
    assert quote["within_remaining_allowance"] is False
