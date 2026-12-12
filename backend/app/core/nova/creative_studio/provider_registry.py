"""Provider-independent engine registry for Creative Studio.

Selects engines by quality, reliability, cost, and commercial usage rights.
Does not add paid subscriptions. Prefer commercially permitted open-source /
already-authorized local tools when LIVE providers are off.
"""

from __future__ import annotations

from typing import Any

from .flags import creative_guardrails
from .professional_pipeline import provider_capability_matrix


ENGINE_CATALOG: list[dict[str, Any]] = [
    {
        "id": "edge_tts",
        "domain": "voice",
        "label": "Microsoft Edge TTS",
        "cost_class": "free",
        "commercial_rights": "check_microsoft_terms",
        "quality": 0.72,
        "reliability": 0.9,
        "authorized_default": True,
    },
    {
        "id": "openai_tts",
        "domain": "voice",
        "label": "OpenAI TTS",
        "cost_class": "paid",
        "commercial_rights": "openai_api_terms",
        "quality": 0.88,
        "reliability": 0.85,
        "authorized_default": False,
        "requires_live_flag": "VOICE_PROVIDER_LIVE_ENABLED",
    },
    {
        "id": "local_pillow_restore",
        "domain": "image_restore",
        "label": "Local Pillow Original Preservation",
        "cost_class": "free",
        "commercial_rights": "local_processing",
        "quality": 0.55,
        "reliability": 0.95,
        "authorized_default": True,
        "notes": "Non-generative; does not hallucinate missing detail.",
    },
    {
        "id": "openai_images",
        "domain": "image_generate",
        "label": "OpenAI Images",
        "cost_class": "paid",
        "commercial_rights": "openai_api_terms",
        "quality": 0.9,
        "reliability": 0.85,
        "authorized_default": False,
        "requires_live_flag": "IMAGE_PROVIDER_LIVE_ENABLED",
    },
    {
        "id": "fal_flux_schnell",
        "domain": "image_generate",
        "label": "fal Flux Schnell",
        "cost_class": "paid",
        "commercial_rights": "fal_terms",
        "quality": 0.86,
        "reliability": 0.8,
        "authorized_default": False,
    },
    {
        "id": "fal_kling_i2v",
        "domain": "video",
        "label": "fal Kling image-to-video",
        "cost_class": "paid",
        "commercial_rights": "fal_terms",
        "quality": 0.84,
        "reliability": 0.75,
        "authorized_default": False,
        "requires_live_flag": "VIDEO_PROVIDER_LIVE_ENABLED",
    },
    {
        "id": "fal_kling_lipsync",
        "domain": "lipsync",
        "label": "fal Kling lipsync",
        "cost_class": "paid",
        "commercial_rights": "fal_terms",
        "quality": 0.7,
        "reliability": 0.7,
        "authorized_default": False,
        "notes": "Prefer speech-length clips; unsuitable as sole walk-and-talk.",
    },
    {
        "id": "local_waveform_mouth",
        "domain": "lipsync",
        "label": "Local waveform mouth aperture",
        "cost_class": "free",
        "commercial_rights": "local_processing",
        "quality": 0.25,
        "reliability": 0.95,
        "authorized_default": True,
        "notes": "Animatic honesty only — not cinematic lip proof.",
    },
    {
        "id": "ffmpeg_assembly",
        "domain": "assembly",
        "label": "ffmpeg master assembly",
        "cost_class": "free",
        "commercial_rights": "local_processing",
        "quality": 0.8,
        "reliability": 0.98,
        "authorized_default": True,
    },
]


def list_engines(*, domain: str | None = None) -> list[dict[str, Any]]:
    rows = ENGINE_CATALOG
    if domain:
        rows = [e for e in rows if e["domain"] == domain]
    return [dict(e) for e in rows]


def select_engine(domain: str, *, prefer_free: bool = True) -> dict[str, Any]:
    guards = creative_guardrails()
    candidates = list_engines(domain=domain)
    if not candidates:
        raise ValueError(f"No engines registered for domain={domain}")

    def allowed(engine: dict[str, Any]) -> bool:
        flag = engine.get("requires_live_flag")
        if not flag:
            return bool(engine.get("authorized_default", False)) or not prefer_free
        return bool(guards.get(flag))

    usable = [e for e in candidates if allowed(e)]
    if prefer_free:
        free = [e for e in usable if e.get("cost_class") == "free"]
        pool = free or usable or candidates
    else:
        pool = usable or candidates

    def score(e: dict[str, Any]) -> float:
        cost_bonus = 0.15 if e.get("cost_class") == "free" else 0.0
        return float(e.get("quality") or 0) * 0.5 + float(e.get("reliability") or 0) * 0.35 + cost_bonus

    best = sorted(pool, key=score, reverse=True)[0]
    return {
        "domain": domain,
        "selected": best,
        "alternates": [e for e in candidates if e["id"] != best["id"]],
        "prefer_free": prefer_free,
        "matrix": provider_capability_matrix(),
    }


def registry_report() -> dict[str, Any]:
    domains = sorted({e["domain"] for e in ENGINE_CATALOG})
    return {
        "schema": "nova_provider_registry_v1",
        "domains": {d: select_engine(d, prefer_free=True) for d in domains},
        "policy": {
            "inspect_existing_before_new_deps": True,
            "no_paid_subscription_without_approval": True,
            "spending_limits_required": True,
            "private_assets_need_authorization": True,
            "preserve_originals_separately": True,
        },
        "guards": creative_guardrails(),
    }
