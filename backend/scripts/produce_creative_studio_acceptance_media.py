#!/usr/bin/env python3
"""Produce four local playable Creative Studio acceptance MP4s without paid LIVE.

A) Short movie — multi-scene original story
B) Cartoon — animated short
C) AMICOR 30s commercial — walking_presenter.render_walking_commercial_30s
D) Drama pilot — drama.parse_plan + local_drama_render (edge-tts), then episode-2 profile reuse

LIVE paid flags are forced OFF. Never submits Kling/fal/D-ID/Runway jobs.
"""

from __future__ import annotations

import asyncio
import json
import math
import os
import subprocess
import sys
import tempfile
import wave
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

OUT_DIR = Path(os.environ.get("NOVA_ACCEPTANCE_MEDIA_DIR") or ROOT.parent / "evidence" / "creative_studio" / "productions")


def _force_live_off() -> None:
    for key in list(os.environ):
        if "LIVE_ENABLED" in key and ("NOVA_CREATIVE" in key or "KLING" in key):
            del os.environ[key]
    # Belt-and-suspenders explicit OFF
    for key in (
        "NOVA_CREATIVE_IMAGE_LIVE_ENABLED",
        "NOVA_CREATIVE_VIDEO_LIVE_ENABLED",
        "NOVA_CREATIVE_KLING_LIVE_ENABLED",
        "NOVA_CREATIVE_VOICE_LIVE_ENABLED",
        "NOVA_CREATIVE_TALKING_PRESENTER_LIVE_ENABLED",
    ):
        os.environ[key] = "0"


def _ffmpeg() -> str:
    which = subprocess.run(["which", "ffmpeg"], capture_output=True, text=True, check=False)
    if which.returncode == 0 and which.stdout.strip():
        return which.stdout.strip()
    import imageio_ffmpeg

    return imageio_ffmpeg.get_ffmpeg_exe()


def _run(cmd: list[str], *, timeout: int = 300) -> None:
    run = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)
    if run.returncode != 0:
        detail = (run.stderr or run.stdout or "command failed").strip().splitlines()
        raise RuntimeError((detail[-1] if detail else "command failed")[:500])


async def _tts(text: str, voice: str, dest: Path) -> None:
    import edge_tts

    await edge_tts.Communicate(text, voice).save(str(dest))


def _espeak_wav(text: str, dest_wav: Path, *, voice: str = "en-us") -> None:
    binary = subprocess.run(["which", "espeak-ng"], capture_output=True, text=True, check=False)
    exe = binary.stdout.strip() if binary.returncode == 0 else ""
    if not exe:
        raise RuntimeError("espeak-ng unavailable for local voice fallback")
    # Slight pitch/speed variation so multi-character dialogue is distinguishable.
    pitch = "40" if "gb" in voice or voice.endswith("2") else "50"
    speed = "145" if "gb" in voice else "155"
    run = subprocess.run(
        [exe, "-w", str(dest_wav), "-s", speed, "-p", pitch, "-v", voice.split("+")[0], text[:1800]],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    if run.returncode != 0 or not dest_wav.is_file() or dest_wav.stat().st_size < 44:
        raise RuntimeError((run.stderr or run.stdout or "espeak failed")[:300])


def synthesize(text: str, dest: Path, *, voice: str = "en-US-JennyNeural") -> float:
    """Prefer free edge-tts; fall back to espeak-ng without paid LIVE providers."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg = _ffmpeg()
    wav = dest.with_suffix(".wav")
    candidates = [voice]
    for alt in ("en-US-JennyNeural", "en-US-GuyNeural", "en-US-AriaNeural", "en-US-ChristopherNeural"):
        if alt not in candidates:
            candidates.append(alt)
    last_error: Exception | None = None
    for candidate in candidates:
        try:
            asyncio.run(_tts(text, candidate, dest))
            if dest.is_file() and dest.stat().st_size > 200:
                _run([ffmpeg, "-y", "-i", str(dest), "-ac", "1", "-ar", "24000", str(wav)])
                with wave.open(str(wav)) as handle:
                    return handle.getnframes() / float(handle.getframerate())
        except Exception as exc:  # noqa: BLE001 — try next local free voice
            last_error = exc
            dest.unlink(missing_ok=True)
    # Local offline fallback — still free, never OpenAI/LIVE.
    espeak_voice = "en-gb" if "Guy" in voice or "Christopher" in voice or "Davis" in voice else "en-us"
    _espeak_wav(text, wav, voice=espeak_voice)
    # Keep an mp3 sibling for mux callers that expect dest to exist.
    _run([ffmpeg, "-y", "-i", str(wav), "-codec:a", "libmp3lame", "-q:a", "6", str(dest)])
    if last_error:
        print(f"edge-tts unavailable ({type(last_error).__name__}); used espeak-ng ({espeak_voice})")
    with wave.open(str(wav)) as handle:
        return handle.getnframes() / float(handle.getframerate())


def _font(size: int):
    from PIL import ImageFont

    path = ROOT / "app" / "core" / "nova" / "creative_studio" / "fonts" / "DejaVuSans.ttf"
    if path.is_file():
        return ImageFont.truetype(str(path), size)
    return ImageFont.load_default()


def _mux_scene_clip(
    *,
    frames_dir: Path,
    audio_wav: Path,
    dest: Path,
    fps: int,
    duration: float,
) -> None:
    ffmpeg = _ffmpeg()
    silent = dest.with_name(dest.stem + "-silent.mp4")
    _run(
        [
            ffmpeg,
            "-y",
            "-framerate",
            str(fps),
            "-i",
            str(frames_dir / "%05d.jpg"),
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            "-t",
            f"{duration:.3f}",
            "-an",
            str(silent),
        ]
    )
    _run(
        [
            ffmpeg,
            "-y",
            "-i",
            str(silent),
            "-i",
            str(audio_wav),
            "-filter_complex",
            f"[1:a]apad,atrim=0:{duration:.3f}[a]",
            "-map",
            "0:v:0",
            "-map",
            "[a]",
            "-c:v",
            "copy",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-shortest",
            "-movflags",
            "+faststart",
            str(dest),
        ]
    )


def _concat(paths: list[Path], dest: Path) -> None:
    ffmpeg = _ffmpeg()
    with tempfile.TemporaryDirectory(prefix="nova-concat-") as tmp_name:
        tmp = Path(tmp_name)
        manifest = tmp / "list.txt"
        manifest.write_text("".join(f"file '{p}'\n" for p in paths), encoding="utf-8")
        _run([ffmpeg, "-y", "-f", "concat", "-safe", "0", "-i", str(manifest), "-c", "copy", "-movflags", "+faststart", str(dest)])


def produce_short_movie(dest: Path) -> dict[str, Any]:
    """A — original multi-scene short with dialogue, transitions, credits."""
    from PIL import Image, ImageDraw

    scenes = [
        {
            "title": "Dawn Harbor",
            "speaker": "Lina",
            "voice": "en-US-JennyNeural",
            "line": (
                "The ferry lights are still on across the water. "
                "Someone left a brass key under the second lantern, and the tide is already turning."
            ),
            "palette": (18, 42, 68),
        },
        {
            "title": "The Key",
            "speaker": "Omar",
            "voice": "en-US-GuyNeural",
            "line": (
                "If this opens the old weather room, then last night was not a dream. "
                "Stay close. The dock boards still remember every storm."
            ),
            "palette": (42, 28, 58),
        },
        {
            "title": "Weather Room",
            "speaker": "Lina",
            "voice": "en-US-JennyNeural",
            "line": (
                "Maps of storms that never hit this coast. "
                "Whoever drew them knew our route before we chose it."
            ),
            "palette": (24, 52, 44),
        },
        {
            "title": "Choice",
            "speaker": "Omar",
            "voice": "en-US-GuyNeural",
            "line": (
                "We publish the charts, or we sail before sunrise. "
                "Either way, the harbor changes, and we have to choose together."
            ),
            "palette": (58, 32, 28),
        },
    ]
    width, height, fps = 720, 1280, 10
    ffmpeg = _ffmpeg()
    with tempfile.TemporaryDirectory(prefix="nova-movie-") as tmp_name:
        tmp = Path(tmp_name)
        clips: list[Path] = []
        for index, scene in enumerate(scenes, 1):
            audio = tmp / f"{index}.mp3"
            seconds = synthesize(scene["line"], audio, voice=scene["voice"]) + 0.45
            seconds = max(3.0, min(seconds, 9.0))
            frames = tmp / f"frames-{index}"
            frames.mkdir()
            frame_count = max(int(seconds * fps), 2)
            for frame_i in range(frame_count):
                t = frame_i / fps
                fade = min(1.0, t / 0.45) if index > 1 else 1.0
                img = Image.new("RGB", (width, height), tuple(int(c * fade) for c in scene["palette"]))
                draw = ImageDraw.Draw(img)
                # Harbor environment + two interacting characters (local procedural, not slideshow).
                y = int(height * 0.55 + 12 * math.sin(t * 1.4))
                draw.rectangle((0, y, width, height), fill=(10, 16, 24))
                # Lantern row / dock posts
                for lx in range(40, width, 110):
                    draw.rectangle((lx, y - 70, lx + 10, y), fill=(90, 70, 40))
                    glow = 10 + int(6 * abs(math.sin(t * 2 + lx)))
                    draw.ellipse((lx - 8, y - 90 - glow // 2, lx + 18, y - 70 + glow // 2), fill=(255, 200, 120))
                boat_x = int(40 + (width - 120) * (t / max(0.1, seconds)))
                draw.polygon([(boat_x, y - 10), (boat_x + 90, y - 10), (boat_x + 70, y + 25), (boat_x + 10, y + 25)], fill=(220, 210, 180))
                # Lina (warm) and Omar (cool) — consistent identities across scenes.
                lina_x = int(width * 0.38 + 18 * math.sin(t * 1.2))
                omar_x = int(width * 0.62 + 14 * math.cos(t * 1.1))
                speaking = scene["speaker"]
                for cx, skin, coat, name in (
                    (lina_x, (198, 150, 110), (40, 70, 110), "Lina"),
                    (omar_x, (160, 118, 88), (48, 42, 58), "Omar"),
                ):
                    active = name == speaking
                    bob = abs(math.sin(t * (3.2 if active else 1.6))) * (16 if active else 6)
                    base = y - 20 - int(bob)
                    stride = math.sin(t * 4) if active else 0
                    draw.line([(cx - 12, base - 40), (cx - 18 - 20 * stride, base + 40)], fill=coat, width=12)
                    draw.line([(cx + 12, base - 40), (cx + 18 + 20 * stride, base + 40)], fill=coat, width=12)
                    draw.rounded_rectangle((cx - 36, base - 140, cx + 36, base - 40), radius=16, fill=coat)
                    draw.ellipse((cx - 26, base - 190, cx + 26, base - 140), fill=skin)
                    draw.ellipse((cx - 28, base - 200, cx + 28, base - 160), fill=(28, 18, 14))
                    mouth = 8 if active else 2
                    draw.ellipse((cx - 10, base - 155, cx + 10, base - 155 + mouth), fill=(90, 40, 50))
                    if active:
                        hand = (cx + 50, base - 110 - int(12 * abs(math.sin(t * 5))))
                        draw.line([(cx + 20, base - 120), hand], fill=coat, width=10)
                        draw.ellipse((hand[0] - 8, hand[1] - 8, hand[0] + 8, hand[1] + 8), fill=skin)
                draw.text((24, 28), "LOCAL SHORT MOVIE — procedural scenes", font=_font(20), fill=(255, 210, 128))
                draw.text((24, 60), scene["title"], font=_font(32), fill=(255, 255, 255))
                draw.text((24, 110), f'{scene["speaker"]}:', font=_font(22), fill=(200, 230, 255))
                # Caption
                wrap = scene["line"]
                draw.rounded_rectangle((16, height - 180, width - 16, height - 40), radius=12, fill=(8, 12, 20))
                draw.text((28, height - 160), wrap[:42], font=_font(18), fill=(255, 255, 255))
                if len(wrap) > 42:
                    draw.text((28, height - 130), wrap[42:84], font=_font(18), fill=(255, 255, 255))
                img.save(frames / f"{frame_i:05d}.jpg", quality=78)
                img.close()
            clip = tmp / f"{index}.mp4"
            _mux_scene_clip(frames_dir=frames, audio_wav=audio.with_suffix(".wav"), dest=clip, fps=fps, duration=seconds)
            clips.append(clip)

        # Credits card with fade
        credit = tmp / "credits.png"
        card = Image.new("RGB", (width, height), (6, 8, 14))
        draw = ImageDraw.Draw(card)
        draw.text((40, height // 2 - 60), "Written & assembled locally", font=_font(28), fill=(255, 255, 255))
        draw.text((40, height // 2 - 20), "Harbor Charts — original short", font=_font(26), fill=(255, 210, 128))
        draw.text((40, height // 2 + 30), "Not paid provider media", font=_font(20), fill=(180, 200, 220))
        card.save(credit)
        credit_clip = tmp / "credits.mp4"
        _run(
            [
                ffmpeg,
                "-y",
                "-loop",
                "1",
                "-i",
                str(credit),
                "-f",
                "lavfi",
                "-i",
                "anullsrc=r=24000:cl=mono",
                "-vf",
                "fade=t=in:st=0:d=0.6,fade=t=out:st=2.2:d=0.6",
                "-t",
                "3.0",
                "-c:v",
                "libx264",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-shortest",
                str(credit_clip),
            ]
        )
        clips.append(credit_clip)
        dest.parent.mkdir(parents=True, exist_ok=True)
        _concat(clips, dest)
    return {
        "path": str(dest),
        "render_mode": "local_short_movie_assembly",
        "honesty_label": "LOCAL_SYNTHETIC multi-scene original story",
        "paid_provider_charges": False,
        "scene_count": len(scenes),
    }


def produce_cartoon(dest: Path) -> dict[str, Any]:
    """B — original cartoon with characters, movement, dialogue, sound."""
    from PIL import Image, ImageDraw

    beats = [
        (
            "Pip",
            "en-US-AriaNeural",
            "The blue kite is stuck in the tallest pine again, and the wind will not wait!",
            (70, 150, 210),
        ),
        (
            "Bo",
            "en-US-ChristopherNeural",
            "I brought the springy shoes and a spare string. Race you to the branches!",
            (240, 170, 70),
        ),
        (
            "Pip",
            "en-US-AriaNeural",
            "One bounce, two bounce — catch the string on three, then hold on tight!",
            (90, 180, 120),
        ),
        (
            "Both",
            "en-US-JennyNeural",
            "We freed the kite! The sky is ours until supper, and the park is cheering.",
            (210, 120, 180),
        ),
    ]
    width, height, fps = 720, 1280, 12
    with tempfile.TemporaryDirectory(prefix="nova-cartoon-") as tmp_name:
        tmp = Path(tmp_name)
        clips: list[Path] = []
        for index, (speaker, voice, line, sky) in enumerate(beats, 1):
            audio = tmp / f"{index}.mp3"
            seconds = synthesize(line, audio, voice=voice) + 0.35
            seconds = max(2.5, min(seconds, 8.0))
            frames = tmp / f"frames-{index}"
            frames.mkdir()
            frame_count = max(int(seconds * fps), 2)
            for frame_i in range(frame_count):
                t = frame_i / fps
                img = Image.new("RGB", (width, height), sky)
                draw = ImageDraw.Draw(img)
                # Cartoon park: ground, trees, articulated walk/jump (style-appropriate, not photoreal).
                draw.ellipse((-80, height * 0.62, width + 80, height + 120), fill=(60, 160, 80))
                draw.rectangle((80, int(height * 0.42), 130, int(height * 0.68)), fill=(90, 60, 30))
                draw.ellipse((20, int(height * 0.28), 190, int(height * 0.52)), fill=(40, 130, 70))
                draw.rectangle((width - 160, int(height * 0.40), width - 110, int(height * 0.68)), fill=(90, 60, 30))
                draw.ellipse((width - 210, int(height * 0.26), width - 50, int(height * 0.50)), fill=(36, 120, 64))
                bounce = abs(math.sin(t * 6.5)) * 48
                walk_phase = t * math.pi * 2 / 0.45
                for cx, color, name, leg_color in (
                    (width * 0.35, (255, 120, 140), "Pip", (200, 70, 100)),
                    (width * 0.65, (80, 140, 255), "Bo", (40, 90, 190)),
                ):
                    active = name == speaker or speaker == "Both"
                    y = int(height * 0.58 - (bounce if active else bounce * 0.25))
                    stride = math.sin(walk_phase if active else walk_phase * 0.5)
                    # Legs / arms swing — genuine cartoon locomotion, not a static sticker.
                    draw.line([(cx - 10, y + 40), (cx - 18 - 22 * stride, y + 95)], fill=leg_color, width=10)
                    draw.line([(cx + 10, y + 40), (cx + 18 + 22 * stride, y + 95)], fill=leg_color, width=10)
                    draw.ellipse((cx - 14 - 22 * stride, y + 88, cx - 2 - 22 * stride, y + 100), fill=(30, 30, 40))
                    draw.ellipse((cx + 2 + 22 * stride, y + 88, cx + 14 + 22 * stride, y + 100), fill=(30, 30, 40))
                    draw.ellipse((cx - 55, y - 55, cx + 55, y + 55), fill=color)
                    arm_y = y + 10 + int(18 * math.cos(walk_phase if active else 0))
                    draw.line([(cx - 40, y), (cx - 70, arm_y)], fill=color, width=9)
                    draw.line([(cx + 40, y), (cx + 70, arm_y - int(10 * stride))], fill=color, width=9)
                    eye_y = y - 10
                    draw.ellipse((cx - 22, eye_y - 12, cx - 6, eye_y + 8), fill=(255, 255, 255))
                    draw.ellipse((cx + 6, eye_y - 12, cx + 22, eye_y + 8), fill=(255, 255, 255))
                    draw.ellipse((cx - 16, eye_y - 4, cx - 10, eye_y + 2), fill=(20, 20, 30))
                    draw.ellipse((cx + 10, eye_y - 4, cx + 16, eye_y + 2), fill=(20, 20, 30))
                    mouth = 10 if active else 3
                    draw.ellipse((cx - 14, y + 12, cx + 14, y + 12 + mouth), fill=(40, 20, 30))
                # Kite motion
                kite_x = int(80 + (width - 160) * ((t / seconds) % 1))
                kite_y = int(140 + 30 * math.sin(t * 3))
                draw.polygon([(kite_x, kite_y), (kite_x + 50, kite_y + 30), (kite_x, kite_y + 60), (kite_x - 50, kite_y + 30)], fill=(255, 240, 90))
                draw.line([(kite_x, kite_y + 60), (width * 0.35, height * 0.55)], fill=(255, 255, 255), width=2)
                draw.text((20, 24), "LOCAL CARTOON — procedural animation", font=_font(20), fill=(20, 30, 40))
                draw.rounded_rectangle((16, height - 170, width - 16, height - 36), radius=14, fill=(20, 24, 40))
                draw.text((28, height - 150), f"{speaker}: {line[:40]}", font=_font(18), fill=(255, 255, 255))
                if len(line) > 40:
                    draw.text((28, height - 120), line[40:80], font=_font(18), fill=(255, 255, 255))
                img.save(frames / f"{frame_i:05d}.jpg", quality=78)
                img.close()
            clip = tmp / f"{index}.mp4"
            _mux_scene_clip(frames_dir=frames, audio_wav=audio.with_suffix(".wav"), dest=clip, fps=fps, duration=seconds)
            clips.append(clip)
        dest.parent.mkdir(parents=True, exist_ok=True)
        _concat(clips, dest)
    return {
        "path": str(dest),
        "render_mode": "local_cartoon_assembly",
        "honesty_label": "LOCAL_SYNTHETIC original cartoon short",
        "paid_provider_charges": False,
        "beat_count": len(beats),
    }


def produce_commercial(dest: Path, *, width: int = 720, height: int = 1280) -> dict[str, Any]:
    """C — AMICOR 30s local procedural presenter (owner direction; no plate illusion claim)."""
    from app.core.nova.creative_studio.generation import assemble_short_video
    from app.core.nova.creative_studio.walking_presenter import (
        render_walking_commercial_30s,
        validate_presenter_mp4,
    )

    board = assemble_short_video(
        topic="AMICOR Nova for small business owners",
        audience="small business owners",
        platform="TikTok",
        duration_target=30,
        style="modern professional office",
        tone="clear and confident",
        cta="Visit getamicor.com to explore AMICOR Nova.",
        brand_name="AMICOR",
    )
    # Full ~28–30s neural speech (rate-fit inside walking renderer). CTA includes getamicor.com.
    script = (
        "Meet AMICOR Nova — one trusted workspace for freight, creative, and growth. "
        "Busywork piles up fast for owners, and it steals focus from work that matters. "
        "Nova helps organize requests, follow-ups, documents, and next steps, with drafts you review first. "
        "Plan the work, prove the quality, and deliver with owner control. "
        "Keep ownership with you at every step. "
        "Visit getamicor.com to explore AMICOR Nova today."
    )
    # Force procedural articulated walk matching owner presenter direction.
    # Do NOT pass a Genova still — plate shift is not realistic walking.
    result = render_walking_commercial_30s(
        output_mp4=dest,
        scenes=board["scenes"],
        script=script,
        license_status="AMBER",
        presenter_image=None,
        width=width,
        height=height,
    )
    probe = validate_presenter_mp4(dest, min_seconds=28.0, max_seconds=32.0)
    return {
        "path": str(dest),
        "render_mode": result.get("render_mode"),
        "honesty_label": (
            "LOCAL procedural African-American navy presenter with articulated walk cycle, "
            "edge-tts narration, phoneme mouth aperture. Not Kling/fal/D-ID photoreal."
        ),
        "paid_provider_charges": result.get("paid_provider_charges"),
        "duration_seconds": result.get("duration_seconds"),
        "lip_sync": result.get("lip_sync"),
        "visible_end_card": result.get("visible_end_card"),
        "validation": probe,
        "visual_mode": result.get("visual_mode"),
        "production_quality_class": result.get("production_quality_class"),
        "realistic_human_performance": False,
        "width": width,
        "height": height,
    }


def produce_drama(out_dir: Path) -> dict[str, Any]:
    """D — drama pilot via drama.parse_plan + local voice/motion; verify profile reuse."""
    from app.core.nova.creative_studio.drama import SAMPLE, parse_plan
    from app.core.nova.creative_studio.local_drama_render import (
        load_character_profiles,
        plan_from_profiles,
        render_local_drama_episode,
        save_character_profiles,
    )

    rich = dict(SAMPLE)
    rich["dialogue"] = (
        "Eli: Someone told me to leave this sealed envelope at midnight, no questions asked.\n"
        "Maya: That envelope was supposed to disappear before the lobby cameras woke up.\n"
        "Eli: Then why is your name written on the flap in your own hand?\n"
        "Maya: Because I wrote it when I still thought I could warn you in time.\n"
        "Eli: Who were you trying to warn, and why is the night desk watching us?\n"
        "Maya: You. The man behind you is not your driver — walk with me now."
    )
    pilot_plan = parse_plan(rich)
    profiles_path = out_dir / "drama_character_profiles.json"
    save_character_profiles(pilot_plan, profiles_path)
    pilot_mp4 = out_dir / "D_drama_pilot.mp4"
    pilot = render_local_drama_episode(
        plan=pilot_plan,
        output_mp4=pilot_mp4,
        profiles_path=profiles_path,
        episode_label="pilot",
    )

    profiles = load_character_profiles(profiles_path)
    ep2_dialogue = (
        "Maya: You came back without the envelope, and the lobby cameras are still rolling on us.\n"
        "Eli: I delivered the warning to the night desk myself. The driver never arrived at the curb.\n"
        "Maya: Then we rewrite the midnight plan before the next train leaves the platform.\n"
        "Eli: Same lobby. Same faces. Different exit — and this time we leave together, quietly.\n"
        "Maya: Keep your voice low. The chandelier microphones catch more than music.\n"
        "Eli: Then walk beside me to the service corridor. We finish this before sunrise."
    )
    ep2_plan = plan_from_profiles(
        profiles,
        setting=profiles["setting_seed"],
        dialogue=ep2_dialogue,
    )
    # Continuity check: names + voices unchanged
    assert [c["name"] for c in ep2_plan["characters"]] == [c["name"] for c in profiles["characters"]]
    assert [c["voice"] for c in ep2_plan["characters"]] == [c["voice"] for c in profiles["characters"]]
    ep2_mp4 = out_dir / "D_drama_episode2_profile_reuse.mp4"
    ep2 = render_local_drama_episode(
        plan=ep2_plan,
        output_mp4=ep2_mp4,
        profiles_path=None,
        episode_label="episode-2-profile-reuse",
    )
    return {
        "path": str(pilot_mp4),
        "episode2_path": str(ep2_mp4),
        "profiles_path": str(profiles_path),
        "pilot": pilot,
        "episode2": ep2,
        "profile_reuse_verified": True,
        "render_mode": "local_drama_illustrated",
        "honesty_label": "LOCAL_SYNTHETIC drama using drama.parse_plan + edge-tts; not paid provider media",
        "paid_provider_charges": False,
    }


def _copy_named(src: Path, dest: Path) -> None:
    dest.write_bytes(src.read_bytes())
    for suffix in (".srt", ".wav", ".json"):
        side = src.with_suffix(suffix)
        if side.is_file():
            dest.with_suffix(suffix).write_bytes(side.read_bytes())


def main() -> int:
    _force_live_off()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    summary: dict[str, Any] = {
        "live_flags_forced_off": True,
        "fal_key_present_but_unused": bool(str(os.getenv("FAL_KEY") or "").strip()),
        "paid_provider_charges": False,
        "production_quality_class_default": "local_procedural",
        "productions": {},
    }
    print("Rendering A short movie (Harbor Charts)...")
    movie = produce_short_movie(OUT_DIR / "A_short_movie.mp4")
    movie["production_quality_class"] = "local_procedural"
    summary["productions"]["A_short_movie"] = movie
    _copy_named(OUT_DIR / "A_short_movie.mp4", OUT_DIR / "short_movie_harbor_lights.mp4")
    (OUT_DIR / "short_movie_harbor_lights.json").write_text(
        json.dumps({**movie, "title": "Harbor Charts"}, indent=2) + "\n", encoding="utf-8"
    )

    print("Rendering B cartoon (Pixel Park)...")
    cartoon = produce_cartoon(OUT_DIR / "B_cartoon.mp4")
    cartoon["production_quality_class"] = "local_procedural"
    summary["productions"]["B_cartoon"] = cartoon
    _copy_named(OUT_DIR / "B_cartoon.mp4", OUT_DIR / "cartoon_pixel_park.mp4")
    (OUT_DIR / "cartoon_pixel_park.json").write_text(
        json.dumps({**cartoon, "title": "Pixel Park"}, indent=2) + "\n", encoding="utf-8"
    )

    print("Rendering C commercial vertical...")
    commercial_v = produce_commercial(OUT_DIR / "C_amicor_commercial_30s.mp4", width=720, height=1280)
    summary["productions"]["C_amicor_commercial_30s"] = commercial_v
    _copy_named(OUT_DIR / "C_amicor_commercial_30s.mp4", OUT_DIR / "amicor_commercial_30s.mp4")

    print("Rendering C commercial horizontal (16:9)...")
    commercial_h = produce_commercial(
        OUT_DIR / "C_amicor_commercial_30s_horizontal.mp4", width=1280, height=720
    )
    summary["productions"]["C_amicor_commercial_30s_horizontal"] = commercial_h

    print("Rendering D drama pilot + episode 2 profile reuse...")
    drama = produce_drama(OUT_DIR)
    drama["production_quality_class"] = "local_procedural"
    summary["productions"]["D_drama_pilot"] = drama
    _copy_named(OUT_DIR / "D_drama_pilot.mp4", OUT_DIR / "drama_pilot_midnight_envelope.mp4")
    (OUT_DIR / "drama_pilot_midnight_envelope.json").write_text(
        json.dumps(
            {
                "title": "Midnight Envelope",
                "pilot": drama.get("pilot"),
                "episode2": drama.get("episode2"),
                "profile_reuse_verified": True,
                "production_quality_class": "local_procedural",
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    (OUT_DIR / "production_summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))
    required = [
        OUT_DIR / "A_short_movie.mp4",
        OUT_DIR / "B_cartoon.mp4",
        OUT_DIR / "C_amicor_commercial_30s.mp4",
        OUT_DIR / "C_amicor_commercial_30s_horizontal.mp4",
        OUT_DIR / "D_drama_pilot.mp4",
        OUT_DIR / "D_drama_episode2_profile_reuse.mp4",
    ]
    missing = [str(p) for p in required if not p.is_file() or p.stat().st_size < 1024]
    if missing:
        print("MISSING", missing, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
