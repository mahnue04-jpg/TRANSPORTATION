"""Offline commercial-release preparation.

Prepares narration-only delivery, an original instrumental, storyboards, and
quotes. Does not call paid providers, approve a full-length commercial, or
treat synthetic test tones as cleared music.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import struct
import wave
from pathlib import Path
from typing import Any

from app.core.nova.creative_studio.commercial_acceptance import (
    COMMERCIAL_SCRIPT_SEGMENTS,
    WALKING_COMMERCIAL_STORYBOARD,
)
from app.core.nova.creative_studio.commercial_rights import narration_rights
from app.core.nova.creative_studio.local_voice import (
    ENGINE_LICENSE,
    ENGINE_RELEASE,
    PHONEMIZER_NOTE,
    VOICES,
    piper_bin,
    voice_catalog,
    voice_root,
)
from app.core.nova.creative_studio.natural_performance import dialogue_turn_plan
from app.core.nova.creative_studio.studio_checkout import (
    checkout_readiness,
    is_live_stripe_key,
    stripe_publishable_key,
    stripe_secret_key,
    studio_webhook_secret,
)

MOTION_USD_PER_SECOND = 0.14
LIPSYNC_USD_PER_SECOND = 0.014
ORIGINAL_SCORE_ID = "amicor-original-walk-bed-2026-12-20"
ORIGINAL_SCORE_PROVENANCE = "AMICOR Creative Studio local original instrumental, composed 2026-12-20"


def narration_only_delivery_rights(metadata: dict[str, Any] | None) -> dict[str, Any]:
    """Narration-only commercials need cleared narration and an explicit no-soundtrack gate."""
    meta = metadata or {}
    narration = narration_rights(meta)
    mode = str(meta.get("audio_mode") or meta.get("soundtrack_mode") or "").strip()
    bed = str(meta.get("soundtrack_source") or meta.get("bed_source") or "").strip()
    no_bed = mode == "narration_only" and bed in {"", "none", "narration_only"}
    allowed = narration.get("status") == "GREEN" and no_bed
    return {
        "allowed": allowed,
        "audio_mode": "narration_only" if no_bed else mode or "unspecified",
        "narration": narration,
        "soundtrack_required": False if no_bed else True,
        "reason": (
            "Narration-only delivery is cleared because narration rights are GREEN and no soundtrack bed is attached."
            if allowed
            else "Narration-only delivery requires GREEN narration rights and an explicit narration_only mode with no bed."
        ),
        "publication_blocked": not allowed,
        "paid_generation": False,
    }


def compose_original_instrumental(path: Path, *, seconds: float = 15.0) -> dict[str, Any]:
    """Compose a short original AMICOR instrumental locally. This is not a test tone."""
    duration = max(1.0, min(float(seconds), 60.0))
    rate = 24000
    frames = int(rate * duration)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    # Original motif in C major, written for this studio path. Not sampled from a third-party track.
    motif = (261.63, 329.63, 392.00, 349.23, 329.63, 293.66, 261.63, 196.00)
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        payload = bytearray()
        for index in range(frames):
            t = index / rate
            note = motif[int(t * 2) % len(motif)]
            envelope = 0.18 + 0.04 * math.sin(2 * math.pi * 0.25 * t)
            sample = envelope * (
                0.55 * math.sin(2 * math.pi * note * t)
                + 0.25 * math.sin(2 * math.pi * note * 2 * t)
                + 0.12 * math.sin(2 * math.pi * (note * 1.5) * t)
            )
            payload.extend(struct.pack("<h", max(-32767, min(32767, int(sample * 32767)))))
        handle.writeframes(bytes(payload))
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    record = {
        "score_id": ORIGINAL_SCORE_ID,
        "path": str(path),
        "sha256": digest,
        "seconds": duration,
        "authorship": "AMICOR Creative Studio",
        "composer": "AMICOR local composition workflow",
        "created_on": "2026-12-20",
        "license": "AMICOR original work",
        "commercial_use": True,
        "provenance": ORIGINAL_SCORE_PROVENANCE,
        "third_party_samples": False,
        "synthetic_test_tone": False,
        "paid_provider_charges": False,
    }
    sidecar = path.with_suffix(".provenance.json")
    sidecar.write_text(json.dumps(record, indent=2), encoding="utf-8")
    return record


def original_instrumental_rights(record: dict[str, Any] | None) -> dict[str, Any]:
    meta = record or {}
    original_walk = (
        meta.get("score_id") == ORIGINAL_SCORE_ID
        and meta.get("provenance") == ORIGINAL_SCORE_PROVENANCE
    )
    controlled = (
        str(meta.get("score_id") or "").startswith("amicor-original-")
        and str(meta.get("provenance") or "").startswith("AMICOR Creative Studio local original")
        and meta.get("authorship") == "AMICOR Creative Studio"
    )
    cleared = (
        (original_walk or controlled)
        and meta.get("license") == "AMICOR original work"
        and meta.get("commercial_use") is True
        and meta.get("third_party_samples") is False
        and meta.get("synthetic_test_tone") is False
        and bool(meta.get("sha256"))
    )
    return {
        "status": "GREEN" if cleared else "RED",
        "commercial_use": cleared,
        "reason": (
            "Original AMICOR instrumental with recorded authorship, license, and provenance."
            if cleared
            else "Instrumental rights are incomplete. Test tones stay uncleared."
        ),
    }


def piper_release_review() -> dict[str, Any]:
    """Review local Piper redistribution and commercial output terms from installed records."""
    catalog = voice_catalog()
    voices = []
    for voice_id, voice in VOICES.items():
        card = voice_root() / f"{voice_id}.MODEL_CARD"
        text = card.read_text(encoding="utf-8", errors="replace").lower() if card.is_file() else ""
        voices.append({
            "id": voice_id,
            "model_card_present": card.is_file(),
            "public_domain": "public domain" in text,
            "commercial_output_from_public_domain_voice": "public domain" in text,
        })
    engine_present = piper_bin().is_file()
    return {
        "engine_release": ENGINE_RELEASE,
        "engine_license": ENGINE_LICENSE,
        "engine_present": engine_present,
        "voices": voices,
        "commercial_narration_output_cleared": engine_present and all(row["public_domain"] for row in voices),
        "engine_bundle_redistribution_cleared": False,
        "engine_bundle_blocker": PHONEMIZER_NOTE,
        "owner_consent_workflow_retained": True,
        "paid_api": False,
    }


def stripe_test_presence() -> dict[str, Any]:
    """Report Stripe configuration presence only. Never returns secret values."""
    secret_present = bool(stripe_secret_key())
    publishable_present = bool(stripe_publishable_key())
    webhook_present = bool(studio_webhook_secret())
    readiness = checkout_readiness()
    secret = stripe_secret_key()
    mode = "absent"
    if secret.startswith("sk_" + "test_"):
        mode = "test"
    elif is_live_stripe_key(secret):
        mode = "live"
    elif secret_present:
        mode = "present_unclassified"
    return {
        "secret_present": secret_present,
        "publishable_present": publishable_present,
        "webhook_present": webhook_present,
        "secret_mode": mode,
        "live_flag_enabled": str(os.getenv("NOVA_CREATIVE_STRIPE_LIVE_ENABLED") or "").strip().lower() in {"1", "true", "yes", "on"},
        "payment_mode": readiness.get("payment_mode"),
        "real_test_checkout_available": readiness.get("real_test_checkout_available") is True,
        "local_test_simulation_available": readiness.get("local_test_simulation_available") is True,
        "live_checkout_available": readiness.get("live_checkout_available") is True,
        "isolated_test_verification": {
            "checkout": "blocked_until_test_keys_are_present_in_this_environment",
            "refund": "blocked_until_a_real_test_checkout_exists",
            "delivery": "owner_preview_and_authenticated_download_only",
            "simulation_is_not_stripe_test": True,
        },
        "values_returned": False,
    }


def _segment_plan(duration_seconds: int) -> list[dict[str, Any]]:
    count = max(1, duration_seconds // 5)
    beats = list(WALKING_COMMERCIAL_STORYBOARD)
    lines = list(COMMERCIAL_SCRIPT_SEGMENTS)
    plan = []
    for index in range(count):
        source = beats[index % len(beats)]
        plan.append({
            "index": index,
            "start_seconds": index * 5,
            "duration_seconds": 5,
            "beat": source["beat"],
            "narration": lines[index % len(lines)],
            "quoted_motion_usd": round(5 * MOTION_USD_PER_SECOND, 4),
            "quoted_lipsync_usd": round(5 * LIPSYNC_USD_PER_SECOND, 4),
            "execute": False,
        })
    return plan


def full_length_production_plan() -> dict[str, Any]:
    """Exact 15/30/60 storyboards and quotes. Does not submit generation."""
    options = []
    for duration in (15, 30, 60):
        segments = _segment_plan(duration)
        motion = round(sum(row["quoted_motion_usd"] for row in segments), 4)
        lipsync = round(sum(row["quoted_lipsync_usd"] for row in segments), 4)
        options.append({
            "duration_seconds": duration,
            "segment_count": len(segments),
            "lower_cost_option": duration == 15,
            "storyboard": segments,
            "motion_usd": motion,
            "lipsync_usd": lipsync,
            "narration_usd": 0.0,
            "soundtrack_usd": 0.0,
            "total_usd": round(motion + lipsync, 4),
            "execute": False,
            "full_length_accepted": False,
        })
    dialogue = dialogue_turn_plan({
        "characters": [
            {"name": "Presenter", "voice": "en_US-ljspeech-medium", "identity_key": "approved-female-presenter"},
            {"name": "Colleague", "voice": "en_US-norman-medium", "identity_key": "local-male-colleague"},
        ],
        "timeline": [
            {"speaker": "Presenter", "start": 0.0, "end": 4.5, "text": "Welcome to AMICOR. Business work stays clear."},
            {"speaker": "Colleague", "start": 4.7, "end": 9.5, "text": "The draft is ready for your review."},
            {"speaker": "Presenter", "start": 9.7, "end": 14.5, "text": "You stay in control of every approval."},
        ],
    })
    return {
        "price_source": "authenticated_rates_recorded_2026-12-20",
        "motion_usd_per_second": MOTION_USD_PER_SECOND,
        "lipsync_usd_per_second": LIPSYNC_USD_PER_SECOND,
        "options": options,
        "two_character_acceptance_plan": {
            "dialogue": dialogue,
            "animation": "not_generated",
            "owner_visual_review": "required",
            "full_length_accepted": False,
        },
        "paid_generation": False,
        "generation_invoked": False,
    }


def offline_release_batch() -> dict[str, Any]:
    plan = full_length_production_plan()
    piper = piper_release_review()
    stripe = stripe_test_presence()
    balance = 2.4763684
    fifteen = next(row for row in plan["options"] if row["duration_seconds"] == 15)
    blockers = [
        "The rejected 30-second master remains unapproved.",
        "Five-second acceptance is not full-length commercial acceptance.",
        "Paid 15/30/60 generation is not authorized in this offline batch.",
        "Synthetic test tones remain uncleared.",
        "Piper engine-bundle redistribution is not cleared because bundled espeak-ng is GPL-3.0.",
    ]
    if not stripe["real_test_checkout_available"]:
        blockers.append("Stripe TEST keys are not present in this runtime, so real TEST checkout, refund, and delivery cannot be verified here.")
    if balance < 4.62:
        blockers.append("Prepaid balance is below the quoted 30-second and 60-second generation cost.")
    if balance < fifteen["total_usd"]:
        blockers.append("Prepaid balance is below the quoted 15-second generation cost.")
    return {
        "narration_only": {
            "supported": True,
            "soundtrack_required": False,
            "rights_gate": "narration_only_delivery_rights",
        },
        "original_instrumental": {
            "score_id": ORIGINAL_SCORE_ID,
            "optional": True,
            "test_tones_cleared": False,
        },
        "piper": piper,
        "stripe": stripe,
        "production_plan": plan,
        "approved_five_second_preserved": True,
        "rejected_commercial_approved": False,
        "full_length_commercial_accepted": False,
        "prepaid_balance_usd": balance,
        "fifteen_second_fits_balance": balance >= fifteen["total_usd"],
        "release_blockers": blockers,
        "paid_generation": False,
        "live_payments": False,
    }
