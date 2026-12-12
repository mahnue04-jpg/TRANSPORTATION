"""Permanent AMICOR brand pronunciation dictionary.

Display captions always keep brand spelling. Speech synthesis uses a separate
spoken form. Owner must preview and approve before paid presenter generation.
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


# Recovered from prior Creative Studio contracts:
# - OpenAI presenter + D-ID SSML: "AM ih core"
# - Local edge-tts walking commercial (C_amicor_full30): "AH-mih-kor"
# Owner must audition and approve; do not guess from rejected Genova audio.
PRONUNCIATION_VARIANTS = {
    "am_ih_core": {
        "id": "am_ih_core",
        "label": "AM ih core (preferred starting point — subject to owner approval)",
        "amicor": "AM ih core",
        "source": "providers.OpenAIVoiceProvider + FalKling/D-ID SSML alias",
        "status": "preferred_starting_point",
        "rejected": False,
    },
    "ah_mih_kor": {
        "id": "ah_mih_kor",
        "label": "AH-mih-kor (REJECTED — owner listening rejected)",
        "amicor": "AH-mih-kor",
        "source": "walking_presenter.AMICOR_SPOKEN / C_amicor_full30_render.json",
        "status": "rejected",
        "rejected": True,
        "rejection_reason": "Owner rejected AH-mih-kor rendition; do not use for new auditions or commercials.",
    },
}

PREFERRED_VARIANT_ID = "am_ih_core"
REJECTED_VARIANT_IDS = frozenset({"ah_mih_kor"})

# Owner-provided pronunciation reference recordings (WAV/MP3 paths), keyed by brand term.
_OWNER_REFERENCES: dict[str, dict[str, Any]] = {}


DEFAULT_DICTIONARY: dict[str, dict[str, str]] = {
    # spoken_am_ih_core uses "Ammicor" TTS spelling so Edge Neural renders closer to
    # AM-ih-core. Independent ASR hears "am a core" (not "my age core"). Captions keep AMICOR.
    "AMICOR": {
        "display": "AMICOR",
        "spoken_am_ih_core": "Ammicor",
        "spoken_ah_mih_kor": "AH-mih-kor",
        "spoken_intent": "AM ih core",
    },
    "AMICOR Nova": {
        "display": "AMICOR Nova",
        "spoken_am_ih_core": "Ammicor Nova",
        "spoken_ah_mih_kor": "AH-mih-kor Nova",
        "spoken_intent": "AM ih core Nova",
    },
    "AMICOR HEALTH ISF LLC": {
        "display": "AMICOR HEALTH ISF LLC",
        "spoken_am_ih_core": "Ammicor Health I S F L L C",
        "spoken_ah_mih_kor": "AH-mih-kor Health I S F L L C",
        "spoken_intent": "AM ih core Health I S F L L C",
    },
    "getamicor.com": {
        "display": "getamicor.com",
        "spoken_am_ih_core": "get Ammicor dot com",
        "spoken_ah_mih_kor": "get AH-mih-kor dot com",
        "spoken_intent": "get AM ih core dot com",
    },
    "getamicor.com/nova-today": {
        "display": "getamicor.com/nova-today",
        "spoken_am_ih_core": "get Ammicor dot com slash nova today",
        "spoken_ah_mih_kor": "get AH-mih-kor dot com slash nova today",
        "spoken_intent": "get AM ih core dot com slash nova today",
    },
    "Nova Creative Studio": {
        "display": "Nova Creative Studio",
        "spoken_am_ih_core": "Nova Creative Studio",
        "spoken_ah_mih_kor": "Nova Creative Studio",
    },
    "Nova Growth Agent": {
        "display": "Nova Growth Agent",
        "spoken_am_ih_core": "Nova Growth Agent",
        "spoken_ah_mih_kor": "Nova Growth Agent",
    },
    "Nova Operations Agent": {
        "display": "Nova Operations Agent",
        "spoken_am_ih_core": "Nova Operations Agent",
        "spoken_ah_mih_kor": "Nova Operations Agent",
    },
    "VoiceLedger Pro": {
        "display": "VoiceLedger Pro",
        "spoken_am_ih_core": "Voice Ledger Pro",
        "spoken_ah_mih_kor": "Voice Ledger Pro",
    },
    "Work & Revenue": {
        "display": "Work & Revenue",
        "spoken_am_ih_core": "Work and Revenue",
        "spoken_ah_mih_kor": "Work and Revenue",
    },
    "Genova": {
        "display": "Genova",
        "spoken_am_ih_core": "Jen-oh-vah",
        "spoken_ah_mih_kor": "Jen-oh-vah",
    },
}


@dataclass
class PronunciationApproval:
    variant_id: str | None = None
    approved: bool = False
    approved_at: str | None = None
    approved_by: str | None = None
    notes: str = ""
    audition_asset_ids: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


_APPROVAL = PronunciationApproval()
_CUSTOM: dict[str, dict[str, str]] = {}


def brand_dictionary() -> dict[str, dict[str, str]]:
    merged = deepcopy(DEFAULT_DICTIONARY)
    merged.update(deepcopy(_CUSTOM))
    return merged


def pronunciation_variants() -> dict[str, Any]:
    return deepcopy(PRONUNCIATION_VARIANTS)


def preferred_variant_id() -> str:
    return PREFERRED_VARIANT_ID


def is_rejected_variant(variant_id: str) -> bool:
    return variant_id in REJECTED_VARIANT_IDS or bool(
        PRONUNCIATION_VARIANTS.get(variant_id, {}).get("rejected")
    )


def approval_state() -> dict[str, Any]:
    state = _APPROVAL.as_dict()
    state["preferred_starting_point"] = PREFERRED_VARIANT_ID
    state["rejected_variants"] = sorted(REJECTED_VARIANT_IDS)
    state["owner_references"] = deepcopy(_OWNER_REFERENCES)
    return state


def register_owner_pronunciation_reference(
    term: str,
    *,
    audio_path: str,
    notes: str = "",
) -> dict[str, Any]:
    """Store an owner-recorded reference for a brand term (company name / website)."""
    path = str(audio_path).strip()
    if not path:
        raise ValueError("audio_path required")
    key = term.strip()
    _OWNER_REFERENCES[key] = {
        "term": key,
        "audio_path": path,
        "notes": notes,
        "registered_at": _now(),
    }
    _APPROVAL.approved = False
    _APPROVAL.approved_at = None
    return deepcopy(_OWNER_REFERENCES[key])


def owner_references() -> dict[str, Any]:
    return deepcopy(_OWNER_REFERENCES)


def set_custom_entry(key: str, *, display: str, spoken_am_ih_core: str, spoken_ah_mih_kor: str) -> dict[str, str]:
    row = {
        "display": display.strip(),
        "spoken_am_ih_core": spoken_am_ih_core.strip(),
        "spoken_ah_mih_kor": spoken_ah_mih_kor.strip(),
    }
    _CUSTOM[key.strip()] = row
    # Changing dictionary invalidates prior approval.
    _APPROVAL.approved = False
    _APPROVAL.approved_at = None
    return row


def apply_spoken(script: str, *, variant_id: str | None = None) -> str:
    """Return TTS-only spoken text. Never use this string for captions."""
    import re

    variant = variant_id or _APPROVAL.variant_id or PREFERRED_VARIANT_ID
    if variant not in PRONUNCIATION_VARIANTS:
        raise ValueError(f"Unknown pronunciation variant: {variant}")
    if is_rejected_variant(variant):
        raise PermissionError(
            f"Pronunciation variant '{variant}' is rejected and cannot be used for new synthesis."
        )
    field = "spoken_am_ih_core" if variant == "am_ih_core" else "spoken_ah_mih_kor"
    text = " ".join(str(script or "").split())
    # Longer keys first.
    keys = sorted(brand_dictionary().keys(), key=len, reverse=True)
    for key in keys:
        spoken = brand_dictionary()[key][field]
        text = re.sub(rf"\b{re.escape(key)}\b", spoken, text, flags=re.IGNORECASE)
    # Bare getamicor.com if still present.
    if "getamicor.com" in text.lower():
        text = re.sub(
            r"\bgetamicor\.com\b",
            brand_dictionary()["getamicor.com"][field],
            text,
            flags=re.IGNORECASE,
        )
    return text


def caption_text(script: str) -> str:
    """Customer-facing caption text — brand spelling only, never phonetics."""
    import re

    text = " ".join(str(script or "").split())
    # Strip known phonetic leaks if a caller accidentally passes spoken text.
    text = re.sub(r"\bAH-mih-kor\b", "AMICOR", text, flags=re.IGNORECASE)
    text = re.sub(r"\bAM\s+ih\s+core\b", "AMICOR", text, flags=re.IGNORECASE)
    text = re.sub(r"\bAmmicor\b", "AMICOR", text, flags=re.IGNORECASE)
    text = re.sub(r"\bAmakor\b", "AMICOR", text, flags=re.IGNORECASE)
    return text


def approve_variant(
    variant_id: str,
    *,
    approved_by: str = "owner",
    notes: str = "",
    audition_asset_ids: list[str] | None = None,
) -> dict[str, Any]:
    if variant_id not in PRONUNCIATION_VARIANTS:
        raise ValueError(f"Unknown pronunciation variant: {variant_id}")
    if is_rejected_variant(variant_id):
        raise PermissionError(
            f"Cannot approve rejected pronunciation variant '{variant_id}'."
        )
    _APPROVAL.variant_id = variant_id
    _APPROVAL.approved = True
    _APPROVAL.approved_at = _now()
    _APPROVAL.approved_by = approved_by
    _APPROVAL.notes = notes
    _APPROVAL.audition_asset_ids = list(audition_asset_ids or [])
    return approval_state()


def require_approved_variant() -> str:
    if not _APPROVAL.approved or not _APPROVAL.variant_id:
        raise PermissionError("Brand pronunciation is not owner-approved.")
    return _APPROVAL.variant_id


def recovered_commercial_script() -> str:
    """Script from the earlier local full-30 commercial (C_amicor_full30_render)."""
    return (
        "Meet AMICOR Nova — one trusted workspace for freight, creative, and growth. "
        "Busywork piles up fast for owners, and it steals focus from work that matters. "
        "Nova helps organize requests, follow-ups, documents, and next steps, with drafts you review first. "
        "Plan the work, prove the quality, and deliver with owner control. "
        "Keep ownership with you at every step. "
        "Visit getamicor.com to explore AMICOR Nova today."
    )


def recovered_settings() -> dict[str, Any]:
    return {
        "schema": "nova_recovered_commercial_settings_v1",
        "thirty_second": {
            "found": True,
            "artifact": "evidence/creative_studio/productions/C_amicor_full30_render.json",
            "audio": "evidence/creative_studio/productions/C_amicor_commercial_30s.wav",
            "captions": "evidence/creative_studio/productions/C_amicor_commercial_30s.srt",
            "script": recovered_commercial_script(),
            "voice": "en-US-JennyNeural",
            "provider": "edge-tts",
            "speech_rate": "+8%",
            "narration_duration_seconds": 27.79,
            "caption_method": "word_level_timed_srt_from_speech",
            "lip_sync_method": "local_waveform_mouth_aperture (not Kling)",
            "assembly": "single_continuous_narration + local walking commercial",
            "end_card": "getamicor.com/nova-today",
            "pronunciation_edge_tts": "AH-mih-kor",
            "pronunciation_openai_did_contract": "AM ih core",
            "honesty": "Prepared Genova plate + local walk-illusion — not fal/Kling photoreal",
        },
        "sixty_second": {
            "found": False,
            "note": "No 60-second commercial narration or render package was located in current repos/evidence.",
        },
        "what_changed_in_rejected_genova": [
            "Script split into six forced ~5s lines instead of one continuous master narration",
            "Speech rate moved from recovered +8% to -4%/-8%",
            "Kling lipsync applied to short lines padded toward 5s (mouth through silence)",
            "Captions used fixed slots then imperfect remaster timing",
            "Pronunciation used AH-mih-kor without owner audition against AM ih core contract",
        ],
    }
