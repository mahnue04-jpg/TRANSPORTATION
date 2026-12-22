"""Assemble a 30-60s two-character dialogue with free local voices.

Uses the existing short-drama plan and FFmpeg assembly. Voices are free
edge-tts. Pictures are labeled still plates, not generated people.
"""
from __future__ import annotations

import asyncio
import subprocess
import sys
import wave
from pathlib import Path

from PIL import Image, ImageDraw

BACKEND = Path(__file__).resolve().parents[2] / "backend"
sys.path.insert(0, str(BACKEND))

import imageio_ffmpeg  # noqa: E402

from app.core.nova.creative_studio.drama import SAMPLE  # noqa: E402
from app.core.nova.creative_studio.service import CreativeStudioService  # noqa: E402
from app.core.nova.creative_studio.store import CreativeStudioStore  # noqa: E402
import app.core.nova.creative_studio.drama as drama_module  # noqa: E402

OUT = Path(__file__).resolve().parent
FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
LINES = [
    ("Maya", "en-US-JennyNeural", "Welcome to the lobby. The midnight envelope is still on my desk."),
    ("Eli", "en-US-GuyNeural", "Someone told me to leave this with you and walk away."),
    ("Maya", "en-US-JennyNeural", "Then you should know I wrote the warning inside it."),
    ("Eli", "en-US-GuyNeural", "The man by the door said he was my driver."),
    ("Maya", "en-US-JennyNeural", "He is not. Stay where I can see you."),
    ("Eli", "en-US-GuyNeural", "Who else knows I was coming tonight?"),
    ("Maya", "en-US-JennyNeural", "Only the person who asked me to keep you in this room."),
    ("Eli", "en-US-GuyNeural", "Then we wait together until the doors lock."),
]


def plate(name: str, fill: tuple[int, int, int], dest: Path) -> None:
    image = Image.new("RGB", (720, 1280), (18, 28, 48))
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, 720, 120), fill=(12, 18, 32))
    draw.text((36, 44), "Hotel lobby", fill=(220, 210, 180))
    draw.rounded_rectangle((80, 280, 640, 980), radius=36, fill=fill)
    draw.text((250, 560), name, fill=(20, 20, 20) if name == "Maya" else (245, 240, 230))
    draw.text((36, 1160), "Assembled still plate. Not generated motion.", fill=(220, 220, 220))
    image.save(dest)
    image.close()


def mp4_from_plate(png: Path, dest: Path) -> None:
    subprocess.run(
        [FFMPEG, "-y", "-loop", "1", "-i", str(png), "-t", "1", "-r", "25",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", str(dest)],
        check=True,
        capture_output=True,
    )


async def speak_all(folder: Path) -> list[Path]:
    import edge_tts

    wavs = []
    for index, (speaker, voice, text) in enumerate(LINES, 1):
        mp3 = folder / f"line-{index}.mp3"
        wav = folder / f"line-{index}.wav"
        await edge_tts.Communicate(text, voice).save(str(mp3))
        subprocess.run(
            [FFMPEG, "-y", "-i", str(mp3), "-ac", "1", "-ar", "24000", str(wav)],
            check=True,
            capture_output=True,
        )
        wavs.append(wav)
    return wavs


def wav_seconds(path: Path) -> float:
    with wave.open(str(path), "rb") as handle:
        return handle.getnframes() / handle.getframerate()


def main() -> None:
    work = OUT / "_drama_build"
    work.mkdir(exist_ok=True)
    wavs = asyncio.run(speak_all(work))
    spoken = sum(wav_seconds(path) for path in wavs)
    assembled_estimate = spoken + (0.25 * len(wavs))
    print(f"spoken_seconds={spoken:.2f} estimated_assembly={assembled_estimate:.2f}", flush=True)
    if not 30 <= assembled_estimate <= 60:
        raise SystemExit(f"Dialogue duration {assembled_estimate:.2f}s is outside 30-60 seconds.")
    colors = {"Maya": (236, 224, 196), "Eli": (54, 58, 66)}
    plates = {}
    for name, fill in colors.items():
        png = work / f"{name.lower()}.png"
        clip = work / f"{name.lower()}.mp4"
        plate(name, fill, png)
        mp4_from_plate(png, clip)
        plates[name] = clip
    service = CreativeStudioService(CreativeStudioStore())
    project = service.create_project(
        "owner",
        {"title": "The Envelope", "project_type": "short_drama", "platform": "TikTok", "duration_target": 30},
    )
    payload = {
        "setting": SAMPLE["setting"],
        "characters": SAMPLE["characters"],
        "dialogue": "\n".join(f"{speaker}: {text}" for speaker, _voice, text in LINES),
    }
    service.save_drama_plan("owner", project["id"], payload)
    plan = service._drama_plan("owner", project["id"])[1]
    drama_module._resolve_creative_media_url = lambda url: Path(url) if url else None
    drama_module._creative_media_root_and_prefix = lambda: (OUT, "/media/owner-review")
    for index, (speaker, _voice, text) in enumerate(LINES, 1):
        service._save_text_asset(
            owner_id="owner", project_id=project["id"], kind="audio", title=f"{index}. {speaker}",
            content=text, url=str(wavs[index - 1]),
            metadata={"drama_revision": plan["revision"], "line_index": index, "speaker": speaker,
                      "voice_engine": "edge-tts", "paid_provider_charges": False},
        )
        service._save_text_asset(
            owner_id="owner", project_id=project["id"], kind="video", title=f"{index}. {speaker} plate",
            content=speaker, url=str(plates[speaker]),
            metadata={"provider_result": {"provider": "local_still_plate", "brief": {"scene_index": index}},
                      "generation_class": "assembled_still_plate", "true_ai_motion_synthesis": False},
        )
    result = service.assemble_drama("owner", project["id"])
    meta = result["asset"]["metadata"]
    print(f"duration={meta['duration_seconds']:.3f}", flush=True)
    print(f"lip_sync_verified={meta['lip_sync_verified']}", flush=True)
    print(result["url"], flush=True)


if __name__ == "__main__":
    main()
