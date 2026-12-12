"""Approximate phoneme planning from authorized local resources (espeak-ng).

This is NOT audio-aligned viseme proof. Edge-TTS does not expose phoneme streams.
Azure Speech visemes remain gated/paid. Use these estimates only for planning and
caption spacing — never claim true lip-phoneme accuracy from this module alone.
"""

from __future__ import annotations

import re
import shutil
import subprocess
from typing import Any


def espeak_available() -> bool:
    return bool(shutil.which("espeak-ng") or shutil.which("espeak"))


def approximate_phonemes(text: str) -> dict[str, Any]:
    bin_name = shutil.which("espeak-ng") or shutil.which("espeak")
    if not bin_name:
        return {
            "supported": False,
            "engine": None,
            "phonemes": [],
            "honesty": "espeak not installed; no local phoneme approximation available.",
            "audio_aligned": False,
            "suitable_as_lipsync_proof": False,
        }
    # IPA-ish dump
    run = subprocess.run(
        [bin_name, "-q", "--ipa", "-v", "en-us", str(text)],
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    ipa = (run.stdout or "").strip()
    # Split roughly into tokens
    phones = [p for p in re.split(r"\s+", ipa) if p]
    return {
        "supported": True,
        "engine": bin_name,
        "ipa_line": ipa[:2000],
        "phoneme_tokens": phones[:500],
        "token_count": len(phones),
        "audio_aligned": False,
        "suitable_as_lipsync_proof": False,
        "honesty": (
            "espeak-ng IPA is a grapheme→phone estimate for planning only. "
            "It is not timed to the waveform and is not professional lip-sync proof."
        ),
        "recommended_true_phoneme_path": "Azure Speech visemes (paid/gated) or provider talking-head viseme streams when authorized",
    }


def lipsync_engine_evaluation() -> dict[str, Any]:
    return {
        "schema": "nova_lipsync_engine_evaluation_v1",
        "kling": {
            "authorized_now": True,
            "acceptable_for_continuous_walk_talk": False,
            "acceptable_for_speech_length_still_talk": "conditional",
            "defects": ["mouth_through_silence_when_padded", "weak_cross_cut_coarticulation"],
        },
        "local_waveform": {
            "authorized_now": True,
            "quality": "animatic_only",
            "silence_aware": True,
        },
        "espeak_ipa_planning": approximate_phonemes("AMICOR Nova getamicor.com"),
        "azure_viseme": {
            "authorized_now": False,
            "reason": "paid — disabled without owner approval",
            "phoneme_aware": True,
        },
        "did_talking_presenter": {
            "authorized_now": False,
            "reason": "LIVE talking-presenter flag + spend approval required",
        },
        "policy": {
            "human_watch_listen_required": True,
            "mouth_visible_not_proof": True,
            "no_paid_submit_without_owner_approval": True,
        },
    }
