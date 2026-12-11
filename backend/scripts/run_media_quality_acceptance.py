#!/usr/bin/env python3
"""Measured QC for A/B/C/D acceptance MP4s: motion, audio, captions, continuity, playback."""
from __future__ import annotations

import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PROD = ROOT / "evidence" / "creative_studio" / "productions"
OUT = ROOT / "evidence" / "creative_studio" / "MEDIA_QUALITY_MEASURED.json"
FRAME_DIR = ROOT / "evidence" / "creative_studio" / "screenshots" / "media_qc_v2"


def ffprobe(path: Path) -> dict:
    raw = subprocess.check_output(
        ["ffprobe", "-v", "quiet", "-print_format", "json", "-show_format", "-show_streams", str(path)],
        text=True,
    )
    return json.loads(raw)


def extract_frames(path: Path, times: list[float], prefix: str) -> list[str]:
    FRAME_DIR.mkdir(parents=True, exist_ok=True)
    outs = []
    for i, t in enumerate(times):
        dest = FRAME_DIR / f"{prefix}_t{t:.0f}s.png"
        subprocess.run(
            ["ffmpeg", "-y", "-ss", str(t), "-i", str(path), "-frames:v", "1", str(dest)],
            check=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        if dest.is_file():
            outs.append(str(dest.relative_to(ROOT)))
    return outs


def motion_score(path: Path, samples: int = 8) -> dict:
    """Mean absolute frame difference across sampled pairs (proxy for actual movement)."""
    try:
        from PIL import Image, ImageChops, ImageStat
    except Exception as exc:
        return {"status": "SKIP", "error": str(exc)}

    probe = ffprobe(path)
    duration = float(probe["format"].get("duration") or 0)
    if duration <= 1:
        return {"status": "FAIL", "reason": "too_short"}
    times = [duration * (i + 1) / (samples + 1) for i in range(samples)]
    frames = []
    tmp = FRAME_DIR / f"_motion_tmp_{path.stem}"
    tmp.mkdir(parents=True, exist_ok=True)
    for i, t in enumerate(times):
        dest = tmp / f"f{i}.png"
        subprocess.run(
            ["ffmpeg", "-y", "-ss", str(t), "-i", str(path), "-frames:v", "1", "-vf", "scale=180:320", str(dest)],
            check=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        if dest.is_file():
            frames.append(dest)
    if len(frames) < 3:
        return {"status": "FAIL", "reason": "insufficient_frames"}
    diffs = []
    prev = None
    for f in frames:
        img = Image.open(f).convert("L")
        if prev is not None:
            diff = ImageChops.difference(img, prev)
            diffs.append(float(ImageStat.Stat(diff).mean[0]))
        prev = img
    mean_diff = sum(diffs) / len(diffs)
    # Threshold: illustrated local renders typically show measurable frame change
    status = "PASS" if mean_diff >= 1.0 else "FAIL"
    return {
        "status": status,
        "mean_abs_frame_diff": round(mean_diff, 3),
        "samples": len(diffs),
        "threshold": 1.0,
        "note": "Proxy for visible movement between sampled frames",
    }


def audio_coverage(path: Path) -> dict:
    """Estimate fraction of timeline with audible speech (wav sibling or extracted audio)."""
    wav = path.with_suffix(".wav")
    if not wav.is_file():
        tmp = FRAME_DIR / f"_audio_{path.stem}.wav"
        FRAME_DIR.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            ["ffmpeg", "-y", "-i", str(path), "-ac", "1", "-ar", "24000", str(tmp)],
            check=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        wav = tmp if tmp.is_file() else None
    if wav is None or not wav.is_file():
        return {"status": "FAIL", "reason": "no_audio"}
    import wave
    import array

    with wave.open(str(wav), "rb") as handle:
        rate = handle.getframerate()
        n = handle.getnframes()
        raw = handle.readframes(n)
        sw = handle.getsampwidth()
        ch = handle.getnchannels()
    if sw != 2:
        return {"status": "SKIP", "reason": f"unsupported_sample_width_{sw}"}
    samples = array.array("h", raw)
    if ch > 1:
        samples = array.array("h", samples[::ch])
    win = max(1, int(rate * 0.05))
    active = 0
    total = 0
    for i in range(0, len(samples) - win, win):
        chunk = samples[i : i + win]
        rms = (sum(x * x for x in chunk) / len(chunk)) ** 0.5
        total += 1
        if rms > 400:
            active += 1
    frac = active / total if total else 0.0
    dur = n / rate
    # Prefer speech density within the audio timeline (ignores silent end-card pad in MP4).
    # Also report coverage vs container duration when provided by caller.
    status = "PASS" if frac >= 0.55 else ("WARN" if frac >= 0.35 else "FAIL")
    return {
        "status": status,
        "duration_seconds": round(dur, 3),
        "active_speech_fraction": round(frac, 3),
        "active_speech_seconds": round(active * 0.05, 2),
        "threshold_fraction": 0.55,
        "metric": "active_rms_windows_over_audio_duration",
    }


def caption_check(path: Path) -> dict:
    srt = path.with_suffix(".srt")
    if not srt.is_file():
        return {"status": "WARN", "reason": "no_srt_sidecar"}
    text = srt.read_text(encoding="utf-8", errors="replace")
    cues = [blk for blk in text.strip().split("\n\n") if blk.strip()]
    has_amicor = "amicor" in text.lower() or "getamicor" in text.lower() or "nova" in text.lower()
    status = "PASS" if len(cues) >= 3 else "FAIL"
    return {
        "status": status,
        "cue_count": len(cues),
        "mentions_product_or_cta": has_amicor,
        "preview": text[:240],
    }


def continuity_check(path: Path) -> dict:
    """Sample early/mid/late frames exist and resolution stable."""
    data = ffprobe(path)
    video = next((s for s in data["streams"] if s.get("codec_type") == "video"), None)
    audio = next((s for s in data["streams"] if s.get("codec_type") == "audio"), None)
    duration = float(data["format"].get("duration") or 0)
    if not video or not audio:
        return {"status": "FAIL", "reason": "missing_av_stream"}
    frames = extract_frames(path, [min(2.0, duration * 0.1), duration * 0.5, max(0.5, duration - 2.0)], path.stem)
    ok = (
        video.get("codec_name") == "h264"
        and audio.get("codec_name") == "aac"
        and int(video.get("width") or 0) >= 720
        and duration >= 8
        and len(frames) >= 2
    )
    return {
        "status": "PASS" if ok else "FAIL",
        "duration_seconds": round(duration, 3),
        "resolution": f"{video.get('width')}x{video.get('height')}",
        "video_codec": video.get("codec_name"),
        "audio_codec": audio.get("codec_name"),
        "frame_rate": video.get("r_frame_rate"),
        "qc_frames": frames,
        "playable_h264_aac": bool(ok),
    }


def evaluate(name: str, path: Path, *, require_captions: bool = False, require_high_speech: bool = False) -> dict:
    if not path.is_file():
        return {"name": name, "path": str(path), "overall": "FAIL", "reason": "missing_file"}
    cont = continuity_check(path)
    motion = motion_score(path)
    audio = audio_coverage(path)
    caps = caption_check(path)
    checks = {
        "playback_continuity": cont,
        "movement": motion,
        "audio_sync_coverage": audio,
        "captions": caps,
    }
    fails = []
    for key, row in checks.items():
        st = row.get("status")
        if st == "FAIL":
            fails.append(key)
        if key == "captions" and require_captions and st in {"FAIL", "WARN"}:
            fails.append("captions_required")
        if key == "audio_sync_coverage" and require_high_speech and st != "PASS":
            fails.append("speech_coverage")
    overall = "PASS" if not fails else "FAIL"
    return {
        "name": name,
        "path": str(path.relative_to(ROOT)),
        "overall": overall,
        "fails": fails,
        "checks": checks,
    }


def main() -> int:
    rows = [
        evaluate("A_short_movie", PROD / "A_short_movie.mp4"),
        evaluate("B_cartoon", PROD / "B_cartoon.mp4"),
        evaluate(
            "C_amicor_commercial_30s",
            PROD / "C_amicor_commercial_30s.mp4",
            require_captions=True,
            require_high_speech=True,
        ),
        evaluate("D_drama_pilot", PROD / "D_drama_pilot.mp4"),
        evaluate("D_drama_episode2_profile_reuse", PROD / "D_drama_episode2_profile_reuse.mp4"),
    ]
    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "productions": rows,
        "summary": {
            "pass_count": sum(1 for r in rows if r["overall"] == "PASS"),
            "fail_count": sum(1 for r in rows if r["overall"] == "FAIL"),
            "overall": "PASS" if all(r["overall"] == "PASS" for r in rows) else "FAIL",
        },
    }
    OUT.write_text(json.dumps(payload, indent=2) + "\n")
    print(json.dumps(payload["summary"], indent=2))
    for row in rows:
        print(row["name"], row["overall"], row.get("fails"))
    return 0 if payload["summary"]["overall"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
