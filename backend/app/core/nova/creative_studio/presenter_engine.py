"""Professional presenter engine — walk vs speak separation and provider comparison.

Zero-cost planning / readiness. Does not submit paid fal/D-ID/Grok jobs.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

from .lipsync_strategy import KLING_LIPSYNC_FINDINGS, strategy_report
from .voice_engine import PROVIDER_EVALUATION, recovered_default_profile


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


# Verified fal pricing (also reconfirm before any future paid submit)
AVATAR_USD_PER_SECOND = Decimal("0.0562")
LIPSYNC_USD_PER_UNIT = Decimal("0.014")
I2V_USD_PER_SECOND = Decimal("0.07")

SHOT_TYPES = {
    "walk_motion": {
        "description": "Cinematic walking / body motion B-roll",
        "lipsync": False,
        "preferred_engine": "kling_i2v",
        "framing": ["full_body", "medium_waist_up"],
        "mouth_pose_required": None,
    },
    "speech_performance": {
        "description": "Standing/medium/close talking performance driven by master narration",
        "lipsync": True,
        "preferred_engines_ranked": ["kling_avatar_v2", "did_talking_presenter", "kling_lipsync_on_speech_length_plate"],
        "framing": ["close_up_face", "medium_waist_up"],
        "mouth_pose_required": "neutral_or_resting",
        "forbid": ["full_body_open_smile_still_without_crop", "padded_silent_tail"],
    },
    "transition": {
        "description": "Edit cut or short morph between walk and speak takes",
        "lipsync": False,
        "preferred_engine": "editorial_cut",
    },
}


PRESENTER_ENGINES: list[dict[str, Any]] = [
    {
        "id": "kling_avatar_v2",
        "label": "fal Kling AI Avatar v2 Standard",
        "model": "fal-ai/kling-video/ai-avatar/v2/standard",
        "input": "approved_image + speech_audio",
        "framing_fit": ["close_up_face", "medium_waist_up"],
        "articulation_expectation": "high_for_talking_head",
        "silence_aware": "better_than_padded_lipsync_when_audio_fills_clip",
        "identity_preservation": "strong_with_locked_genova_still",
        "continuous_speech": True,
        "unit_price_usd": str(AVATAR_USD_PER_SECOND),
        "unit": "seconds",
        "est_5s_usd": str((AVATAR_USD_PER_SECOND * 5).quantize(Decimal("0.0001"))),
        "live_gated": True,
        "route_activated": True,
        "integrated": True,
        "default_speech_engine": True,
        "blocker": "owner_spend_authorization_required_each_submit",
        "recommendation": (
            "Default speech_performance engine after Option C wiring. "
            "Requires close/medium Genova plate + Jenny master + explicit owner spend each time."
        ),
        "option_c_status": "PENDING_OWNER_REVIEW",
    },
    {
        "id": "kling_lipsync_speech_length",
        "label": "fal Kling lipsync on speech-length plate/video",
        "model": "fal-ai/kling-video/lipsync/audio-to-video",
        "input": "2–10s video (720p/1080p) + audio",
        "framing_fit": ["close_up_face", "medium_waist_up"],
        "articulation_expectation": "moderate — fails on full-body open-smile stills (Test A)",
        "silence_aware": False,
        "identity_preservation": "inherits_plate",
        "continuous_speech": "clip_limited_2_to_10s",
        "unit_price_usd": str(LIPSYNC_USD_PER_UNIT),
        "unit": "per_5s_video_increment",
        "est_5s_usd": str(LIPSYNC_USD_PER_UNIT),
        "live_gated": True,
        "route_activated": True,
        "blocker": "requires_neutral_mouth_medium_or_close_plate",
        "recommendation": "Retest only with close/medium neutral-mouth plate; do not repeat Test A method",
        "test_a_result": "FAIL",
    },
    {
        "id": "kling_i2v_standing",
        "label": "fal Kling I2V standing natural motion",
        "model": "fal-ai/kling-video/v2.5-turbo/pro/image-to-video",
        "input": "image + motion prompt (duration 5 or 10 only)",
        "framing_fit": ["full_body", "medium_waist_up"],
        "articulation_expectation": "low_without_separate_lipsync",
        "silence_aware": "n/a",
        "identity_preservation": "good",
        "continuous_speech": False,
        "unit_price_usd": str(I2V_USD_PER_SECOND),
        "unit": "seconds",
        "est_5s_usd": str((I2V_USD_PER_SECOND * 5).quantize(Decimal("0.0001"))),
        "live_gated": True,
        "route_activated": True,
        "blocker": "owner_spend; 10s alone exceeds typical short-proof budgets",
        "recommendation": "Use for walk_motion or standing body naturalness; pair with separate speech take",
    },
    {
        "id": "did_talking_presenter",
        "label": "D-ID talking presenter",
        "model": "api.d-id.com/talks",
        "input": "presenter_image + script_or_audio",
        "framing_fit": ["close_up_face", "head"],
        "articulation_expectation": "high_for_headshots",
        "silence_aware": "provider_dependent",
        "identity_preservation": "good_on_headshots",
        "continuous_speech": True,
        "unit_price_usd": "account_plan_dependent",
        "est_5s_usd": "confirm_on_DID_dashboard_before_submit",
        "live_gated": True,
        "route_activated": True,
        "env": ["DID_API_KEY", "NOVA_CREATIVE_TALKING_PRESENTER_LIVE_ENABLED"],
        "blocker": "DID_API_KEY_missing_or_LIVE_off",
        "recommendation": "Strong head-mode alternative when D-ID is funded and owner-approved",
    },
    {
        "id": "local_waveform_mouth",
        "label": "Local phoneme/waveform mouth overlay",
        "cost_usd": "0",
        "articulation_expectation": "animatic_only",
        "silence_aware": True,
        "live_gated": False,
        "route_activated": True,
        "recommendation": "Never claim commercial lip accuracy from this path",
    },
    {
        "id": "azure_viseme",
        "label": "Azure Speech visemes",
        "cost_usd": "paid_gated",
        "articulation_expectation": "high_phoneme_timing",
        "live_gated": True,
        "route_activated": False,
        "recommendation": "Catalog until Azure spend approved; best true phoneme timeline",
    },
]


def remaining_sync_budget_usd() -> Decimal:
    """After Test A $0.014 + Option C ~$0.3314 from the $0.60 sync authorization."""
    return Decimal("0.2546")


def proposed_short_speaking_proof() -> dict[str, Any]:
    """Post–Option C status. No further paid submit until owner reviews the proof."""
    budget = remaining_sync_budget_usd()
    avatar_5s = (AVATAR_USD_PER_SECOND * 5).quantize(Decimal("0.0001"))
    lipsync_close = LIPSYNC_USD_PER_UNIT
    return {
        "schema": "nova_short_speaking_proof_proposal_v1",
        "authorized_to_submit": False,
        "option_c_submitted": True,
        "option_c_verdict": "PENDING_OWNER_REVIEW",
        "remaining_budget_usd": str(budget),
        "voice": {
            "catalog_id": "edge_jenny",
            "voice": "en-US-JennyNeural",
            "speaking_rate": "+8%",
            "pronunciation": "am_ih_core",
            "do_not_replace": True,
        },
        "prerequisites": [
            "Owner watch/listen of Option C avatar proof before any further paid work",
            "Close-up or medium Genova plate for speech_performance",
            "Prefer neutral/resting mouth on reference still",
            "Facial QC + human audiovisual inspection (provider video alone is not acceptance)",
        ],
        "options": [
            {
                "id": "C_kling_avatar_5s_closeup",
                "engine": "kling_avatar_v2",
                "description": "Kling AI Avatar v2 on close-up Genova plate + Jenny master audio (~5s)",
                "estimated_usd": str(avatar_5s),
                "list_price_reconfirmed_usd": "0.2810",
                "within_remaining_budget": avatar_5s <= budget,
                "status": "SUBMITTED_PENDING_OWNER_REVIEW",
                "why": "Default dedicated avatar speech path; audio-driven facial animation",
            },
            {
                "id": "D_kling_lipsync_closeup_neutral",
                "engine": "kling_lipsync_speech_length",
                "description": "Kling lipsync on speech-length close-up/medium plate (neutral mouth)",
                "estimated_usd": str(lipsync_close),
                "within_remaining_budget": True,
                "why": "Fallback only; Test A full-body method remains forbidden",
            },
            {
                "id": "E_did_head_talking_presenter",
                "engine": "did_talking_presenter",
                "description": "D-ID head talking presenter with Jenny narration / Microsoft Jenny TTS",
                "estimated_usd": "confirm_before_submit",
                "within_remaining_budget": "unknown_until_DID_quote",
                "why": "Alternate talking-head engine; requires DID_API_KEY + LIVE flag + owner spend",
            },
        ],
        "recommended_first": "C_kling_avatar_5s_closeup",
        "integrated_default_speech_engine": "kling_avatar_v2",
        "do_not": [
            "Repeat Test A full-body open-smile still → lipsync",
            "Force walk-and-talk in one Kling shot",
            "Submit full 30s commercial until owner approves Option C",
            "Spend Grok Voice without separate approval",
            "Treat provider-returned MP4 as automatic acceptance",
        ],
        "live_customer_payments": False,
    }


def production_architecture() -> dict[str, Any]:
    profile = recovered_default_profile()
    return {
        "schema": "nova_presenter_production_architecture_v1",
        "shot_types": SHOT_TYPES,
        "identity": {
            "character": "Genova",
            "lock": "approved_genova_image_asset_id + identity prompts",
            "framing_pack_required_for_speech": True,
        },
        "timeline": {
            "authoritative": "approved_master_narration",
            "captions": "display spelling AMICOR Nova / getamicor.com",
            "no_five_second_speech_slots": True,
        },
        "voice_default": {
            "profile_id": profile.profile_id,
            "voice_catalog_id": profile.voice_catalog_id,
            "speaking_rate": profile.speaking_rate,
            "pronunciation_variant_id": "am_ih_core",
        },
        "voice_alternate_gated": {
            "provider": "grok_voice",
            "status": PROVIDER_EVALUATION.get("grok_voice"),
            "paid_requests_allowed": False,
        },
        "transitions": {
            "walk_to_speak": "editorial cut or short non-speaking I2V bridge",
            "speak_to_walk": "end speech take on silence-aware closed mouth, then cut to walk B-roll",
        },
        "quality_gates": [
            "facial_qc.inspect_presenter_video",
            "caption_verify.verify_captions",
            "speech_recognition / script_alignment ASR",
            "human_audiovisual_inspection_required",
        ],
    }


def engine_comparison_report() -> dict[str, Any]:
    return {
        "schema": "nova_presenter_engine_comparison_v1",
        "created_at": _now(),
        "paid_submit": False,
        "test_a_lesson": KLING_LIPSYNC_FINDINGS.get("observed_defects_in_rejected_genova"),
        "engines": PRESENTER_ENGINES,
        "lipsync_policy": strategy_report()["policy"],
        "architecture": production_architecture(),
        "proposed_short_proof": proposed_short_speaking_proof(),
        "remaining_sync_budget_usd": str(remaining_sync_budget_usd()),
        "full_commercial_blocked": True,
        "live_stripe_blocked": True,
    }


def write_engine_comparison(out_dir: str | Path) -> dict[str, Any]:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    report = engine_comparison_report()
    path = out / "PRESENTER_ENGINE_COMPARISON.json"
    path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    report["report_path"] = str(path)
    return report
