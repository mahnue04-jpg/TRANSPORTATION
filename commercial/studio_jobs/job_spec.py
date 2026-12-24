"""General Creative Studio job specification and capability gates.

This is not a Crystal-only order form. Unsupported durations and production
kinds fail closed. Paid generation stays off.
"""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlparse

SAFE_LINE_NAME = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
DEFAULT_CTA = "https://getamicor.com"
SUPPORTED_PRODUCTS = {"personal", "business", "growth", "operations", "work", "studio"}

# Honest capability matrix. Only existing-asset 30s presenter production is
# enabled in this isolated runner.
CAPABILITIES = {
    "studio_production": {
        "supported": True,
        "reason": "General production uses registered tenant assets. Uncleared rights fail closed.",
    },
    "existing_asset_commercial_30s": {
        "supported": True,
        "reason": "Crystal demo adapter only. Commercial narration and lip sync stay closed until rights are cleared.",
    },
    "commercial_60s": {
        "supported": False,
        "reason": "60-second commercial production stays on hold and is not started.",
    },
    "drama": {
        "supported": False,
        "reason": "Two-character drama remains a preview path without verified lip sync.",
    },
    "cartoon": {
        "supported": False,
        "reason": "Cartoon style prompts exist, but no cartoon production runner is authorized.",
    },
    "film": {
        "supported": False,
        "reason": "No film pipeline is implemented.",
    },
    "paid_generation": {
        "supported": False,
        "reason": "Paid image, video, voice, and talking-presenter providers stay owner-gated and off.",
    },
}


class JobSpecError(ValueError):
    pass


def safe_https_url(value: object) -> str:
    text = str(value or DEFAULT_CTA).strip() or DEFAULT_CTA
    parsed = urlparse(text)
    if parsed.scheme != "https" or not parsed.netloc or parsed.username or parsed.password:
        raise JobSpecError("CTA must be an https URL")
    return text


def normalize_lines(raw_lines: object) -> list[dict[str, Any]]:
    if not isinstance(raw_lines, list) or not raw_lines:
        raise JobSpecError("script lines are required")
    if len(raw_lines) > 8:
        raise JobSpecError("30-second existing-asset jobs support at most 8 caption lines")
    lines = []
    seen: set[str] = set()
    for index, row in enumerate(raw_lines):
        if not isinstance(row, dict):
            raise JobSpecError("each script line must be an object")
        name = str(row.get("name") or f"line{index}")
        if not SAFE_LINE_NAME.fullmatch(name):
            raise JobSpecError(f"unsafe line name: {name}")
        if name in seen:
            raise JobSpecError(f"duplicate line name: {name}")
        seen.add(name)
        text = str(row.get("text") or "").strip()
        if not text:
            raise JobSpecError(f"line {name} is empty")
        lines.append(
            {
                "name": name,
                "start": float(row.get("start", index * 3.5)),
                "text": text,
                "spoken": str(row.get("spoken") or text),
            }
        )
    return lines


def validate_job_spec(payload: dict[str, Any]) -> dict[str, Any]:
    kind = str(payload.get("job_kind") or payload.get("kind") or "existing_asset_commercial_30s")
    capability = CAPABILITIES.get(kind)
    if capability is None:
        raise JobSpecError(f"unknown job kind: {kind}")
    if not capability["supported"]:
        raise JobSpecError(capability["reason"])
    if payload.get("paid_generation") is True:
        raise JobSpecError(CAPABILITIES["paid_generation"]["reason"])
    if kind == "studio_production":
        from commercial.production.engine import ProductionError
        from commercial.production.registry import RegistryError
        from commercial.production.studio_job import validate_studio_job

        try:
            return validate_studio_job(payload)
        except (ProductionError, RegistryError) as exc:
            raise JobSpecError(str(exc)) from exc
    duration = int(payload.get("duration_seconds", 30))
    if duration != 30:
        raise JobSpecError("only 30-second existing-asset jobs are enabled")
    character = str(payload.get("character_id") or "crystal")
    if character != "crystal":
        raise JobSpecError("only the existing Crystal presenter asset pack is available")
    asset_pack = str(payload.get("asset_pack") or "crystal-existing-footage")
    if asset_pack != "crystal-existing-footage":
        raise JobSpecError("requested asset pack is not available in this isolated runner")
    products = payload.get("products") or sorted(SUPPORTED_PRODUCTS)
    if not isinstance(products, list) or not products:
        raise JobSpecError("select at least one product")
    cleaned_products = []
    for item in products:
        name = str(item)
        if name not in SUPPORTED_PRODUCTS:
            raise JobSpecError(f"unknown product: {name}")
        cleaned_products.append(name)
    script = payload.get("script") if isinstance(payload.get("script"), dict) else {}
    lines = normalize_lines(payload.get("lines") or script.get("lines"))
    return {
        "job_kind": kind,
        "duration_seconds": 30,
        "character_id": character,
        "asset_pack": asset_pack,
        "products": cleaned_products,
        "lines": lines,
        "cta_url": safe_https_url(payload.get("cta_url", DEFAULT_CTA)),
        "paid_generation": False,
        "notes": str(payload.get("notes") or ""),
        "narration_rate": _narration_rate(payload.get("narration_rate") or payload.get("speech_rate")),
    }


def _narration_rate(value: object) -> str:
    text = str(value or "+0%").strip()
    aliases = {"slow": "-12%", "natural": "+0%", "brisk": "+12%"}
    if text.lower() in aliases:
        return aliases[text.lower()]
    if re.fullmatch(r"[+-]\d{1,2}%", text):
        return text
    raise JobSpecError("narration rate must be a percent such as -12%, +0%, or +12%")
