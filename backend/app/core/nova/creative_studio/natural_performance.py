"""Offline natural-performance workflow for Creative Studio.

Prepares narration, full-body reference intake, storyboard, and quality checks.
Does not submit paid generation, purchase credits, or mark owner approval.
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
from pathlib import Path
from typing import Any

from app.core.nova.creative_studio.commercial_acceptance import (
    COMMERCIAL_SCRIPT_SEGMENTS,
    REJECTED_COMMERCIAL_CHECKSUM,
    rejected_commercial_status,
)
from app.core.nova.creative_studio.commercial_rights import narration_rights
from app.core.nova.creative_studio.drama import drama_identity_continuity
from app.core.nova.creative_studio.genuine_motion import DEFAULT_COMMERCIAL_SCRIPT_30S
from app.core.nova.creative_studio.pipeline_verify import _ffmpeg_bin, _probe_seconds, verify_av_sync
from app.core.nova.creative_studio.provider_acceptance import (
    LIPSYNC_MODEL,
    MOTION_MODEL,
    _lipsync_cost,
    _motion_cost,
    _price_map,
    _still_cost,
    probe_fal_readonly,
)

PRODUCTION_SEQUENCE = (
    "script",
    "narration",
    "character_reference",
    "storyboard",
    "motion",
    "lip_synchronization",
    "audio_mixing",
    "captions",
    "quality_verification",
    "owner_approval",
)

TARGET_WPM_MIN = 130
TARGET_WPM_MAX = 150
ACCEPTANCE_CLIP_SECONDS = 5
FULL_BODY_STILL_WIDTH = 576
FULL_BODY_STILL_HEIGHT = 1024

# Chest-up acceptance stills cannot be used as a full-body walking reference.
CHEST_UP_REFERENCE_SHA256 = {
    "6e3df8034c834b25ea8e3a4b6823360c176cbaad12afe46dbecb6ee30d3d8876",
    "4cc5e7e4f862ddad9c805ab359519f257c5671c206d24d6936526f06a9e4e6bb",
}

PRESENTER_IDENTITY = {
    "name": "approved female presenter",
    "attire": "professional navy jacket, white blouse, dark trousers or skirt, closed shoes",
    "face": "preserve the approved face",
    "hair": "short black hair",
    "complexion": "preserve the approved complexion",
    "proportions": "preserve adult body proportions",
    "framing": "entire body visible, including both feet",
}

WALKING_STORYBOARD = (
    {"scene": "walking", "action": "Walk toward camera with a natural gait and arm swing. Feet stay in frame."},
    {"scene": "turning", "action": "Turn a quarter step toward the office workspace, then face camera again."},
    {"scene": "standing", "action": "Stand full body, weight settled, calm conversational expression."},
    {"scene": "hand_gesture", "action": "Use one open-hand gesture while speaking, then return the arms naturally."},
)

CARTOON_IDENTITY_LOCK = {
    "hair": "long dark hair in a side ponytail",
    "clothing": "teal jacket, white shirt, brown shoes",
    "face": "same face and large dark eyes",
    "forbidden_changes": ["hairstyle", "clothing", "face", "body proportions"],
}

FULL_BODY_REFERENCE_PROMPT = (
    "Photorealistic full-body portrait of the approved adult female presenter. "
    "Preserve her face, short black hair, complexion, and body proportions. "
    "Professional navy jacket, white blouse, and closed shoes. Entire body visible "
    "head to toe, including both feet, standing in a stable modern office. "
    "No chest-up crop, no text, no logo."
)

_WORD = re.compile(r"[A-Za-z0-9']+")


def word_count(script: str | None) -> int:
    return len(_WORD.findall(str(script or "")))


def words_per_minute(script: str | None, duration_seconds: float) -> float | None:
    if duration_seconds <= 0:
        return None
    return round(word_count(script) / (duration_seconds / 60.0), 1)


def narration_pace_plan(script: str | None = None) -> dict[str, Any]:
    text = " ".join(str(script or DEFAULT_COMMERCIAL_SCRIPT_30S).split())
    words = word_count(text)
    target_seconds = round(words / ((TARGET_WPM_MIN + TARGET_WPM_MAX) / 2.0) * 60.0, 2)
    return {
        "script": text,
        "word_count": words,
        "target_wpm_min": TARGET_WPM_MIN,
        "target_wpm_max": TARGET_WPM_MAX,
        "target_duration_seconds": target_seconds,
        "prepare_before_video": True,
        "pauses_and_breathing": "Leave a short pause at each sentence end. Do not speed the read to fill the frame.",
        "paid_generation": False,
    }


def _volume_stats(path: Path) -> dict[str, float | None]:
    run = subprocess.run(
        [_ffmpeg_bin(), "-hide_banner", "-i", str(path), "-af", "volumedetect", "-f", "null", "-"],
        check=False,
        capture_output=True,
        text=True,
        timeout=40,
    )
    text = (run.stderr or "") + (run.stdout or "")
    def _grab(label: str) -> float | None:
        match = re.search(label + r":\s*(-?\d+(?:\.\d+)?)\s*dB", text)
        return float(match.group(1)) if match else None
    return {"mean_volume_db": _grab("mean_volume"), "max_volume_db": _grab("max_volume")}


def _has_audio_stream(path: Path) -> bool:
    run = subprocess.run(
        [
            "ffprobe", "-v", "error", "-select_streams", "a",
            "-show_entries", "stream=codec_type", "-of", "csv=p=0", str(path),
        ],
        check=False,
        capture_output=True,
        text=True,
        timeout=20,
    )
    return "audio" in (run.stdout or "")


def verify_narration_audio(path: str | Path, script: str | None = None) -> dict[str, Any]:
    """Check that narration audio is present, loud enough, and paced for conversation."""
    target = Path(path)
    present = target.is_file() and _has_audio_stream(target)
    duration = _probe_seconds(target) if present else 0.0
    levels = _volume_stats(target) if present else {"mean_volume_db": None, "max_volume_db": None}
    mean_db = levels["mean_volume_db"]
    max_db = levels["max_volume_db"]
    loud_enough = bool(present and mean_db is not None and max_db is not None and mean_db > -40 and max_db > -20)
    wpm = words_per_minute(script, duration) if script else None
    pace_ok = wpm is None or TARGET_WPM_MIN <= wpm <= TARGET_WPM_MAX
    return {
        "audio_present": present,
        "duration_seconds": duration,
        "mean_volume_db": mean_db,
        "max_volume_db": max_db,
        "loud_enough": loud_enough,
        "words_per_minute": wpm,
        "conversational_pace": pace_ok if wpm is not None else None,
        "audible_narration": bool(present and loud_enough and duration >= 0.4),
    }


def verify_performance_clip(
    video_path: str | Path,
    *,
    script: str | None = None,
    narration_path: str | Path | None = None,
) -> dict[str, Any]:
    """Offline audio presence, loudness, and duration sync. Phoneme alignment stays unverified."""
    video = Path(video_path)
    audio = verify_narration_audio(video, script)
    sync = verify_av_sync(
        video,
        narration_path,
        spoken_script=script,
        caption_cues=[{"text": script}] if script else None,
    )
    return {
        **audio,
        "sync": sync,
        "duration_sync_ok": bool(sync.get("sync_ok")),
        "phoneme_alignment_verified": False,
        "lip_sync_accepted": False,
        "note": "Duration and loudness can be checked offline. Mouth-to-word alignment still needs owner review of a generated clip.",
    }


def inspect_reference_image(data: bytes, filename: str = "") -> dict[str, Any]:
    digest = hashlib.sha256(data).hexdigest()
    suffix = Path(filename or "").suffix.lower()
    try:
        from PIL import Image
        import io

        image = Image.open(io.BytesIO(data))
        width, height = image.size
        image.verify()
    except Exception:
        return {"ok": False, "reason": "The reference file is not a readable image.", "sha256": digest}
    chest_up = digest in CHEST_UP_REFERENCE_SHA256
    portrait = height > width
    return {
        "ok": not chest_up and portrait and width >= 512 and height >= 900,
        "sha256": digest,
        "width": width,
        "height": height,
        "portrait": portrait,
        "chest_up_still_rejected": chest_up,
        "suffix": suffix,
        "reason": (
            "This still is the rejected chest-up reference. A head-to-toe still is required."
            if chest_up
            else ("Reference image is ready for owner attestation." if portrait else "Use a portrait full-body still.")
        ),
    }


def five_second_acceptance_quote(probe: dict[str, Any] | None = None) -> dict[str, Any]:
    """Cost of one 5s walking-and-talking test. Does not submit generation."""
    checked = probe if probe is not None else probe_fal_readonly()
    prices = _price_map(checked)
    still = _still_cost("fal-ai/flux/schnell", prices)
    motion = _motion_cost(ACCEPTANCE_CLIP_SECONDS, prices)
    lipsync = _lipsync_cost(1, prices, seconds_per_clip=ACCEPTANCE_CLIP_SECONDS)
    narration = 0.0
    total = round(still + motion + lipsync + narration, 4)
    balance = None
    if checked.get("balance_confirmed") and isinstance(checked.get("credits"), dict):
        balance = checked["credits"].get("current_balance")
    commercial_motion = _motion_cost(30, prices)
    commercial_lipsync = _lipsync_cost(6, prices, seconds_per_clip=5)
    commercial_total = round(commercial_motion + commercial_lipsync, 4)
    return {
        "quote_kind": "five_second_walking_talking_acceptance",
        "full_body_reference_usd": still,
        "full_body_reference_model": "fal-ai/flux/schnell",
        "full_body_reference_size": f"{FULL_BODY_STILL_WIDTH}x{FULL_BODY_STILL_HEIGHT}",
        "motion_usd": motion,
        "motion_model": MOTION_MODEL,
        "lipsync_usd": lipsync,
        "lipsync_model": LIPSYNC_MODEL,
        "lipsync_unit": (prices.get(LIPSYNC_MODEL) or {}).get("unit"),
        "owner_recorded_narration_usd": narration,
        "total_usd": total,
        "balance_usd": balance,
        "balance_confirmed": bool(checked.get("balance_confirmed")),
        "fits_confirmed_balance": bool(balance is not None and float(balance) >= total),
        "commercial_30s_usd": commercial_total,
        "commercial_30s_fits_balance": bool(balance is not None and float(balance) >= commercial_total),
        "generation_invoked": False,
        "purchases_credits": False,
        "owner_approval_required": True,
        "price_sources": {
            "still": (prices.get("fal-ai/flux/schnell") or {}).get("source"),
            "motion": (prices.get(MOTION_MODEL) or {}).get("source"),
            "lipsync": (prices.get(LIPSYNC_MODEL) or {}).get("source"),
        },
    }


def dialogue_turn_plan(plan: dict[str, Any]) -> dict[str, Any]:
    """Require two characters, separate voices, and non-overlapping speaking turns."""
    continuity = drama_identity_continuity(plan, plan.get("timeline") or [])
    characters = plan.get("characters") or []
    voices = [str(row.get("voice") or "").strip() for row in characters]
    issues = list(continuity.get("identity_issues") or [])
    if len(characters) != 2:
        issues.append("A conversation needs exactly two characters.")
    if len(set(voices)) != len(voices) or not all(voices):
        issues.append("Each character needs a separate voice.")
    previous_end = None
    speakers = []
    for index, row in enumerate(plan.get("timeline") or [], 1):
        speakers.append(str(row.get("speaker") or ""))
        start = row.get("start")
        end = row.get("end")
        if start is None or end is None:
            continue
        if previous_end is not None and float(start) < float(previous_end):
            issues.append(f"speaking turns overlap at row {index}")
        previous_end = end
    if speakers and len(set(speakers)) < 2:
        issues.append("Both characters need a speaking turn.")
    return {
        **continuity,
        "separate_voices": len(set(voices)) == 2 and all(voices),
        "turn_issues": issues,
        "turns_ok": not issues,
        "audible_dialogue_ready": False,
        "paid_generation": False,
    }


def current_acceptance_record() -> dict[str, Any]:
    rejected = rejected_commercial_status()
    return {
        "product_id": "creative_studio",
        "sequence": list(PRODUCTION_SEQUENCE),
        "current_stage": "narration",
        "previous_commercial_checksum": REJECTED_COMMERCIAL_CHECKSUM,
        "owner_visual_review": "failed",
        "commercial_approved": False,
        "publish_ready": False,
        "five_second_walking_talking_accepted": False,
        "thirty_second_commercial_blocked": True,
        "thirty_second_block_reason": "A successful five-second walking-and-talking acceptance test is required first.",
        "full_body_reference_ready": False,
        "full_body_reference_prompt": FULL_BODY_REFERENCE_PROMPT,
        "presenter_identity": PRESENTER_IDENTITY,
        "storyboard": list(WALKING_STORYBOARD),
        "cartoon_identity_lock": CARTOON_IDENTITY_LOCK,
        "narration_plan": narration_pace_plan(" ".join(COMMERCIAL_SCRIPT_SEGMENTS)),
        "rejected_commercial": rejected,
        "free_route": {
            "owner_recorded_narration": True,
            "genuine_walking_without_spend": False,
            "edge_tts_commercially_cleared": False,
        },
        "paid_generation": False,
        "live_payments": False,
    }


def thirty_second_generation_allowed(record: dict[str, Any] | None = None) -> bool:
    status = record or current_acceptance_record()
    return (
        status.get("five_second_walking_talking_accepted") is True
        and status.get("owner_visual_review") == "approved"
        and status.get("commercial_approved") is not True
    )


def narration_consent_metadata(*, consent: bool, speaker_role: str, script: str) -> dict[str, Any]:
    meta = {
        "narration": {
            "engine": "owner_recorded",
            "license": "owner-recorded-consent" if consent else "",
            "consent": consent is True,
        },
        "owner_narration_consent": consent is True,
        "speaker_role": speaker_role,
        "script": script,
        "commercial_approval": False,
        "publish_ready": False,
    }
    meta["narration_rights"] = narration_rights(meta)
    return meta


def acceptance_record_json() -> str:
    return json.dumps(current_acceptance_record(), indent=2)
