"""Prepare still-presenter and 8s natural presenter sync proof packages.

Does NOT submit paid fal/Kling jobs. Quotes exact costs and packages narration
+ captions + Genova identity references for owner authorization.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .brand_pronunciation import recovered_commercial_script
from .lipsync_strategy import recommended_short_proof_plan, strategy_report
from .master_narration import create_master_narration
from .phoneme_approx import approximate_phonemes, lipsync_engine_evaluation
from .script_alignment import verify_script_words
from .voice_engine import recovered_default_profile, save_voice_profile


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


SHORT_SCRIPT = (
    "Meet AMICOR Nova — your trusted AI workspace. "
    "Visit getamicor.com to explore AMICOR Nova today."
)


def prepare_sync_proof_packages(
    *,
    out_dir: str | Path,
    pronunciation_variant_id: str,
    voice_catalog_id: str = "edge_jenny",
    speaking_rate: str = "+8%",
) -> dict[str, Any]:
    from .brand_pronunciation import is_rejected_variant
    from .voice_audition_pack import paid_generation_block

    if is_rejected_variant(pronunciation_variant_id):
        raise PermissionError(f"Rejected pronunciation variant: {pronunciation_variant_id}")
    block = paid_generation_block()
    if block.get("paid_video_generation_blocked"):
        # Still allow *preparing* narration quotes, but never authorize submit.
        pass

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)

    profile = recovered_default_profile()
    profile.pronunciation_variant_id = pronunciation_variant_id
    save_voice_profile(profile)

    narr = create_master_narration(
        job_id=f"sync_proof_{pronunciation_variant_id}",
        display_script=SHORT_SCRIPT,
        voice_catalog_id=voice_catalog_id,
        speaking_rate=speaking_rate,
        pronunciation_variant_id=pronunciation_variant_id,
        out_dir=out,
    )
    align = verify_script_words(
        display_script=SHORT_SCRIPT,
        spoken_transcript=narr.get("spoken_script") or "",
        word_timestamps=narr.get("word_timestamps") or [],
    )
    phones = approximate_phonemes(narr.get("spoken_script") or SHORT_SCRIPT)
    quote = recommended_short_proof_plan(narration_duration_s=float(narr.get("duration_seconds") or 8.0))

    still = {
        "id": "still_presenter_lipsync_proof",
        "description": "Kling lipsync on approved Genova still using this narration",
        "estimated_usd": 0.014,
        "authorized_to_submit": False,
        "inputs_ready": {
            "narration_wav": narr.get("audio_path"),
            "captions_srt": narr.get("srt_path"),
            "requires_genova_still": True,
            "speech_length_clip_required": True,
            "do_not_pad_silence": True,
        },
        "acceptance_checks": [
            "correct_AMICOR_Nova_pronunciation",
            "correct_website_pronunciation",
            "mouth_shapes_match_speech",
            "no_mouth_during_silence",
            "captions_match_words_and_timing",
            "human_watch_listen",
        ],
    }
    eight_s = {
        "id": "eight_second_natural_presenter_proof",
        "description": "Short standing/natural I2V (~8s) then lipsync to speech-length audio",
        "estimated_usd": round(0.07 * 8.0 + 0.014, 4),
        "breakdown": {"standing_i2v_8s": 0.56, "lipsync": 0.014},
        "authorized_to_submit": False,
        "do_not_force_continuous_walking": True,
        "inputs_ready": still["inputs_ready"],
        "acceptance_checks": still["acceptance_checks"],
    }

    package = {
        "schema": "nova_sync_proof_package_v1",
        "created_at": _now(),
        "paid_submit": False,
        "voice_profile": profile.as_dict(),
        "pronunciation_variant_id": pronunciation_variant_id,
        "narration": narr,
        "script_alignment": align,
        "phoneme_approximation": phones,
        "lipsync_engine_evaluation": lipsync_engine_evaluation(),
        "strategy": strategy_report()["policy"],
        "proofs": [still, eight_s],
        "quote_card": quote,
        "full_commercial_blocked": True,
        "paid_video_blocked_until_voice_acceptance": bool(block.get("paid_video_generation_blocked")),
        "paid_generation_block": block,
        "owner_actions": [
            "Approve pronunciation variant",
            "Approve Jenny +8% (or alternate) voice profile",
            "Approve this continuous short narration",
            "Explicitly authorize still proof ($0.014) and/or 8s proof (~$0.574)",
            "Human watch-and-listen acceptance before full commercial",
        ],
        "recovered_full_script_reference": recovered_commercial_script(),
    }
    path = out / f"SYNC_PROOF_PACKAGE_{pronunciation_variant_id}.json"
    path.write_text(json.dumps(package, indent=2) + "\n", encoding="utf-8")
    package["package_path"] = str(path)
    return package
