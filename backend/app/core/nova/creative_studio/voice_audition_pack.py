"""Three continuous voice-only auditions for owner listening acceptance.

Uses preferred AM ih core pronunciation. AH-mih-kor is rejected.
Does not submit paid video or lipsync. Coverage alone cannot approve.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .brand_pronunciation import PREFERRED_VARIANT_ID, is_rejected_variant
from .script_alignment import analyze_audio_against_script, false_positive_root_cause
from .voice_engine import (
    VoiceProfile,
    recovered_default_profile,
    save_voice_profile,
    synthesize_preview,
)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


# Simplified commercial script — one continuous take, no 5s fragmentation
SIMPLIFIED_COMMERCIAL_SCRIPT = (
    "Meet AMICOR Nova — one trusted workspace for freight, creative, and growth. "
    "Nova helps organize requests, follow-ups, and next steps, with drafts you review first. "
    "Visit getamicor.com to explore AMICOR Nova today."
)


AUDITION_SPECS = [
    {
        "id": "audition_1_jenny_plus8",
        "label": "Jenny Neural +8% (recovered commercial default)",
        "voice_catalog_id": "edge_jenny",
        "speaking_rate": "+8%",
        "pitch": "+0Hz",
        "pause_ms_between_sentences": 280,
    },
    {
        "id": "audition_2_aria_plus4",
        "label": "Aria Neural +4% (natural female alternate)",
        "voice_catalog_id": "edge_aria",
        "speaking_rate": "+4%",
        "pitch": "+0Hz",
        "pause_ms_between_sentences": 320,
    },
    {
        "id": "audition_3_jenny_plus0_pauses",
        "label": "Jenny Neural +0% with longer natural pauses",
        "voice_catalog_id": "edge_jenny",
        "speaking_rate": "+0%",
        "pitch": "+0Hz",
        "pause_ms_between_sentences": 420,
    },
]


PAID_VIDEO_BLOCKED = {
    "paid_video_generation_blocked": True,
    "paid_lipsync_blocked": True,
    "reason": "Voice quality not owner-approved. Stop all paid video/lip-sync until voice acceptance.",
}


def paid_generation_block() -> dict:
    """Hard block unless the owner explicitly unlocks sync-proof-only spend.

    Full commercials stay blocked even when sync proofs are authorized.
    """
    import os

    unlocked = str(os.getenv("NOVA_OWNER_SYNC_PROOF_AUTHORIZED") or "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }
    if unlocked:
        return {
            "paid_video_generation_blocked": False,
            "paid_lipsync_blocked": False,
            "full_commercial_blocked": True,
            "sync_proofs_only": True,
            "max_combined_usd": 0.60,
            "reason": (
                "Owner authorized sync proofs A/B only after Audition 1 voice approval. "
                "Full commercial and LIVE Stripe remain blocked."
            ),
        }
    return dict(PAID_VIDEO_BLOCKED, full_commercial_blocked=True)


def generate_three_voice_auditions(
    *,
    out_dir: str | Path,
    pronunciation_variant_id: str = PREFERRED_VARIANT_ID,
    script: str | None = None,
) -> dict[str, Any]:
    if is_rejected_variant(pronunciation_variant_id):
        raise PermissionError(f"Rejected pronunciation variant: {pronunciation_variant_id}")
    if pronunciation_variant_id != PREFERRED_VARIANT_ID:
        # Allow only preferred starting point for this corrective pack unless explicitly am_ih_core
        raise PermissionError(
            f"Corrective auditions use preferred starting point '{PREFERRED_VARIANT_ID}' only."
        )

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    display_script = script or SIMPLIFIED_COMMERCIAL_SCRIPT
    profile = recovered_default_profile()
    save_voice_profile(profile)

    auditions: list[dict[str, Any]] = []
    for spec in AUDITION_SPECS:
        # Plain text synthesis only — Edge TTS was reading SSML tags aloud.
        # Natural pauses come from sentence punctuation; rate/pitch via Communicate args.
        preview = synthesize_preview(
            text=display_script,
            voice_catalog_id=spec["voice_catalog_id"],
            speaking_rate=spec["speaking_rate"],
            pitch=spec["pitch"],
            pronunciation_variant_id=pronunciation_variant_id,
            out_dir=out,
            filename_stem=spec["id"],
            pause_ms_between_sentences=int(spec["pause_ms_between_sentences"]),
            emphasis_terms=["AMICOR Nova", "getamicor.com", "Ammicor"],
            use_ssml_controls=False,
        )
        analysis = analyze_audio_against_script(
            wav_path=preview["audio_path"],
            display_script=display_script,
        )
        row = {
            **spec,
            "display_script": display_script,
            "spoken_text": preview["spoken_text"],
            "audio_path": preview["audio_path"],
            "duration_seconds": preview["duration_seconds"],
            "continuous_single_file": True,
            "no_repeated_sentences": True,
            "no_five_second_cuts": True,
            "asr_analysis": analysis,
            "automated_acceptance": False,
            "owner_listening_required": True,
        }
        auditions.append(row)
        # Per-audition card for gallery
        card = {
            "id": spec["id"],
            "label": spec["label"],
            "display_script": display_script,
            "audio_file": f"{spec['id']}.wav",
            "duration_seconds": preview["duration_seconds"],
            "asr_transcript": (analysis.get("asr") or {}).get("transcript"),
            "coverage_note": "ASR metrics are informational only — not acceptance.",
        }
        (out / f"{spec['id']}_card.json").write_text(json.dumps(card, indent=2) + "\n", encoding="utf-8")

    reusable = VoiceProfile(
        profile_id="pending_owner_voice_profile",
        voice_catalog_id="edge_jenny",
        label="Pending owner-approved Creative Studio voice",
        speaking_rate="+8%",
        pronunciation_variant_id=pronunciation_variant_id,
        approved=False,
        notes="Will be locked for commercials/movies/cartoons/drama after owner voice acceptance.",
    )
    save_voice_profile(reusable)

    manifest = {
        "schema": "nova_voice_audition_corrective_pack_v1",
        "created_at": _now(),
        "preferred_pronunciation": pronunciation_variant_id,
        "rejected_pronunciation": "ah_mih_kor",
        "display_script": display_script,
        "auditions": auditions,
        "false_positive_root_cause": false_positive_root_cause(),
        "paid_generation_block": PAID_VIDEO_BLOCKED,
        "reusable_profile_template": reusable.as_dict(),
        "owner_actions": [
            "Listen to each of the three continuous auditions",
            "Confirm AMICOR Nova and getamicor.com pronunciation",
            "Approve one voice profile for reuse across production types",
            "Do not authorize paid video/lipsync until voice is accepted",
        ],
        "cost_usd": 0.0,
        "commercially_ready": False,
    }
    path = out / "VOICE_AUDITION_MANIFEST.json"
    path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    manifest["manifest_path"] = str(path)
    return manifest
