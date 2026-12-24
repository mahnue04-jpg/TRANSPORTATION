"""Reusable pronunciation dictionary for spoken brand names.

Captions keep the written brand. Speech uses a respelling that the local
voice engine actually pronounces as the approved form.
"""

from __future__ import annotations

import re
from typing import Any

# approved is the owner-facing pronunciation. spoken is the TTS respelling.
# Piper reads uppercase AH as the letters A and H, so the spoken form is Ah-mih-kor.
DEFAULT_PRONUNCIATIONS = {
    "getamicor.com": {
        "caption": "getamicor.com",
        "spoken": "get Ah-mih-kor dot com",
        "approved": "get AH-mih-kor dot com",
    },
    "AMICOR": {
        "caption": "AMICOR",
        "spoken": "Ah-mih-kor",
        "approved": "AH-mih-kor",
    },
}


def pronunciation_dictionary(extra: dict[str, dict[str, str]] | None = None) -> dict[str, dict[str, str]]:
    merged = {key: dict(value) for key, value in DEFAULT_PRONUNCIATIONS.items()}
    for brand, row in (extra or {}).items():
        caption = str(row.get("caption") or brand).strip()
        spoken = str(row.get("spoken") or "").strip()
        approved = str(row.get("approved") or spoken).strip()
        if not caption or not spoken:
            raise ValueError("Each brand pronunciation needs a caption form and a spoken form.")
        merged[caption] = {"caption": caption, "spoken": spoken, "approved": approved}
    return merged


def apply_pronunciation(script: str, extra: dict[str, dict[str, str]] | None = None) -> dict[str, Any]:
    caption = " ".join(str(script or "").split())
    if not caption:
        raise ValueError("A script is required.")
    spoken = caption
    applied = []
    dictionary = pronunciation_dictionary(extra)
    for brand, row in sorted(dictionary.items(), key=lambda item: len(item[0]), reverse=True):
        pattern = re.compile(r"\b" + re.escape(brand) + r"\b", re.IGNORECASE)
        if pattern.search(spoken):
            spoken = pattern.sub(row["spoken"], spoken)
            caption = pattern.sub(row["caption"], caption)
            applied.append({
                "brand": row["caption"],
                "spoken": row["spoken"],
                "approved": row["approved"],
            })
    return {
        "caption_script": caption,
        "spoken_script": spoken,
        "applied": applied,
    }


def caption_keeps_brand(caption_script: str, brand: str = "AMICOR") -> bool:
    text = str(caption_script or "")
    return brand in text and "Ah-mih-kor" not in text and "AH-mih-kor" not in text
