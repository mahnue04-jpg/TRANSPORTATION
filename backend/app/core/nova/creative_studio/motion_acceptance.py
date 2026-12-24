"""Owner-authorized 5s Kling v3 motion acceptance.

Uses the existing Kling v3 adapter. Combined motion quote must stay within
$1.40 and the cumulative $6 prepaid ceiling. No automatic retries. The 30s
commercial is prepared only and is not submitted.
"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
from typing import Any

from app.core.nova.creative_studio.genuine_motion import (
    DEFAULT_COMMERCIAL_SCRIPT_30S,
    activate_genuine_motion_session_live,
    assert_budget_allows,
    commercial_script_segments,
    restore_genuine_motion_session_live,
)
from app.core.nova.creative_studio.kling import MODEL_V3, FalKlingV3VideoProvider
from app.core.nova.creative_studio.provider_acceptance import (
    ACCEPTANCE_CEILING_USD,
    MOTION_MODEL,
    _motion_cost,
    _price_map,
    assert_acceptance_spend_allowed,
    probe_fal_readonly,
)
from app.core.nova.creative_studio.providers import _resolve_creative_media_url

MOTION_STAGE_CAP_USD = 1.40
CLIP_SECONDS = 5

CARTOON_MOTION_PROMPT = (
    "Animate this exact single cartoon character. Keep the same face, large dark eyes, "
    "long dark hair in a side ponytail, teal jacket, white shirt, brown shoes, body "
    "proportions and cartoon animation style. Show the full body. She walks naturally "
    "with a small conversational gesture. Locked camera and stable plain background. "
    "Exactly one character. No second figure, no identity change, no hairstyle change, "
    "no text, no logo. Dialogue audio is added only in a later approved lip-sync pass."
)
PHOTOREAL_MOTION_PROMPT = (
    "Animate this exact woman as a full-body walking presenter. Keep the same face, short "
    "black hair, navy jacket, white blouse, gold earring and complexion. Show her head to "
    "toe in a stable office. She walks naturally with arm swing and a calm conversational "
    "expression. Locked camera. No identity change, no morphing, no chest-up crop, "
    "no frozen body, no text, no logo."
)
CARTOON_NEGATIVE = (
    "second person, extra character, identity change, different hairstyle, different jacket, "
    "photorealistic, morphing face, blur, text, watermark"
)
PHOTOREAL_NEGATIVE = (
    "identity change, different face, different hair, different clothing, morphing, "
    "extra limbs, background shake, blur, text, watermark, cartoon"
)


def quote_motion_acceptance(*, probe: dict[str, Any] | None = None) -> dict[str, Any]:
    checked = probe if probe is not None else probe_fal_readonly()
    prices = _price_map(checked)
    per_clip = _motion_cost(CLIP_SECONDS, prices)
    combined = round(per_clip * 2, 4)
    rate = prices.get(MOTION_MODEL) or {}
    return {
        "model": MODEL_V3,
        "unit_price_usd": rate.get("unit_price"),
        "unit": rate.get("unit"),
        "price_source": rate.get("source"),
        "clip_seconds": CLIP_SECONDS,
        "per_clip_usd": per_clip,
        "combined_usd": combined,
        "stage_cap_usd": MOTION_STAGE_CAP_USD,
        "generate_audio": False,
        "within_stage_cap": combined <= MOTION_STAGE_CAP_USD,
    }


def prepare_commercial_30s(*, photoreal_reference: str, spent_usd: float, probe: dict[str, Any] | None = None) -> dict[str, Any]:
    checked = probe if probe is not None else probe_fal_readonly()
    prices = _price_map(checked)
    i2v = round(_motion_cost(30, prices), 4)
    lipsync_rate = prices.get("fal-ai/kling-video/lipsync/audio-to-video") or {}
    segments = commercial_script_segments(DEFAULT_COMMERCIAL_SCRIPT_30S, segment_count=6)
    remaining = round(ACCEPTANCE_CEILING_USD - float(spent_usd), 4)
    return {
        "id": "amicor_commercial_30s",
        "execute": False,
        "blocked_until": "owner_visual_approval_of_5s_walking_and_talking",
        "presenter_reference": photoreal_reference,
        "duration_seconds": 30,
        "segment_seconds": 5,
        "segments": segments,
        "model": MODEL_V3,
        "quoted_i2v_usd": i2v,
        "lipsync_unit_price_usd": lipsync_rate.get("unit_price"),
        "lipsync_unit": lipsync_rate.get("unit"),
        "remaining_ceiling_usd": remaining,
        "fits_remaining_ceiling": i2v <= remaining,
        "script": DEFAULT_COMMERCIAL_SCRIPT_30S,
    }


def _clip_brief(*, image_path: Path, prompt: str, negative: str) -> dict[str, Any]:
    return {
        "prompt_image_url": str(image_path),
        "prompt_text": prompt,
        "negative_prompt": negative,
        "duration_seconds": CLIP_SECONDS,
        "generate_audio": False,
        "poll_seconds": 300,
        "cfg_scale": 0.5,
    }


def generate_five_second_clips(
    *,
    cartoon_image: Path,
    photoreal_image: Path,
    spent_usd: float,
) -> dict[str, Any]:
    """Submit exactly two 5s Kling v3 jobs. Resume a saved task; never resubmit."""
    quote = quote_motion_acceptance()
    if not quote["within_stage_cap"]:
        return {
            "ok": False,
            "generation_invoked": False,
            "quote": quote,
            "blocker": "Quoted motion cost exceeds the $1.40 stage cap.",
        }
    if spent_usd + quote["combined_usd"] > ACCEPTANCE_CEILING_USD:
        return {
            "ok": False,
            "generation_invoked": False,
            "quote": quote,
            "blocker": "Motion would exceed the $6 cumulative ceiling.",
        }
    gate = assert_acceptance_spend_allowed(estimated_usd=quote["combined_usd"], spent_usd=spent_usd)
    if not gate.get("allowed"):
        return {
            "ok": False,
            "generation_invoked": False,
            "quote": quote,
            "blocker": gate.get("reason"),
        }

    previous_live = activate_genuine_motion_session_live()
    previous_budget = os.environ.get("NOVA_CREATIVE_GENUINE_MOTION_BUDGET_USD")
    previous_spent = os.environ.get("NOVA_CREATIVE_GENUINE_MOTION_SPENT_USD")
    os.environ["NOVA_CREATIVE_GENUINE_MOTION_BUDGET_USD"] = f"{MOTION_STAGE_CAP_USD:.2f}"
    os.environ["NOVA_CREATIVE_GENUINE_MOTION_SPENT_USD"] = "0"
    clips: list[dict[str, Any]] = []
    invoked = False
    try:
        assert_budget_allows(quote["combined_usd"], ceiling_usd=MOTION_STAGE_CAP_USD)
        provider = FalKlingV3VideoProvider()
        jobs = (
            ("cartoon_motion_5s", cartoon_image, CARTOON_MOTION_PROMPT, CARTOON_NEGATIVE),
            ("human_motion_5s", photoreal_image, PHOTOREAL_MOTION_PROMPT, PHOTOREAL_NEGATIVE),
        )
        for clip_id, image, prompt, negative in jobs:
            invoked = True
            result = provider.generate(brief=_clip_brief(image_path=image, prompt=prompt, negative=negative))
            task_id = result.get("task_id")
            if result.get("status") == "PROCESSING" and task_id:
                result = provider.generate(
                    brief={
                        "resume_task_id": task_id,
                        "duration_seconds": CLIP_SECONDS,
                        "poll_seconds": 300,
                    }
                )
            saved = _saved_clip(result)
            clips.append(
                {
                    "id": clip_id,
                    "status": result.get("status"),
                    "model": MODEL_V3,
                    "provider": result.get("provider"),
                    "request_task_saved": bool(task_id),
                    "quoted_usd": quote["per_clip_usd"],
                    "duration_seconds": CLIP_SECONDS,
                    "generate_audio": False,
                    "reference_checksum_sha256": hashlib.sha256(image.read_bytes()).hexdigest(),
                    "url": result.get("url"),
                    "checksum_sha256": saved.get("checksum_sha256"),
                    "bytes": saved.get("bytes"),
                    "genuine_generation": bool(result.get("asset_generated")),
                    "true_ai_motion_synthesis": bool(result.get("true_ai_motion_synthesis"))
                    and bool(result.get("asset_generated")),
                    "message": result.get("message"),
                    "local_path": saved.get("path"),
                }
            )
            if not result.get("asset_generated"):
                break
    finally:
        restore_genuine_motion_session_live(previous_live)
        if previous_budget is None:
            os.environ.pop("NOVA_CREATIVE_GENUINE_MOTION_BUDGET_USD", None)
        else:
            os.environ["NOVA_CREATIVE_GENUINE_MOTION_BUDGET_USD"] = previous_budget
        if previous_spent is None:
            os.environ.pop("NOVA_CREATIVE_GENUINE_MOTION_SPENT_USD", None)
        else:
            os.environ["NOVA_CREATIVE_GENUINE_MOTION_SPENT_USD"] = previous_spent

    ok = len(clips) == 2 and all(item.get("genuine_generation") for item in clips)
    return {
        "ok": ok,
        "generation_invoked": invoked,
        "quote": quote,
        "clips": clips,
        "retries": 0,
        "live_flags_restored_off": True,
        "blocker": None if ok else "One or both Kling clips did not complete. No automatic retry was submitted.",
    }


def _saved_clip(result: dict[str, Any]) -> dict[str, Any]:
    url = str(result.get("url") or "")
    path = _resolve_creative_media_url(url) if url else None
    if path is None or not Path(path).is_file():
        return {}
    data = Path(path).read_bytes()
    return {
        "path": str(path),
        "bytes": len(data),
        "checksum_sha256": hashlib.sha256(data).hexdigest(),
    }


def record_motion_acceptance(report: dict[str, Any], organization_id: str = "AMICOR-DEFAULT") -> dict[str, Any]:
    from app.core.nova.creative_studio.creative_ops_report import store_creative_ops_report

    return store_creative_ops_report(organization_id, report)
