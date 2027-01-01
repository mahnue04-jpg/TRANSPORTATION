"""Private owner-review demo for the articulated Movie Studio engine.

Uses original Magical Forest Adventure artwork only when those files are
supplied. Fixture drawings are never renamed to Mahyen, Issa, or Yeawon.
Release STOP stays active. No paid providers.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.core.nova.creative_studio.flags import RELEASE_STOP_ACTIVE  # noqa: E402
from app.core.nova.creative_studio.movie_encode import encode_imported_movie  # noqa: E402
from app.core.nova.creative_studio.movie_render import MovieRenderError  # noqa: E402
from app.core.nova.creative_studio.soundtrack import _ffmpeg, write_synthetic_tone_wav  # noqa: E402

CAST = ("Mahyen", "Issa", "Yeawon")
LINES = (
    ("Mahyen", "Walk with me into the forest."),
    ("Issa", "Turn toward the river with me."),
    ("Yeawon", "We stay together and answer."),
)


def _speak(text: str, dest: Path) -> Path:
    wav = dest.with_suffix(".wav")
    spoken = subprocess.run(
        ["espeak-ng", "-w", str(wav), "-s", "135", "-v", "en-us", text],
        check=False, capture_output=True, text=True, timeout=30,
    )
    if spoken.returncode != 0 or not wav.is_file():
        raise SystemExit("Local espeak-ng could not synthesize demo dialogue.")
    return wav


def _find_originals(folder: Path) -> dict[str, Path]:
    found: dict[str, Path] = {}
    if not folder.is_dir():
        return found
    for name in CAST:
        for suffix in (".png", ".jpg", ".jpeg", ".webp"):
            candidate = folder / f"{name}{suffix}"
            if candidate.is_file():
                found[name] = candidate
                break
            lowered = folder / f"{name.lower()}{suffix}"
            if lowered.is_file():
                found[name] = lowered
                break
    return found


def _fixture(path: Path, color: tuple[int, int, int], label: str) -> Path:
    image = Image.new("RGBA", (180, 280), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.ellipse((50, 12, 130, 92), fill=color + (255,))
    draw.ellipse((68, 40, 80, 54), fill=(20, 16, 16, 255))
    draw.ellipse((100, 40, 112, 54), fill=(20, 16, 16, 255))
    draw.ellipse((78, 66, 102, 78), fill=(90, 32, 40, 255))
    draw.rectangle((55, 88, 125, 175), fill=color + (255,))
    draw.rectangle((18, 96, 55, 168), fill=color + (255,))
    draw.rectangle((125, 96, 162, 168), fill=color + (255,))
    draw.rectangle((60, 175, 85, 262), fill=color + (255,))
    draw.rectangle((95, 175, 120, 262), fill=color + (255,))
    image.save(path)
    return path


def main() -> int:
    publish = Path(os.environ.get("AMICOR_DEMO_DIR") or "/opt/cursor/artifacts/articulation-demo")
    publish.mkdir(parents=True, exist_ok=True)
    out = Path(os.environ.get("AMICOR_DEMO_WORK") or "/tmp/amicor-articulation-demo")
    out.mkdir(parents=True, exist_ok=True)
    originals = _find_originals(Path(os.environ.get("NOVA_MAGICAL_FOREST_ASSET_DIR") or ""))
    using_originals = len(originals) == 3
    work = out / "work"
    work.mkdir(exist_ok=True)
    cast = []
    colors = {"Mahyen": (46, 92, 140), "Issa": (150, 72, 48), "Yeawon": (46, 120, 78)}
    labels = CAST if using_originals else ("Fixture A", "Fixture B", "Fixture C")
    for index, name in enumerate(CAST):
        image = originals.get(name) if using_originals else _fixture(work / f"fixture-{index}.png", colors[name], labels[index])
        cast.append({
            "id": f"cast-{index}",
            "name": labels[index],
            "image_path": str(image),
            "source": "imported_character_library",
            "role": "main",
            "production_role": "main",
            "relative_height": 1.0,
            "rig": {},
        })
    forest = work / "forest.png"
    background = Image.new("RGB", (960, 540), (28, 62, 42))
    draw = ImageDraw.Draw(background)
    for index, label in enumerate(labels):
        draw.text((120 + index * 280, 500), label, fill=(230, 230, 220))
    background.save(forest)
    bed = work / "bed.wav"
    write_synthetic_tone_wav(bed, seconds=12.0, frequency=146, amplitude=0.08)
    scenes = []
    speaker_ids = {cast[i]["name"]: cast[i]["id"] for i in range(3)}
    name_map = dict(zip(CAST, labels))
    for index, (speaker, line) in enumerate(LINES):
        spoken_name = name_map[speaker]
        voice = _speak(line, work / f"line-{index}.wav")
        scenes.append({
            "index": index + 1,
            "duration_seconds": 4.0,
            "camera": "static",
            "transition": "cut",
            "environment_path": str(forest),
            "cast": cast,
            "speaker_id": speaker_ids[spoken_name],
            "dialogue": line if using_originals else f"{spoken_name}: {line}",
            "dialogue_path": str(voice),
            "voice_id": f"voice-{index}",
            "soundtrack_path": str(bed),
            "interaction_enabled": True,
            "interaction": "turn toward the speaker",
            "movement": {
                "gesture": "walk" if index == 0 else "explain",
                "actors": {
                    cast[0]["id"]: {"gesture": "walk" if index == 0 else "listen", "start_x": -0.16, "end_x": -0.02},
                    cast[1]["id"]: {"gesture": "walk" if index == 0 else ("explain" if index == 1 else "listen"), "start_x": 0.0, "end_x": 0.0},
                    cast[2]["id"]: {"gesture": "walk" if index == 0 else ("listen" if index < 2 else "explain"), "start_x": 0.16, "end_x": 0.02},
                },
            },
        })
    output = out / ("magical-forest-private-demo.mp4" if using_originals else "articulated-engine-private-demo.mp4")
    if output.exists():
        output.unlink()
    try:
        encoded = encode_imported_movie({"preset_substituted": False, "scenes": scenes}, output, width=960, height=540, max_seconds=12)
    except MovieRenderError as exc:
        raise SystemExit(f"{exc.code}: {exc.message}") from exc
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type,codec_name", "-of", "json", str(output)],
        check=True, capture_output=True, text=True,
    )
    audio = subprocess.check_output([_ffmpeg(), "-v", "error", "-i", str(output), "-vn", "-f", "s16le", "-ac", "1", "-ar", "24000", "-"])
    peak = max(abs(int.from_bytes(audio[i:i + 2], "little", signed=True)) for i in range(0, len(audio), 2))
    frames = []
    for stamp, name in (("0.6", "walk"), ("4.6", "speak"), ("8.6", "interact")):
        frame = out / f"frame-{name}.png"
        subprocess.run([_ffmpeg(), "-y", "-ss", stamp, "-i", str(output), "-frames:v", "1", str(frame)], check=True, capture_output=True)
        frames.append(str(frame))
    report = {
        "release_stop": RELEASE_STOP_ACTIVE,
        "using_original_mahyen_issa_yeawon_art": using_originals,
        "cast_labels": labels,
        "output": str(output),
        "encoded": encoded,
        "ffprobe": json.loads(probe.stdout),
        "audio_peak": peak,
        "frames": frames,
        "paid_provider_charges": False,
    }
    (out / "demo-report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    for path in [output, out / "demo-report.json", *[Path(item) for item in frames]]:
        target = publish / path.name
        target.write_bytes(path.read_bytes())
    report["published"] = str(publish / output.name)
    print(json.dumps(report, indent=2))
    if peak < 400:
        raise SystemExit("Demo audio is silent.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
