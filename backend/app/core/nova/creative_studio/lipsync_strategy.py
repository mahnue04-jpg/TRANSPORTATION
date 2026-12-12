"""Lip-sync provider comparison and silence-aware strategy for Creative Studio.

Do not claim accuracy merely because mouth movement is visible.
"""

from __future__ import annotations

from typing import Any


KLING_LIPSYNC_FINDINGS = {
    "provider": "fal-ai/kling-video/lipsync/audio-to-video",
    "unit_cost_usd": 0.014,
    "observed_defects_in_rejected_genova": [
        "Mouth continues moving after speech ends when clip is longer than audio",
        "Short per-shot lines produce incomplete word shapes at scene boundaries",
        "Walking I2V + lipsync hybrid still leaves unnatural mid-scene interruptions",
        "Provider success ≠ professional lip accuracy",
        "Still-plate lipsync on an open-smile full-body Genova frame can leave near-static mouth shapes (Test A 2026-12-12 FAIL)",
    ],
    "root_cause": (
        "Kling lipsync drives the full submitted video duration. When narration is shorter "
        "than the shot (forced 5s slots), residual frames keep facial motion. Splitting a "
        "continuous commercial into six independent lipsync jobs also severs coarticulation "
        "across scene cuts."
    ),
    "suitable_for_continuous_walk_and_talk": False,
    "suitable_when": [
        "Tight audio-length video (speech fills nearly the entire clip)",
        "Standing / medium talking-head shots",
        "Sentence-length continuous performances rather than 1–2 word fragments",
    ],
}


PROVIDER_COMPARISON: list[dict[str, Any]] = [
    {
        "id": "kling_lipsync",
        "label": "fal Kling audio-to-video lipsync",
        "cost": "$0.014 / unit",
        "audio_driven": True,
        "phoneme_aware": False,
        "silence_aware": False,
        "walk_and_talk": "poor — prefer separate motion + talk takes",
        "authorized_now": True,
        "recommendation": (
            "Use only on speech-length clips after master narration approval; "
            "do not pad silent tails. Prefer standing talk for sync proof."
        ),
    },
    {
        "id": "local_waveform_mouth",
        "label": "Local waveform mouth aperture",
        "cost": "$0",
        "audio_driven": True,
        "phoneme_aware": False,
        "silence_aware": True,
        "walk_and_talk": "n/a (overlay only)",
        "authorized_now": True,
        "recommendation": "Honest animatic only — not cinematic lip proof.",
    },
    {
        "id": "did_talking_presenter",
        "label": "D-ID / talking-presenter workflows",
        "cost": "paid — gated",
        "audio_driven": True,
        "phoneme_aware": "provider-dependent",
        "silence_aware": "better on continuous audio",
        "walk_and_talk": "talking-head strong; full-body walk weak",
        "authorized_now": False,
        "recommendation": "Catalog; require owner spend approval.",
    },
    {
        "id": "azure_viseme",
        "label": "Azure Speech viseme + facial animation",
        "cost": "paid — gated",
        "audio_driven": True,
        "phoneme_aware": True,
        "silence_aware": True,
        "walk_and_talk": "face track only; combine with separate body motion",
        "authorized_now": False,
        "recommendation": "Best phoneme path when Azure is approved.",
    },
    {
        "id": "separate_motion_and_speech",
        "label": "Separate cinematic motion + speech performance",
        "cost": "Kling I2V + lipsync units as quoted",
        "audio_driven": True,
        "phoneme_aware": False,
        "silence_aware": "by construction if speech take equals audio length",
        "walk_and_talk": "recommended professional approach",
        "authorized_now": True,
        "recommendation": (
            "Preserve Genova identity. Generate walking B-roll without forced speech; "
            "generate standing/medium speech takes driven by full master narration segments; "
            "assemble on the unified timeline."
        ),
    },
]


def recommended_short_proof_plan(*, narration_duration_s: float = 8.0) -> dict[str, Any]:
    """Propose a 5–10s Genova speaking test — quote only; do not submit paid jobs here."""
    speech_s = min(10.0, max(5.0, float(narration_duration_s)))
    # Prefer speech-length Kling lipsync on a still/standing plate, not a 5s padded walk.
    i2v_optional = 0.0  # use existing Genova still → lipsync path when possible
    lipsync = 0.014  # one unit typical for short clip; confirm against fal billing
    # If a short I2V standing take is needed first:
    standing_i2v = round(0.07 * speech_s, 4)
    return {
        "schema": "nova_short_sync_proof_quote_v1",
        "duration_seconds_target": speech_s,
        "approach": "standing_or_medium_talk_speech_length_clip",
        "preserve_genova_identity": True,
        "do_not_force_walking": True,
        "options": [
            {
                "id": "A_lipsync_on_existing_still",
                "description": "Kling lipsync on approved Genova still/plate using master narration segment",
                "estimated_usd": lipsync,
                "notes": "Lowest cost; best for pronunciation + mouth shape check",
            },
            {
                "id": "B_short_standing_i2v_then_lipsync",
                "description": "Short standing I2V then lipsync to speech-length audio",
                "estimated_usd": round(standing_i2v + lipsync, 4),
                "notes": "More natural motion; higher cost",
            },
        ],
        "not_authorized_to_submit": True,
        "requires_owner_approval_of": [
            "pronunciation_variant",
            "voice_profile",
            "master_narration_segment",
            "spend_option_A_or_B",
        ],
    }


def strategy_report() -> dict[str, Any]:
    return {
        "schema": "nova_lipsync_strategy_v1",
        "kling_findings": KLING_LIPSYNC_FINDINGS,
        "providers": PROVIDER_COMPARISON,
        "policy": {
            "claim_accuracy_only_after_watch_listen": True,
            "mouth_visible_is_not_proof": True,
            "silence_mouth_movement_is_reject": True,
            "prefer_separate_walk_and_talk": True,
            "preserve_genova_identity": True,
            "forbid_full_body_open_smile_still_lipsync": True,
            "require_neutral_or_close_framing_for_speech": True,
            "static_mouth_shapes_are_reject": True,
            "shot_types": ["walk_motion", "speech_performance", "transition"],
        },
        "short_proof": recommended_short_proof_plan(),
        "next_engine_evaluation": "see presenter_engine.engine_comparison_report",
    }
