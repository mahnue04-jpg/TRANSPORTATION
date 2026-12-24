"""Commercial narration and soundtrack rights gates.

edge-tts and Microsoft Edge Read Aloud have no explicit commercial
redistribution license. Customer delivery stays blocked until narration and
soundtrack rights are verified.
"""

from __future__ import annotations

from typing import Any

CLEARED_NARRATION_ENGINES = {"owner_recorded", "nova-neural", "azure_speech_paid", "piper-local"}
CLEARED_SOUNDTRACK_SOURCES = {"amicor_original", "licensed"}


def narration_rights(metadata: dict[str, Any] | None) -> dict[str, Any]:
    meta = metadata or {}
    narration = meta.get("narration") if isinstance(meta.get("narration"), dict) else {}
    engine = str(narration.get("engine") or meta.get("narration_engine") or "").strip()
    consent = narration.get("consent") is True or meta.get("owner_narration_consent") is True
    license_name = str(narration.get("license") or meta.get("narration_license") or "").strip()
    if engine in {"edge-tts", "edge_tts", "microsoft_edge_read_aloud"} or not engine:
        return {
            "status": "RED",
            "engine": engine or "edge-tts",
            "commercial_redistribution": False,
            "reason": "edge-tts and Microsoft Edge Read Aloud have no explicit commercial redistribution license.",
        }
    voice_license = str(narration.get("voice_license") or meta.get("voice_license") or "").strip()
    if engine == "piper-local" and license_name == "commercial-cleared" and voice_license == "public-domain":
        return {
            "status": "GREEN",
            "engine": engine,
            "commercial_redistribution": True,
            "reason": "Local Piper narration uses a public-domain voice model and the archived MIT engine.",
        }
    if engine == "owner_recorded" and consent and license_name == "owner-recorded-consent":
        return {
            "status": "GREEN",
            "engine": engine,
            "commercial_redistribution": True,
            "reason": "Owner-recorded narration includes recorded consent.",
        }
    if engine == "piper-local":
        return {
            "status": "RED",
            "engine": engine,
            "commercial_redistribution": False,
            "reason": "Local Piper narration is cleared only with a public-domain voice model card.",
        }
    if engine in CLEARED_NARRATION_ENGINES and license_name == "commercial-cleared":
        return {
            "status": "GREEN",
            "engine": engine,
            "commercial_redistribution": True,
            "reason": "Narration provider license is recorded as commercial-cleared.",
        }
    return {
        "status": "RED",
        "engine": engine,
        "commercial_redistribution": False,
        "reason": "Narration commercial-use rights are not verified.",
    }


def soundtrack_rights(metadata: dict[str, Any] | None) -> dict[str, Any]:
    meta = metadata or {}
    source = str(meta.get("soundtrack_source") or meta.get("bed_source") or "").strip()
    provenance = str(meta.get("soundtrack_provenance") or "").strip()
    permitted = meta.get("soundtrack_commercial_use") is True
    if source == "amicor_original" and provenance and permitted:
        return {
            "status": "GREEN",
            "source": source,
            "commercial_use": True,
            "reason": "Original AMICOR-owned instrumental soundtrack with recorded provenance.",
        }
    if source == "licensed" and provenance and permitted and str(meta.get("soundtrack_license_id") or "").strip():
        return {
            "status": "GREEN",
            "source": source,
            "commercial_use": True,
            "reason": "Licensed soundtrack with recorded license terms.",
        }
    return {
        "status": "RED",
        "source": source or "unverified",
        "commercial_use": False,
        "reason": "Soundtrack rights are unverified. Synthetic test beds cannot be published.",
    }


def customer_delivery_rights(metadata: dict[str, Any] | None) -> dict[str, Any]:
    meta = metadata or {}
    narration = narration_rights(meta)
    mode = str(meta.get("audio_mode") or meta.get("soundtrack_mode") or "").strip()
    if mode == "narration_only":
        from app.core.nova.creative_studio.offline_release import narration_only_delivery_rights

        narration_only = narration_only_delivery_rights(meta)
        return {
            "allowed": narration_only["allowed"],
            "narration": narration,
            "soundtrack": {
                "status": "GREEN" if narration_only["allowed"] else "RED",
                "source": "none",
                "commercial_use": narration_only["allowed"],
                "reason": narration_only["reason"],
            },
            "audio_mode": "narration_only",
            "publication_blocked": not narration_only["allowed"],
        }
    soundtrack = soundtrack_rights(meta)
    allowed = narration["status"] == "GREEN" and soundtrack["status"] == "GREEN"
    return {
        "allowed": allowed,
        "narration": narration,
        "soundtrack": soundtrack,
        "publication_blocked": not allowed,
    }


def commercial_release_cost_quote() -> dict[str, Any]:
    """Planning quote for one 30s commercial. No provider call is made."""
    motion = 4.20
    lipsync = 0.42
    narration = 0.0
    soundtrack = 0.0
    processing = 0.05
    total = round(motion + lipsync + narration + soundtrack + processing, 4)
    return {
        "customer_price_usd": 49.00,
        "motion_usd": motion,
        "lipsync_usd": lipsync,
        "lipsync_unit": "usd_per_input_video_second",
        "lipsync_rate_usd": 0.014,
        "narration_usd": narration,
        "narration_rights": "local_piper_public_domain",
        "soundtrack_usd": soundtrack,
        "soundtrack_rights": "unverified",
        "processing_usd": processing,
        "estimated_total_usd": total,
        "live_payments": False,
        "paid_generation": False,
    }
