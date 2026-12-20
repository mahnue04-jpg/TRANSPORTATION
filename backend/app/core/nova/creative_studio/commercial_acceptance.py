"""Owner-authorized 30s commercial acceptance.

Quotes Kling v3 motion and lip sync before any submit. Prior quoted acceptance
charges stay reserved against the $6 ceiling. Narration uses free edge-tts.
No automatic retries.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
from pathlib import Path
from typing import Any

from app.core.nova.creative_studio.genuine_motion import (
    activate_genuine_motion_session_live,
    concat_segment_mp4s,
    restore_genuine_motion_session_live,
)
from app.core.nova.creative_studio.kling import FalKlingLipSyncProvider, FalKlingV3VideoProvider, MODEL_V3
from app.core.nova.creative_studio.presenter_media import burn_captions_and_cta_fade
from app.core.nova.creative_studio.provider_acceptance import (
    ACCEPTANCE_CEILING_USD,
    MOTION_MODEL,
    _price_map,
    assert_acceptance_spend_allowed,
    probe_fal_readonly,
)
from app.core.nova.creative_studio.character_correction import ALLOWED_UPLOAD_HOSTS, UPLOAD_INITIATE, _trusted_https_host
from app.core.nova.creative_studio.fal_flux_schnell import _NoRedirect
from app.core.nova.creative_studio.providers import _creative_media_root_and_prefix, _resolve_creative_media_url
from app.core.nova.creative_studio.soundtrack import mix_narration_with_ducked_bed, write_synthetic_tone_wav
from app.core.nova.creative_studio.walking_presenter import synthesize_female_narration

PRIOR_QUOTED_USD = 1.421
COMMERCIAL_SCRIPT_SEGMENTS = (
    "Welcome to AMICOR. Business work stays clear.",
    "AMICOR helps you review drafts and follow-ups first.",
    "See product benefits in a genuine software demo.",
    "You stay in control while AMICOR prepares the next step.",
    "Clear work, careful review, and owner approval stay with you.",
    "Visit getamicor.com today.",
)
PRESENTER_PROMPT = (
    "Animate this exact woman as a full-body walking presenter. Keep the same face, short "
    "black hair, navy jacket, white blouse, gold earring and complexion. Show her head to "
    "toe in a stable modern office. She walks naturally toward camera with a normal gait, "
    "natural arm swing and conversational hand gestures. Speaking pace stays calm and "
    "conversational. Locked camera. No identity change, no morphing, no chest-up crop, "
    "no frozen body, no text, no logo."
)
PRESENTER_NEGATIVE = (
    "identity change, different face, different hair, different clothing, morphing, "
    "extra limbs, background shake, blur, text, watermark, cartoon, chest-up crop, "
    "talking head only, frozen body, stationary presenter, silent mouth, rushed speech"
)
REJECTED_COMMERCIAL_CHECKSUM = "999e6230cacdcf00394e7f786ad168dd49495433aacaec0a7fa8aec1dfc0fc66"
WALKING_COMMERCIAL_STORYBOARD = (
    {
        "index": 0,
        "start_seconds": 0,
        "beat": "Full-body entrance toward camera with natural arm swing.",
        "narration": COMMERCIAL_SCRIPT_SEGMENTS[0],
    },
    {
        "index": 1,
        "start_seconds": 5,
        "beat": "Continue walking with a small explanatory gesture.",
        "narration": COMMERCIAL_SCRIPT_SEGMENTS[1],
    },
    {
        "index": 2,
        "start_seconds": 10,
        "beat": "Walk and glance toward the office workspace.",
        "narration": COMMERCIAL_SCRIPT_SEGMENTS[2],
    },
    {
        "index": 3,
        "start_seconds": 15,
        "beat": "Slow the walk and use an open-hand gesture.",
        "narration": COMMERCIAL_SCRIPT_SEGMENTS[3],
    },
    {
        "index": 4,
        "start_seconds": 20,
        "beat": "Continue with a short nod and natural hands.",
        "narration": COMMERCIAL_SCRIPT_SEGMENTS[4],
    },
    {
        "index": 5,
        "start_seconds": 25,
        "beat": "Stop, face camera, remain full body for the call to action.",
        "narration": COMMERCIAL_SCRIPT_SEGMENTS[5],
    },
)


def rejected_commercial_status() -> dict[str, Any]:
    """The reviewed 30s master failed owner visual acceptance and stays unapproved."""
    return {
        "checksum_sha256": REJECTED_COMMERCIAL_CHECKSUM,
        "owner_visual_review": "failed",
        "full_body_walking": False,
        "stationary_talking_head": True,
        "audible_narration": False,
        "commercial_complete": False,
        "publish_ready": False,
        "reason": (
            "Owner review found a chest-up stationary presenter, human clips that look alike, "
            "and no accepted full-body walking performance. The five-second clips are silent."
        ),
        "regeneration_requires_separate_owner_approval": True,
        "full_body_reference_still_required": True,
        "storyboard": list(WALKING_COMMERCIAL_STORYBOARD),
    }
LIPSYNC_USD_PER_FIVE_SECONDS = 0.014


def quote_commercial(*, probe: dict[str, Any] | None = None) -> dict[str, Any]:
    checked = probe if probe is not None else probe_fal_readonly()
    prices = _price_map(checked)
    motion_rate = float((prices.get(MOTION_MODEL) or {}).get("unit_price") or 0.0)
    lipsync_rate = float(
        (prices.get("fal-ai/kling-video/lipsync/audio-to-video") or {}).get("unit_price")
        or LIPSYNC_USD_PER_FIVE_SECONDS
    )
    motion = round(30 * motion_rate, 4)
    # fal lists $0.014 per input video second. Six 5-second segments are $0.42.
    lipsync = round(6 * 5 * lipsync_rate, 4)
    narration = 0.0
    soundtrack = 0.0
    commercial = round(motion + lipsync + narration + soundtrack, 4)
    remaining = round(ACCEPTANCE_CEILING_USD - PRIOR_QUOTED_USD, 4)
    return {
        "prior_quoted_reserved_usd": PRIOR_QUOTED_USD,
        "remaining_allowance_usd": remaining,
        "motion_usd": motion,
        "motion_unit_price_usd": motion_rate,
        "lipsync_usd": lipsync,
        "lipsync_unit_price_usd": lipsync_rate,
        "lipsync_billing": "0.014 per input video second; each segment is trimmed to 5.0s",
        "narration_usd": narration,
        "narration_engine": "edge-tts",
        "soundtrack_usd": soundtrack,
        "commercial_usd": commercial,
        "reserved_total_usd": round(PRIOR_QUOTED_USD + commercial, 4),
        "within_remaining_allowance": commercial <= remaining
        and (PRIOR_QUOTED_USD + commercial) <= ACCEPTANCE_CEILING_USD,
        "balance_usd": (checked.get("credits") or {}).get("current_balance"),
        "balance_confirmed": bool(checked.get("balance_confirmed")),
    }


def investigate_cartoon_motion_drift() -> dict[str, Any]:
    """Explain the preserved cartoon clip drift. Does not submit paid generation."""
    return {
        "artifact": "cartoon_motion_5s",
        "preserved_as": "experimental",
        "paid_regeneration": False,
        "start_reference": "cartoon_still_1",
        "cause": (
            "Kling v3 image-to-video conditions on one start frame and a text prompt. "
            "It has no identity lock and no end-frame constraint. The opening frame kept "
            "the side ponytail, then later frames shortened the hair and moved the earring."
        ),
        "reference_conditioning_improvement": (
            "Future cartoon motion must reuse the approved still checksum, a single-character "
            "prompt, and a negative prompt that rejects hairstyle and earring changes. "
            "Prompt text alone did not hold the hairstyle across the clip."
        ),
    }


def _ffmpeg() -> str:
    import imageio_ffmpeg

    return imageio_ffmpeg.get_ffmpeg_exe()


def _run(command: list[str]) -> None:
    completed = subprocess.run(command, check=False, capture_output=True, text=True, timeout=180)
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or "ffmpeg failed").strip().splitlines()
        raise RuntimeError((detail[-1] if detail else "ffmpeg failed")[:300])


def _trim_mp4(source: Path, dest: Path, *, seconds: float = 5.0) -> Path:
    _run(
        [
            _ffmpeg(),
            "-y",
            "-i",
            str(source),
            "-t",
            f"{seconds:.3f}",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-movflags",
            "+faststart",
            str(dest),
        ]
    )
    return dest


def _pad_audio(source: Path, dest: Path, *, seconds: float = 5.0) -> Path:
    _run(
        [
            _ffmpeg(),
            "-y",
            "-i",
            str(source),
            "-af",
            f"apad=whole_dur={seconds:.3f}",
            "-t",
            f"{seconds:.3f}",
            "-ar",
            "24000",
            "-ac",
            "1",
            str(dest),
        ]
    )
    return dest


def _upload_fal_media(path: Path, content_type: str) -> str:
    """Upload a local acceptance file to fal CDN. This is not a generation call."""
    key = str(os.getenv("FAL_KEY") or "").strip()
    if not key:
        raise RuntimeError("FAL_KEY is absent.")
    initiate = urllib_request(
        UPLOAD_INITIATE,
        payload={"file_name": path.name, "content_type": content_type},
        key=key,
    )
    upload_url = str(initiate.get("upload_url") or "")
    file_url = str(initiate.get("file_url") or "")
    if not _trusted_https_host(upload_url, ALLOWED_UPLOAD_HOSTS) or not _trusted_https_host(file_url, ALLOWED_UPLOAD_HOSTS):
        raise RuntimeError("Commercial media upload returned an untrusted URL.")
    import urllib.request

    put = urllib.request.Request(upload_url, method="PUT", data=path.read_bytes(), headers={"Content-Type": content_type})
    with urllib.request.build_opener(_NoRedirect()).open(put, timeout=60) as response:
        if getattr(response, "status", 200) >= 300:
            raise RuntimeError("Commercial media upload failed.")
    return file_url


def urllib_request(url: str, *, payload: dict[str, str], key: str) -> dict[str, Any]:
    import urllib.request

    request = urllib.request.Request(
        url,
        method="POST",
        data=json.dumps(payload).encode(),
        headers={
            "Authorization": f"Key {key}",
            "Content-Type": "application/json",
            "X-Fal-Object-Lifecycle": json.dumps({"expiration_duration_seconds": 86400}),
        },
    )
    with urllib.request.build_opener(_NoRedirect()).open(request, timeout=30) as response:
        return json.loads(response.read().decode())


def _load_state(path: Path) -> dict[str, Any]:
    if path.is_file():
        return json.loads(path.read_text(encoding="utf-8"))
    return {"segments": {}}


def _save_state(path: Path, state: dict[str, Any]) -> None:
    path.write_text(json.dumps(state, indent=2), encoding="utf-8")


def generate_commercial(
    *,
    presenter_image: Path,
    work_dir: Path,
    state_path: Path,
) -> dict[str, Any]:
    from app.core.nova.creative_studio.natural_performance import thirty_second_generation_allowed

    if not thirty_second_generation_allowed():
        return {
            "ok": False,
            "generation_invoked": False,
            "blocker": "A successful five-second walking-and-talking acceptance test is required before the 30-second commercial.",
            "publish_ready": False,
            "owner_visual_review": "failed",
        }
    quote = quote_commercial()
    if not quote["within_remaining_allowance"]:
        return {
            "ok": False,
            "generation_invoked": False,
            "quote": quote,
            "blocker": "Complete commercial cost exceeds the remaining authorized allowance.",
        }
    if not quote.get("balance_confirmed") or float(quote.get("balance_usd") or 0) < quote["commercial_usd"]:
        return {
            "ok": False,
            "generation_invoked": False,
            "quote": quote,
            "blocker": "Verified prepaid balance is below the commercial quote.",
        }
    gate = assert_acceptance_spend_allowed(
        estimated_usd=quote["commercial_usd"],
        spent_usd=PRIOR_QUOTED_USD,
    )
    if not gate.get("allowed"):
        return {"ok": False, "generation_invoked": False, "quote": quote, "blocker": gate.get("reason")}

    work_dir.mkdir(parents=True, exist_ok=True)
    state = _load_state(state_path)
    previous_live = activate_genuine_motion_session_live()
    previous_budget = os.environ.get("NOVA_CREATIVE_GENUINE_MOTION_BUDGET_USD")
    os.environ["NOVA_CREATIVE_GENUINE_MOTION_BUDGET_USD"] = f"{quote['commercial_usd']:.3f}"
    invoked = False
    segment_paths: list[Path] = []
    segment_meta: list[dict[str, Any]] = []
    try:
        video = FalKlingV3VideoProvider()
        lips = FalKlingLipSyncProvider()
        for index, line in enumerate(COMMERCIAL_SCRIPT_SEGMENTS):
            saved = dict(state.get("segments", {}).get(str(index)) or {})
            narration_mp3 = work_dir / f"narration-{index}.mp3"
            narration = synthesize_female_narration(line, narration_mp3)
            if float(narration["duration_seconds"]) > 5.0:
                return {
                    "ok": False,
                    "generation_invoked": invoked,
                    "quote": quote,
                    "blocker": f"Segment {index} narration exceeds 5 seconds. No paid submit for this segment.",
                    "segments": segment_meta,
                }
            padded = _pad_audio(narration_mp3, work_dir / f"narration-{index}-5s.wav")
            invoked = True
            i2v = video.generate(
                brief={
                    "prompt_image_url": str(presenter_image),
                    "prompt_text": PRESENTER_PROMPT,
                    "negative_prompt": PRESENTER_NEGATIVE,
                    "duration_seconds": 5,
                    "generate_audio": False,
                    "poll_seconds": 300,
                    "resume_task_id": saved.get("i2v_task_id"),
                }
            )
            if i2v.get("task_id"):
                saved["i2v_task_id"] = i2v.get("task_id")
                state.setdefault("segments", {})[str(index)] = saved
                _save_state(state_path, state)
            if i2v.get("status") == "PROCESSING" and i2v.get("task_id"):
                i2v = video.generate(
                    brief={"resume_task_id": i2v.get("task_id"), "duration_seconds": 5, "poll_seconds": 300}
                )
            if i2v.get("status") != "GENERATED" or not i2v.get("url"):
                return {
                    "ok": False,
                    "generation_invoked": True,
                    "quote": quote,
                    "blocker": i2v.get("message") or f"Segment {index} motion failed. No automatic retry.",
                    "segments": segment_meta,
                }
            local_i2v = _resolve_creative_media_url(str(i2v.get("url")))
            trimmed = _trim_mp4(Path(local_i2v), work_dir / f"i2v-{index}.mp4")
            video_https = _upload_fal_media(trimmed, "video/mp4")
            audio_https = _upload_fal_media(padded, "audio/wav")
            resume_lipsync = saved.get("lipsync_task_id")
            if saved.get("lipsync_rejected"):
                resume_lipsync = None
            lipsync = lips.generate_lipsync(
                video_url=video_https,
                audio_url=audio_https,
                resume_task_id=resume_lipsync,
                poll_seconds=900,
            )
            if lipsync.get("task_id"):
                saved["lipsync_task_id"] = lipsync.get("task_id")
                state.setdefault("segments", {})[str(index)] = saved
                _save_state(state_path, state)
            if lipsync.get("status") == "PROCESSING" and lipsync.get("task_id"):
                lipsync = lips.generate_lipsync(
                    video_url=str(trimmed),
                    audio_url=str(padded),
                    resume_task_id=lipsync.get("task_id"),
                    poll_seconds=900,
                )
            if lipsync.get("status") != "GENERATED" or not lipsync.get("url"):
                saved["lipsync_rejected"] = True
                state.setdefault("segments", {})[str(index)] = saved
                _save_state(state_path, state)
                return {
                    "ok": False,
                    "generation_invoked": True,
                    "quote": quote,
                    "blocker": lipsync.get("message") or f"Segment {index} lip sync failed. No automatic retry.",
                    "segments": segment_meta,
                }
            local_lip = _resolve_creative_media_url(str(lipsync.get("url")))
            finished = _trim_mp4(Path(local_lip), work_dir / f"segment-{index}.mp4")
            segment_paths.append(finished)
            segment_meta.append(
                {
                    "index": index,
                    "caption": narration["caption_script"],
                    "spoken": narration["spoken_script"],
                    "narration_seconds": narration["duration_seconds"],
                    "i2v_saved": bool(saved.get("i2v_task_id")),
                    "lipsync_saved": bool(saved.get("lipsync_task_id")),
                }
            )
    finally:
        restore_genuine_motion_session_live(previous_live)
        if previous_budget is None:
            os.environ.pop("NOVA_CREATIVE_GENUINE_MOTION_BUDGET_USD", None)
        else:
            os.environ["NOVA_CREATIVE_GENUINE_MOTION_BUDGET_USD"] = previous_budget

    root, prefix = _creative_media_root_and_prefix()
    concat_path = work_dir / "commercial-concat.mp4"
    concat_segment_mp4s(segment_paths, output_mp4=concat_path)
    narration_wav = work_dir / "commercial-narration.wav"
    _run(
        [
            _ffmpeg(),
            "-y",
            "-i",
            str(concat_path),
            "-vn",
            "-ac",
            "1",
            "-ar",
            "24000",
            str(narration_wav),
        ]
    )
    bed = write_synthetic_tone_wav(work_dir / "commercial-bed.wav", seconds=30.0, frequency=196.0, amplitude=0.12)
    mixed = work_dir / "commercial-mix.wav"
    mix = mix_narration_with_ducked_bed(
        narration_wav=narration_wav,
        output_wav=mixed,
        bed_wav=bed,
        bed_source="synthetic_test",
        bed_seconds=30.0,
    )
    scored = work_dir / "commercial-scored.mp4"
    _run(
        [
            _ffmpeg(),
            "-y",
            "-i",
            str(concat_path),
            "-i",
            str(mixed),
            "-map",
            "0:v:0",
            "-map",
            "1:a:0",
            "-c:v",
            "copy",
            "-c:a",
            "aac",
            "-shortest",
            "-movflags",
            "+faststart",
            str(scored),
        ]
    )
    cues = [
        {"start": index * 5.0, "end": (index + 1) * 5.0, "text": COMMERCIAL_SCRIPT_SEGMENTS[index]}
        for index in range(6)
    ]
    captioned, srt = burn_captions_and_cta_fade(
        scored,
        cues,
        width=1080,
        height=1920,
        cta_text="getamicor.com",
        fade_seconds=2.5,
    )
    final_name = "nova-amicor-commercial-30s.mp4"
    final_path = Path(root) / final_name
    final_path.write_bytes(Path(captioned).read_bytes())
    data = final_path.read_bytes()
    return {
        "ok": True,
        "generation_invoked": True,
        "quote": quote,
        "model": MODEL_V3,
        "segments": segment_meta,
        "url": f"{prefix}/{final_name}",
        "checksum_sha256": hashlib.sha256(data).hexdigest(),
        "bytes": len(data),
        "srt_name": Path(srt).name,
        "soundtrack": {
            "bed_source": mix.get("bed_source"),
            "ducking_applied": mix.get("ducking_applied"),
            "original_music_generated": False,
            "paid_provider_charges": False,
        },
        "retries": 0,
        "live_flags_restored_off": True,
        "publish_ready": False,
        "owner_visual_review": "pending",
        "full_body_walking": False,
        "audible_narration": False,
        "commercial_complete": False,
    }


def record_commercial_acceptance(report: dict[str, Any], organization_id: str = "AMICOR-DEFAULT") -> dict[str, Any]:
    from app.core.nova.creative_studio.creative_ops_report import store_creative_ops_report

    return store_creative_ops_report(organization_id, report)
