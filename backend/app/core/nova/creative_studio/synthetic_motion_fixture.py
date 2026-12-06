"""Original synthetic offline motion fixture for commercial acceptance.

Uses local ffmpeg only. Never contacts paid providers, never starts Stripe,
and never publishes. The fixture is labeled SYNTHETIC_OFFLINE_NOT_PROVIDER so
it cannot be confused with a paid Kling/fal generation.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
from pathlib import Path
from typing import Any


FIXTURE_KIND = "SYNTHETIC_OFFLINE_NOT_PROVIDER"
DEFAULT_SECONDS = 5.0
DEFAULT_WIDTH = 640
DEFAULT_HEIGHT = 360


class SyntheticFixtureError(RuntimeError):
    pass


def _ffmpeg() -> str:
    path = shutil.which("ffmpeg")
    if not path:
        raise SyntheticFixtureError("FFMPEG_REQUIRED")
    return path


def _ffprobe() -> str:
    path = shutil.which("ffprobe")
    if not path:
        raise SyntheticFixtureError("FFPROBE_REQUIRED")
    return path


def write_caption_sidecar(path: Path, *, seconds: float, text: str) -> Path:
    safe = " ".join(str(text or "").split())
    if not safe or len(safe) > 280:
        raise SyntheticFixtureError("CAPTION_TEXT_INVALID")
    end = max(1, int(round(seconds)))
    body = (
        "1\n"
        f"00:00:00,000 --> 00:00:{end:02d},000\n"
        f"{safe}\n"
    )
    path = Path(path)
    if path.suffix.lower() != ".srt":
        raise SyntheticFixtureError("SRT_EXTENSION_REQUIRED")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")
    return path


def render_synthetic_motion_mp4(
    output: Path,
    *,
    seconds: float = DEFAULT_SECONDS,
    width: int = DEFAULT_WIDTH,
    height: int = DEFAULT_HEIGHT,
    caption_text: str = "AMICOR Nova synthetic offline motion — not a paid provider render",
    burn_captions: bool = False,
) -> dict[str, Any]:
    """Render a short H.264/AAC fixture with visible motion and optional captions.

    The video is a color field with a moving box (actor-movement stand-in) plus
    a sine tone for lip-sync probe energy. It is not photoreal, not lip-synced
    to speech, and not authorized for customer delivery.
    """
    if not (3.0 <= float(seconds) <= 6.5):
        raise SyntheticFixtureError("DURATION_OUT_OF_RANGE")
    if width < 320 or height < 180 or width % 2 or height % 2:
        raise SyntheticFixtureError("DIMENSIONS_INVALID")
    output = Path(output)
    if output.suffix.lower() != ".mp4":
        raise SyntheticFixtureError("MP4_EXTENSION_REQUIRED")
    output.parent.mkdir(parents=True, exist_ok=True)
    staged = output.with_name(output.stem + ".building.mp4")
    caption_path = output.with_suffix(".srt")
    write_caption_sidecar(caption_path, seconds=seconds, text=caption_text)

    # Moving rectangle + tone = offline motion/audio energy without providers.
    vf = (
        f"color=c=0x0B1C2C:s={width}x{height}:d={seconds},"
        f"drawbox=x='mod(t*120\\, {width-80})':y='{height//2-40}':"
        f"w=80:h=80:color=0x3DBEAB:t=fill,"
        f"drawtext=text='SYNTHETIC OFFLINE':x=24:y=24:fontsize=18:fontcolor=white,"
        f"format=yuv420p"
    )
    cmd = [
        _ffmpeg(), "-hide_banner", "-nostdin", "-y",
        "-f", "lavfi", "-i", vf,
        "-f", "lavfi", "-i", f"sine=frequency=220:duration={seconds}",
        "-shortest",
        "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "96k",
        "-movflags", "+faststart",
        str(staged),
    ]
    if burn_captions:
        # Optional burn-in for mobile acceptance probes; sidecar remains source of truth.
        cmd = [
            _ffmpeg(), "-hide_banner", "-nostdin", "-y",
            "-f", "lavfi", "-i", vf,
            "-f", "lavfi", "-i", f"sine=frequency=220:duration={seconds}",
            "-shortest",
            "-vf", f"subtitles={caption_path.as_posix()}",
            "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "96k",
            "-movflags", "+faststart",
            str(staged),
        ]
    try:
        run = subprocess.run(cmd, capture_output=True, text=True, timeout=90, check=False)
        if run.returncode != 0 or not staged.is_file() or staged.stat().st_size < 1000:
            raise SyntheticFixtureError("RENDER_FAILED")
        staged.replace(output)
    finally:
        if staged.exists():
            staged.unlink(missing_ok=True)

    digest = hashlib.sha256(output.read_bytes()).hexdigest()
    probe = subprocess.run(
        [
            _ffprobe(), "-v", "error", "-show_entries",
            "format=duration:stream=codec_type,codec_name,width,height",
            "-of", "json", str(output),
        ],
        capture_output=True, text=True, timeout=30, check=False,
    )
    info: dict[str, Any] = {}
    if probe.returncode == 0:
        try:
            info = json.loads(probe.stdout or "{}")
        except json.JSONDecodeError:
            info = {}
    streams = list(info.get("streams") or [])
    video = next((s for s in streams if s.get("codec_type") == "video"), {})
    audio = next((s for s in streams if s.get("codec_type") == "audio"), {})
    try:
        duration = float((info.get("format") or {}).get("duration") or seconds)
    except (TypeError, ValueError):
        duration = float(seconds)

    metadata = {
        "fixture_kind": FIXTURE_KIND,
        "paid_provider_render": False,
        "provider_charge_incurred": False,
        "kling_live_enabled": False,
        "fal_submission_authorized": False,
        "stripe_live": False,
        "auto_publish": False,
        "publish_ready": False,
        "quality_state": "PREVIEW_ONLY",
        "render_mode": "local_synthetic_motion_fixture",
        "real_motion": True,
        "actor_movement_verified": False,
        "lip_sync": False,
        "body_lipsync": False,
        "captions_sidecar_ready": True,
        "captions_burned_in": bool(burn_captions),
        "subtitle_url": str(caption_path),
        "mobile_download_ready": str(video.get("codec_name") or "").lower() in {"h264", "avc1"},
        "iphone_playback_verified": False,
        "sha256": digest,
        "duration_seconds": round(duration, 3),
        "width": int(video.get("width") or width),
        "height": int(video.get("height") or height),
        "video_codec": video.get("codec_name"),
        "audio_codec": audio.get("codec_name"),
        "note": (
            "Synthetic offline fixture only. Distinct from paid provider video. "
            "Not customer-deliverable and not commercial-complete."
        ),
    }
    manifest = output.with_suffix(".json")
    manifest.write_text(json.dumps(metadata, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return {
        "status": "SYNTHETIC_FIXTURE_READY",
        "path": str(output),
        "caption_path": str(caption_path),
        "manifest_path": str(manifest),
        "metadata": metadata,
        "size_bytes": output.stat().st_size,
    }
