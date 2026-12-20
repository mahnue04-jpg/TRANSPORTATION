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
MAX_FIVE_SECOND_ACCEPTANCE_USD = 0.80
FIVE_SECOND_SCRIPT = (
    "Welcome to AMICOR. Business work stays clear, and you stay in control."
)
FIVE_SECOND_MOTION_PROMPT = (
    "Animate this exact woman from a full-body reference. Keep her face, short black hair, "
    "complexion, body proportions, navy jacket, white blouse, and closed shoes. Show her "
    "entire body, including both feet. She walks naturally toward the camera in a stable "
    "office, with natural arm swing, looks toward the camera, and speaks calmly. "
    "Conversational pace. No chest-up crop, no frozen body, no exaggerated mouth motion, "
    "no identity change, no text, no logo."
)

# Chest-up acceptance stills cannot be used as a full-body walking reference.
CHEST_UP_REFERENCE_SHA256 = {
    "6e3df8034c834b25ea8e3a4b6823360c176cbaad12afe46dbecb6ee30d3d8876",
    "4cc5e7e4f862ddad9c805ab359519f257c5671c206d24d6936526f06a9e4e6bb",
}
REJECTED_CROPPED_REFERENCE_SHA256 = "7cd20436ec76572f5c6b2fe8266cf89dc31557fd9095d30dca95920c79f93bd8"
APPROVED_PRESENTER_REFERENCE_SHA256 = "6e3df8034c834b25ea8e3a4b6823360c176cbaad12afe46dbecb6ee30d3d8876"
FULL_BODY_EDIT_MODEL = "blackforestlabs/flux-3/klein/edit-image"
FULL_BODY_EDIT_PROMPT = (
    "Edit the first image. Keep the same woman and the same identity: same face, "
    "complexion, short black hair, small gold earring, professional navy jacket, white blouse, "
    "and natural adult proportions. Extend the portrait into a vertical 9:16 photograph of her "
    "complete body from head to toe. Both shoes must be clearly visible. Leave enough floor and "
    "side space for a natural walk and arm movement. Keep the professional office environment. "
    "Do not crop the legs or feet. Do not change her face, hair, clothing, or body proportions. "
    "One person only. No text, no logo."
)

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


def narration_source_confirmed(metadata: dict[str, Any] | None) -> dict[str, Any]:
    """A five-second test needs a commercially cleared narration file before any billable call."""
    rights = narration_rights(metadata)
    cleared = rights.get("status") == "GREEN" and rights.get("commercial_redistribution") is True
    return {
        "confirmed": cleared,
        "engine": rights.get("engine"),
        "rights": rights,
        "reason": (
            "Narration source is commercially cleared."
            if cleared
            else "No commercially cleared narration file is on record. Owner-recorded narration with consent is required."
        ),
    }


def verify_full_body_identity_reference(metadata: dict[str, Any] | None) -> dict[str, Any]:
    """Motion stays blocked until a head-to-toe reference of the approved presenter is verified."""
    meta = metadata or {}
    checksum = str(meta.get("checksum_sha256") or "").strip()
    blockers = []
    if checksum in CHEST_UP_REFERENCE_SHA256:
        blockers.append("The approved still is chest-up and cannot be used for walking.")
    if checksum == REJECTED_CROPPED_REFERENCE_SHA256:
        blockers.append("The cropped FLUX Schnell reference is rejected.")
    if str(meta.get("source_reference_sha256") or "") != APPROVED_PRESENTER_REFERENCE_SHA256:
        blockers.append("The corrected reference must be edited from the original approved presenter still.")
    if str(meta.get("model") or "") != FULL_BODY_EDIT_MODEL:
        blockers.append("The corrected reference must come from the reference-conditioned FLUX Klein edit model.")
    for key, message in {
        "feet_visible": "Both shoes must be visible.",
        "full_body_visible": "The presenter must be visible from head to toe.",
        "walking_space": "The frame must leave room for a natural walk.",
        "identity_matches_approved_presenter": "Face, complexion, hairstyle, navy attire, and proportions must match the approved presenter.",
        "owner_visual_review_approved": "Owner visual approval of the corrected reference is required before motion.",
    }.items():
        if meta.get(key) is not True:
            blockers.append(message)
    return {
        "verified": not blockers,
        "blockers": blockers,
        "checksum_sha256": checksum or None,
        "motion_allowed": not blockers,
    }


def prepare_full_body_reference_edit(*, owner_approval: bool = False) -> dict[str, Any]:
    """Prepare one Klein edit from the approved presenter. Does not submit generation."""
    from app.core.nova.creative_studio.character_correction import quote_correction_usd

    quote = quote_correction_usd(width=576, height=1024)
    return {
        "model": FULL_BODY_EDIT_MODEL,
        "conditioning": "reference_image",
        "source_reference": "photoreal_still_1",
        "source_reference_sha256": APPROVED_PRESENTER_REFERENCE_SHA256,
        "prompt": FULL_BODY_EDIT_PROMPT,
        "image_size": "portrait_16_9",
        "width": 576,
        "height": 1024,
        "quoted_usd": quote,
        "price_unit": "megapixels",
        "execute": False,
        "generation_invoked": False,
        "owner_approval_required": True,
        "owner_approval_received": owner_approval is True,
        "blocked_until": "separate_owner_approval_for_corrected_reference",
        "rejected_method": "text_only_flux_schnell",
        "rejected_reference_sha256": REJECTED_CROPPED_REFERENCE_SHA256,
    }


def five_second_billable_gate(
    *,
    narration_metadata: dict[str, Any] | None,
    owner_spending_authorized: bool,
    voice_sample_approved: bool = False,
    full_body_reference: dict[str, Any] | None = None,
    quote: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Block every billable five-second request until narration, quote, and owner authorization are confirmed."""
    checked_quote = quote or five_second_acceptance_quote()
    narration = narration_source_confirmed(narration_metadata)
    total = float(checked_quote.get("total_usd") or 0.0)
    blockers = []
    if not narration["confirmed"]:
        blockers.append(narration["reason"])
    if checked_quote.get("generation_invoked") is True:
        blockers.append("Quote unexpectedly reported a generation call.")
    if total <= 0 or total > MAX_FIVE_SECOND_ACCEPTANCE_USD:
        blockers.append(
            f"Quoted acceptance cost ${total:.3f} is outside the $0.80 prepaid maximum."
        )
    if not checked_quote.get("balance_confirmed"):
        blockers.append("Prepaid fal balance is unverified.")
    elif not checked_quote.get("fits_confirmed_balance"):
        blockers.append("Quoted acceptance cost exceeds the confirmed prepaid balance.")
    if voice_sample_approved is not True:
        blockers.append("Owner approval of the narration sample is required before any billable request.")
    reference = verify_full_body_identity_reference(full_body_reference)
    if not reference["verified"]:
        blockers.extend(reference["blockers"])
    if owner_spending_authorized is not True:
        blockers.append("Separate owner spending authorization is required before any billable request.")
    return {
        "allowed": not blockers,
        "blockers": blockers,
        "narration": narration,
        "quote": checked_quote,
        "owner_spending_authorized": owner_spending_authorized is True,
        "voice_sample_approved": voice_sample_approved is True,
        "full_body_reference": reference,
        "maximum_usd": MAX_FIVE_SECOND_ACCEPTANCE_USD,
        "generation_invoked": False,
        "actual_expenditure_usd": 0.0,
    }


def prepare_five_second_acceptance(
    *,
    narration_metadata: dict[str, Any] | None = None,
    owner_spending_authorized: bool = False,
    voice_sample_approved: bool = False,
    full_body_reference: dict[str, Any] | None = None,
    probe: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Prepare the five-second walking-and-talking package. Never submits generation."""
    quote = five_second_acceptance_quote(probe)
    gate = five_second_billable_gate(
        narration_metadata=narration_metadata,
        owner_spending_authorized=owner_spending_authorized,
        voice_sample_approved=voice_sample_approved,
        full_body_reference=full_body_reference,
        quote=quote,
    )
    pace = narration_pace_plan(FIVE_SECOND_SCRIPT)
    return {
        "stage": "five_second_walking_talking_acceptance",
        "script": FIVE_SECOND_SCRIPT,
        "narration_plan": pace,
        "full_body_reference_prompt": FULL_BODY_REFERENCE_PROMPT,
        "motion_prompt": FIVE_SECOND_MOTION_PROMPT,
        "presenter_identity": PRESENTER_IDENTITY,
        "rejected_chest_up_reference": True,
        "corrected_reference_plan": prepare_full_body_reference_edit(),
        "thirty_second_commercial": False,
        "lip_sync_requires_prepared_narration": True,
        "gate": gate,
        "generation_invoked": False,
        "actual_expenditure_usd": 0.0,
        "iphone_preview_ready": False,
        "commercial_approved": False,
        "publish_ready": False,
    }


APPROVED_FIVE_SECOND_CHECKSUM = "f3ad41b6c86ce3c1e6a0676459617dd5dc5296943f0159148b629974ddf50192"
APPROVED_FIVE_SECOND_NARRATION_SHA256 = "8922a38c940180d748df60fd50cb72f823476ee90a37f5a89d44cd0f42c5b816"
FIVE_SECOND_OBSERVED_COST_USD = 0.63
FIVE_SECOND_REPORTED_BALANCE_USD = 2.4763684


def current_acceptance_record() -> dict[str, Any]:
    rejected = rejected_commercial_status()
    return {
        "product_id": "creative_studio",
        "sequence": list(PRODUCTION_SEQUENCE),
        "current_stage": "five_second_accepted",
        "previous_commercial_checksum": REJECTED_COMMERCIAL_CHECKSUM,
        "owner_visual_review": "failed",
        "commercial_approved": False,
        "publish_ready": False,
        "five_second_walking_talking_accepted": True,
        "five_second_owner_visual_review": "approved",
        "five_second_checksum_sha256": APPROVED_FIVE_SECOND_CHECKSUM,
        "five_second_narration_sha256": APPROVED_FIVE_SECOND_NARRATION_SHA256,
        "five_second_observed_cost_usd": FIVE_SECOND_OBSERVED_COST_USD,
        "five_second_reported_balance_usd": FIVE_SECOND_REPORTED_BALANCE_USD,
        "full_length_commercial_accepted": False,
        "thirty_second_commercial_blocked": True,
        "thirty_second_block_reason": (
            "The five-second walking-and-talking test is accepted. "
            "A full-length commercial still needs separate generation authorization and owner visual approval."
        ),
        "full_body_reference_ready": True,
        "full_body_reference_sha256": "02913dd3dddf06650d57d00bf664928a8a7bdf2ca77f3c3b645a78687bd428a2",
        "full_body_reference_prompt": FULL_BODY_REFERENCE_PROMPT,
        "presenter_identity": PRESENTER_IDENTITY,
        "storyboard": list(WALKING_STORYBOARD),
        "cartoon_identity_lock": CARTOON_IDENTITY_LOCK,
        "narration_plan": narration_pace_plan(" ".join(COMMERCIAL_SCRIPT_SEGMENTS)),
        "five_second_acceptance": prepare_five_second_acceptance(
            probe={"balance_confirmed": False, "prices": [], "credits": None},
        ),
        "rejected_commercial": rejected,
        "free_route": {
            "owner_recorded_narration": True,
            "genuine_walking_without_spend": False,
            "edge_tts_commercially_cleared": False,
        },
        "paid_generation": False,
        "live_payments": False,
        "offline_release_preparation": offline_release_preparation(),
        "offline_release_batch": _offline_release_batch(),
    }


def _offline_release_batch() -> dict[str, Any]:
    from app.core.nova.creative_studio.offline_release import offline_release_batch

    return offline_release_batch()


def offline_release_preparation() -> dict[str, Any]:
    """Offline commercial-release preparation. Does not generate paid media or approve a full-length commercial."""
    from app.core.nova.creative_studio.commercial_rights import commercial_release_cost_quote
    from app.core.nova.creative_studio.local_voice import dialogue_voice_pair, voice_catalog
    from app.core.nova.creative_studio.studio_checkout import checkout_readiness

    quote = commercial_release_cost_quote()
    stripe = checkout_readiness()
    voices = voice_catalog()
    dialogue = dialogue_turn_plan({
        "characters": [
            {"name": "Presenter", "voice": "en_US-ljspeech-medium", "identity_key": "approved-female-presenter"},
            {"name": "Colleague", "voice": "en_US-norman-medium", "identity_key": "local-male-colleague"},
        ],
        "timeline": [
            {"speaker": "Presenter", "start": 0.0, "end": 2.4, "text": "Welcome to AMICOR."},
            {"speaker": "Colleague", "start": 2.6, "end": 5.0, "text": "The draft is ready for review."},
        ],
    })
    return {
        "durations_seconds": [15, 30, 60],
        "preview_only": True,
        "paid_generation": False,
        "full_length_commercial_accepted": False,
        "storyboard": list(WALKING_STORYBOARD),
        "identity": PRESENTER_IDENTITY,
        "local_voice": {
            "engine": voices.get("engine"),
            "engine_license": voices.get("engine_license"),
            "paid_api": False,
            "voices_ready": all(row.get("ready") for row in voices.get("voices") or []),
        },
        "dialogue": {
            "voices": dialogue_voice_pair(),
            "plan": dialogue,
            "audible_dialogue_ready": False,
        },
        "captions_keep_amicor": True,
        "pronunciation": {"caption": "AMICOR", "spoken": "Ah-mih-kor", "approved": "AH-mih-kor"},
        "soundtrack": {
            "source": "synthetic_test",
            "rights": "RED",
            "commercial_bed_cleared": False,
        },
        "stripe": {
            "payment_mode": stripe.get("payment_mode"),
            "real_test_checkout_available": stripe.get("real_test_checkout_available"),
            "local_test_simulation_available": stripe.get("local_test_simulation_available"),
            "live_checkout_available": stripe.get("live_checkout_available"),
            "distinction": (
                "actual_stripe_test"
                if stripe.get("real_test_checkout_available")
                else "local_simulation_only"
            ),
        },
        "customer_price_usd": quote["customer_price_usd"],
        "estimated_internal_cost_usd": quote["estimated_total_usd"],
        "sales_enabled": False,
        "release_blockers": [
            "The rejected 30-second master is not approved.",
            "The five-second test is not full-length commercial acceptance.",
            "Genuine full-length walking motion is not generated in this offline pass.",
            "The soundtrack bed is a synthetic test tone, not a cleared commercial track.",
            "Stripe TEST keys are absent here, so checkout verification is local simulation only.",
            "Customer sale, publication, merge, and deployment stay blocked.",
        ],
    }


def thirty_second_generation_allowed(record: dict[str, Any] | None = None) -> bool:
    """Five-second acceptance does not authorize a full-length commercial."""
    status = record or current_acceptance_record()
    return (
        status.get("five_second_walking_talking_accepted") is True
        and status.get("full_length_commercial_authorized") is True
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
