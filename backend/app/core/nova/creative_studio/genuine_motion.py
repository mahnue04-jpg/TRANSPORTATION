"""Genuine photoreal motion via fal Kling v3 + lipsync (owner budget-gated).

Preserves Issue #700 honest local preview metadata elsewhere. This module is the
only path that may set true_ai_motion_synthesis=True after a real provider asset
is saved. Never purchases credits or tops up fal. Hard dollar ceiling required
before any billable queue submit.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

# Published fal Kling v3 Pro rates (audio off / on). Planning estimates only.
KLING_V3_PRO_USD_PER_SEC_AUDIO_OFF = 0.112
KLING_V3_PRO_USD_PER_SEC_AUDIO_ON = 0.168
# Observed fal Kling lipsync billing is $0.014 per input video second.
KLING_LIPSYNC_USD_PER_SECOND = 0.014
KLING_LIPSYNC_SECONDS_PER_CLIP = 5

I2V_MODEL = "fal-ai/kling-video/v3/pro/image-to-video"
LIPSYNC_MODEL = "fal-ai/kling-video/lipsync/audio-to-video"

WALK_PROMPT_5S = (
    "Photorealistic full-body professional young African-American woman in navy "
    "business attire walking naturally toward camera in a stable modern office, "
    "smooth gait, natural arm swing, realistic proportions, consistent face hair "
    "and complexion, soft office lighting, locked camera, no background shake, "
    "no morphing, no text, no logos, no watermark."
)

DEFAULT_COMMERCIAL_SCRIPT_30S = (
    "Welcome to AMICOR. AMICOR helps everyday business work stay clear and organized. "
    "Walk through research, drafts, and follow-ups you can review first. "
    "See product benefits with genuine software demonstration. "
    "Owner control stays with you while AMICOR prepares the next step. "
    "Visit getamicor.com today."
)

NEGATIVE_PROMPT = (
    "blur, distort, low quality, morphing face, identity change, background shake, "
    "edge stretch, cartoon, illustrated, extra limbs, text overlay, watermark"
)


def activate_genuine_motion_session_live() -> dict[str, str | None]:
    """Temporarily enable Kling live flags for an owner-authorized existing-credits session.

    Restores prior values via restore_genuine_motion_session_live. Never purchases credits.
    """
    keys = (
        "NOVA_CREATIVE_VIDEO_LIVE_ENABLED",
        "NOVA_CREATIVE_KLING_LIVE_ENABLED",
        "NOVA_CREATIVE_VIDEO_PROVIDER",
    )
    previous = {key: os.environ.get(key) for key in keys}
    os.environ["NOVA_CREATIVE_VIDEO_LIVE_ENABLED"] = "true"
    os.environ["NOVA_CREATIVE_KLING_LIVE_ENABLED"] = "true"
    os.environ["NOVA_CREATIVE_VIDEO_PROVIDER"] = "fal_kling"
    return previous


def restore_genuine_motion_session_live(previous: dict[str, str | None]) -> None:
    for key, value in previous.items():
        if value is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = value


def concat_segment_mp4s(segment_paths: list[Path | str], *, output_mp4: Path | str) -> dict[str, Any]:
    """Concatenate Kling segment MP4s with ffmpeg stream-copy (stable audio+video)."""
    from app.core.nova.creative_studio.walking_presenter import WalkingPresenterError, _ffmpeg, _run

    paths = [Path(p) for p in segment_paths]
    out = Path(output_mp4)
    if not paths:
        raise WalkingPresenterError("CONCAT_EMPTY", "No segment videos to concatenate.")
    for path in paths:
        if not path.is_file():
            raise WalkingPresenterError("CONCAT_MISSING", f"Missing segment: {path.name}")
    if len(paths) == 1:
        out.write_bytes(paths[0].read_bytes())
        return {"ok": True, "segments": 1, "path": str(out)}
    manifest = out.parent / f"{out.stem}-concat.txt"
    manifest.write_text(
        "".join(f"file '{path.resolve().as_posix()}'\n" for path in paths),
        encoding="utf-8",
    )
    _run(
        [
            _ffmpeg(),
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(manifest),
            "-c",
            "copy",
            str(out),
        ]
    )
    if not out.is_file() or out.stat().st_size < 1000:
        raise WalkingPresenterError("CONCAT_FAILED", "ffmpeg concat produced an empty commercial.")
    return {"ok": True, "segments": len(paths), "path": str(out), "bytes": out.stat().st_size}


def genuine_motion_budget_ceiling_usd() -> float | None:
    raw = str(os.getenv("NOVA_CREATIVE_GENUINE_MOTION_BUDGET_USD") or "").strip()
    if not raw:
        return None
    try:
        value = float(raw)
    except ValueError:
        return None
    if value <= 0:
        return None
    return value


def genuine_motion_spent_usd() -> float:
    """Cumulative planning spend already recorded for the current owner authorization window."""
    raw = str(os.getenv("NOVA_CREATIVE_GENUINE_MOTION_SPENT_USD") or "").strip()
    if not raw:
        return 0.0
    try:
        value = float(raw)
    except ValueError:
        return 0.0
    return max(0.0, round(value, 4))


def record_genuine_motion_spend(amount_usd: float) -> float:
    """Accumulate planning spend against the owner ceiling (never purchases credits)."""
    total = round(genuine_motion_spent_usd() + max(0.0, float(amount_usd)), 4)
    os.environ["NOVA_CREATIVE_GENUINE_MOTION_SPENT_USD"] = f"{total:.4f}"
    return total


def estimate_kling_v3_i2v_usd(*, duration_seconds: int, generate_audio: bool = False) -> float:
    seconds = max(3, min(15, int(duration_seconds)))
    rate = KLING_V3_PRO_USD_PER_SEC_AUDIO_ON if generate_audio else KLING_V3_PRO_USD_PER_SEC_AUDIO_OFF
    return round(seconds * rate, 4)


def estimate_lipsync_usd(*, clip_count: int = 1, seconds_per_clip: int = KLING_LIPSYNC_SECONDS_PER_CLIP) -> float:
    seconds = max(0, int(clip_count)) * max(1, int(seconds_per_clip))
    return round(seconds * KLING_LIPSYNC_USD_PER_SECOND, 4)


def estimate_genuine_commercial_usd(*, proof_seconds: int = 5, commercial_seconds: int = 30) -> dict[str, Any]:
    """Line-item planning estimate for 5s proof + segmented 30s commercial."""
    proof_i2v = estimate_kling_v3_i2v_usd(duration_seconds=proof_seconds, generate_audio=False)
    proof_lip = estimate_lipsync_usd(clip_count=1)
    # Lipsync accepts 2–10s only — segment commercial into 5s clips.
    segment_seconds = 5
    segments = max(1, int(round(commercial_seconds / segment_seconds)))
    commercial_i2v = round(segments * estimate_kling_v3_i2v_usd(duration_seconds=segment_seconds), 4)
    commercial_lip = estimate_lipsync_usd(clip_count=segments)
    total = round(proof_i2v + proof_lip + commercial_i2v + commercial_lip, 4)
    return {
        "currency": "USD",
        "models": {"image_to_video": I2V_MODEL, "lipsync": LIPSYNC_MODEL},
        "line_items": [
            {"id": "proof_5s_i2v", "estimated_usd": proof_i2v, "note": f"{proof_seconds}s Kling v3 Pro audio off"},
            {"id": "proof_5s_lipsync", "estimated_usd": proof_lip, "note": "Kling lipsync planning estimate"},
            {
                "id": "commercial_30s_i2v_segments",
                "estimated_usd": commercial_i2v,
                "segments": segments,
                "note": f"{segments}×{segment_seconds}s Kling v3 Pro audio off",
            },
            {
                "id": "commercial_30s_lipsync_segments",
                "estimated_usd": commercial_lip,
                "segments": segments,
                "note": f"{segments}× lipsync planning estimate",
            },
        ],
        "estimated_total_usd": total,
        "budget_ceiling_usd": genuine_motion_budget_ceiling_usd(),
        "billable_without_ceiling": False,
        "purchases_credits": False,
        "message": (
            "Estimates are planning-only from published fal rates. "
            "No billable fal submit is allowed until an explicit owner dollar ceiling is set "
            "via NOVA_CREATIVE_GENUINE_MOTION_BUDGET_USD (or request budget_ceiling_usd) "
            "and the estimate fits under that ceiling."
        ),
    }


def assert_budget_allows(estimated_usd: float, *, ceiling_usd: float | None = None) -> dict[str, Any]:
    """Hard gate: refuse billable work without an explicit positive dollar ceiling.

    Enforces a *cumulative* ceiling: prior recorded spend
    (`NOVA_CREATIVE_GENUINE_MOTION_SPENT_USD`) plus this estimate must fit.
    """
    ceiling = ceiling_usd if ceiling_usd is not None else genuine_motion_budget_ceiling_usd()
    estimate = round(float(estimated_usd), 4)
    spent = genuine_motion_spent_usd()
    if ceiling is None or float(ceiling) <= 0:
        raise GenuineMotionBudgetError(
            "GENUINE_MOTION_BUDGET_CEILING_REQUIRED",
            "Owner must set an explicit dollar ceiling (NOVA_CREATIVE_GENUINE_MOTION_BUDGET_USD "
            "or request budget_ceiling_usd) before any billable Kling/fal call. "
            "Existing credentials alone are not authorization to spend.",
        )
    ceiling_f = round(float(ceiling), 4)
    projected = round(spent + estimate, 4)
    if projected > ceiling_f:
        raise GenuineMotionBudgetError(
            "GENUINE_MOTION_BUDGET_EXCEEDED",
            f"Cumulative projected ${projected:.2f} (spent ${spent:.2f} + estimate ${estimate:.2f}) "
            f"exceeds owner ceiling ${ceiling_f:.2f}. "
            "Raise the ceiling or reduce segments. No fal job was submitted.",
        )
    return {
        "estimated_usd": estimate,
        "spent_usd": spent,
        "projected_cumulative_usd": projected,
        "budget_ceiling_usd": ceiling_f,
        "remaining_ceiling_usd": round(ceiling_f - projected, 4),
        "allowed": True,
    }


class GenuineMotionBudgetError(RuntimeError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def commercial_script_segments(script: str, *, segment_count: int = 6) -> list[dict[str, Any]]:
    """Split approved narration into timed beats for 30s assembly (5s each)."""
    text = " ".join(str(script or "").split())
    if not text:
        text = (
            "Welcome to AMICOR. AMICOR helps everyday business work stay clear. "
            "Walk through research, drafts, and follow-ups you can review first. "
            "See product benefits with genuine software demonstration. "
            "Visit getamicor.com today."
        )
    words = text.split()
    n = max(1, int(segment_count))
    beats = [
        "Natural entrance and introduction.",
        "Walking while explaining the product.",
        "Continue product explanation with natural gait.",
        "Product benefits and software demonstration.",
        "Continue benefits with stable office background.",
        "Call to action: getamicor.com.",
    ]
    # Reserve the final beat for CTA when possible.
    cta_words = ["Visit", "getamicor.com", "today."]
    body_words = words
    lower = [w.casefold() for w in words]
    if any("getamicor.com" in w for w in lower):
        # Keep body words for the first n-1 segments; force CTA on the last.
        cut = len(words)
        for idx, word in enumerate(words):
            if "getamicor.com" in word.casefold():
                cut = max(0, idx - 1)
                break
        body_words = words[:cut] or words[:-3]
        cta_words = words[cut:] or cta_words
    body_n = max(1, n - 1)
    chunk = max(1, (len(body_words) + body_n - 1) // body_n)
    fillers = [
        "AMICOR keeps everyday business work clear.",
        "Review drafts before anything goes out.",
        "Stay in control while AMICOR prepares the next step.",
        "See practical software demonstration in action.",
    ]
    segments: list[dict[str, Any]] = []
    for index in range(n):
        if index < n - 1:
            part = " ".join(body_words[index * chunk : (index + 1) * chunk]).strip()
            if not part:
                part = fillers[index % len(fillers)]
        else:
            part = " ".join(cta_words).strip() or "Visit getamicor.com today."
        if part[-1] not in ".!?":
            part += "."
        start = index * 5
        segments.append(
            {
                "index": index,
                "start_seconds": start,
                "duration_seconds": 5,
                "beat": beats[index] if index < len(beats) else f"Scene {index + 1}",
                "narration": part,
                "motion_prompt": (
                    f"{WALK_PROMPT_5S} Scene intent: {beats[index] if index < len(beats) else 'continue walking naturally'}."
                ),
            }
        )
    return segments


def genuine_motion_readiness() -> dict[str, Any]:
    from app.core.nova.creative_studio.flags import video_provider_live_enabled
    from app.core.nova.creative_studio.preflight import accessible_balance_status

    fal_key = bool(str(os.getenv("FAL_KEY") or "").strip())
    kling_live = video_provider_live_enabled() and (
        str(os.getenv("NOVA_CREATIVE_VIDEO_PROVIDER") or "runway").strip().lower()
        in {"fal", "kling", "fal_kling"}
        or str(os.getenv("NOVA_CREATIVE_KLING_LIVE_ENABLED") or "").strip().lower()
        in {"1", "true", "yes", "on"}
    )
    # Prefer explicit Kling live flag when set.
    kling_flag = str(os.getenv("NOVA_CREATIVE_KLING_LIVE_ENABLED") or "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }
    video_live = str(os.getenv("NOVA_CREATIVE_VIDEO_LIVE_ENABLED") or "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }
    live = bool(fal_key and video_live and kling_flag)
    estimate = estimate_genuine_commercial_usd()
    ceiling = genuine_motion_budget_ceiling_usd()
    balance = accessible_balance_status()
    return {
        "fal_key_present": fal_key,
        "video_live_enabled": video_live,
        "kling_live_enabled": kling_flag,
        "live_ready": live,
        "budget_ceiling_usd": ceiling,
        "balance": balance,
        "estimate": estimate,
        "billable_allowed": bool(live and ceiling is not None and estimate["estimated_total_usd"] <= ceiling),
        "blocker": (
            None
            if live and ceiling is not None
            else (
                "Missing NOVA_CREATIVE_GENUINE_MOTION_BUDGET_USD dollar ceiling"
                if live and ceiling is None
                else "FAL_KEY present but NOVA_CREATIVE_VIDEO_LIVE_ENABLED and "
                "NOVA_CREATIVE_KLING_LIVE_ENABLED must be ON for billable Kling v3 jobs; "
                "plus an explicit dollar ceiling is required."
                if fal_key
                else "FAL_KEY not configured."
            )
        ),
        "models": {"image_to_video": I2V_MODEL, "lipsync": LIPSYNC_MODEL},
        "legacy_adapter_model": "fal-ai/kling-video/v2.5-turbo/pro/image-to-video",
        "i2v_input_field": "start_image_url",
        "purchases_credits": False,
        "sales_enabled": False,
        "publish": False,
    }
