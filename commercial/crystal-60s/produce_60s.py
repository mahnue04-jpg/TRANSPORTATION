#!/usr/bin/env python3
"""Build the 60-second Crystal product commercial from recovered existing footage.

The only recovered platform take is 30 seconds. This producer uses that take
twice, keeps Crystal on screen, places the six authentic product screens, and
closes on the official logo and getamicor.com. It does not call paid generation.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import shutil
import subprocess
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SOURCE_CANDIDATES = [
    Path(os.environ["CRYSTAL30_ROOT"]) if os.environ.get("CRYSTAL30_ROOT") else None,
    Path("/opt/cursor/artifacts/crystal-30s-continuous"),
    REPO / "commercial" / "crystal-assets",
]
OUT = Path(os.environ.get("CRYSTAL60_OUT", "/opt/cursor/artifacts/crystal-60s/deliver"))
WORK = Path(os.environ.get("CRYSTAL60_WORK", "/tmp/crystal-60s-compose"))
COMPOSE = REPO / "commercial/crystal-30s/compose_commercial.py"
APPROVED_30S = REPO / "commercial/crystal-30s/deliver/crystal-product-commercial-30s.mp4"
APPROVED_30S_SHA = "727d10f7e884afdb260b29492e352caaa7162a6a3ba0f1e33f0c2250047ff976"

LINES = [
    ("intro", 0.20, "Meet AMICOR.", "Meet AH-mih-kor."),
    (
        "personal",
        3.60,
        "VoiceLedger Pro Personal tracks income, expenses, and mileage.",
        "VoiceLedger Pro Personal tracks income, expenses, and mileage.",
    ),
    (
        "business",
        11.00,
        "VoiceLedger Pro Business manages company finances and tax reserves.",
        "VoiceLedger Pro Business manages company finances and tax reserves.",
    ),
    (
        "growth",
        18.40,
        "Growth Agent plans website audits and monthly marketing.",
        "Growth Agent plans website audits and monthly marketing.",
    ),
    (
        "operations",
        30.40,
        "Operations Agent prepares tasks and supported work for review.",
        "Operations Agent prepares tasks and supported work for review.",
    ),
    (
        "work",
        38.20,
        "Work and Revenue tracks qualified opportunities that need owner input.",
        "Work and Revenue tracks qualified opportunities that need owner input.",
    ),
    (
        "studio",
        45.60,
        "Creative Studio plans scripts, storyboards, and walking commercials.",
        "Creative Studio plans scripts, storyboards, and walking commercials.",
    ),
    (
        "close",
        53.20,
        "Explore AMICOR at getamicor.com.",
        "Explore AH-mih-kor at get AH-mih-kor dot com.",
    ),
]


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def run(command: list[str], timeout: int = 180) -> None:
    subprocess.run(command, check=True, timeout=timeout)


def asset_root() -> Path:
    for candidate in SOURCE_CANDIDATES:
        if (
            candidate
            and (candidate / "recovered" / "motion-raw.mp4").is_file()
            and (candidate / "screens").is_dir()
        ):
            return candidate
    raise SystemExit("recovered Crystal motion and product screens are missing")


async def synthesize(text: str, dest: Path) -> None:
    import edge_tts

    dest.parent.mkdir(parents=True, exist_ok=True)
    communicate = edge_tts.Communicate(text, "en-US-JennyNeural", rate="-4%")
    await communicate.save(str(dest))


def to_wav(src: Path, dest: Path) -> None:
    run(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(src),
            "-ac",
            "1",
            "-ar",
            "48000",
            str(dest),
        ]
    )


def prepare_pass_root(root: Path, source: Path, lines: list[tuple[str, float, str, str]], *, close: bool) -> Path:
    saved_mattes = None
    if (root / "mattes").is_dir():
        saved_mattes = WORK / f"{root.name}-mattes"
        if saved_mattes.exists():
            shutil.rmtree(saved_mattes)
        shutil.copytree(root / "mattes", saved_mattes)
    if root.exists():
        shutil.rmtree(root)
    root.mkdir(parents=True)
    if saved_mattes is not None:
        shutil.copytree(saved_mattes, root / "mattes")
    (root / "recovered").mkdir()
    shutil.copy2(source / "recovered" / "motion-raw.mp4", root / "recovered" / "motion-raw.mp4")
    shutil.copytree(source / "screens", root / "screens")
    voice = root / "voice-v5"
    voice.mkdir()
    order_lines = []
    for name, start, text, spoken in lines:
        mp3 = WORK / f"{name}.mp3"
        wav = voice / f"{name}.wav"
        asyncio.run(synthesize(spoken, mp3))
        to_wav(mp3, wav)
        order_lines.append({"name": name, "start": start, "text": text, "spoken": spoken})
    order = root / "order.json"
    order.write_text(
        json.dumps(
            {
                "products": ["personal", "business", "growth", "operations", "work", "studio"],
                "lines": order_lines,
                "close": close,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    return order


def compose_pass(root: Path, order: Path, work: Path) -> Path:
    env = os.environ.copy()
    env["CRYSTAL30_ROOT"] = str(root)
    env["CRYSTAL30_ORDER_PATH"] = str(order)
    env["CRYSTAL30_WORK"] = str(work)
    env["CRYSTAL30_VOICE"] = str(root / "voice-v5")
    env["CRYSTAL_EXPECTED_FRAMES"] = "721"
    env["CRYSTAL_OUTPUT_NAME"] = "pass-silent-unused.mp4"
    subprocess.run(["python3", str(COMPOSE), "--skip-final"], check=True, env=env, timeout=2400)
    silent = work / "composited-silent.mp4"
    if not silent.is_file():
        raise SystemExit(f"compose did not write {silent}")
    return silent


def build_narration(dest: Path) -> None:
    # One continuous 60-second bed so captions and speech stay on the same clock.
    inputs = []
    filters = []
    for index, (name, start, _text, _spoken) in enumerate(LINES):
        wav = WORK / "voice60" / f"{name}.wav"
        inputs.extend(["-i", str(wav)])
        delay_ms = int(round(start * 1000))
        filters.append(f"[{index}]adelay={delay_ms}|{delay_ms}[a{index}]")
    mix = "".join(f"[a{index}]" for index in range(len(LINES)))
    filters.append(f"{mix}amix=inputs={len(LINES)}:normalize=0,apad=whole_dur=60,atrim=0:60[out]")
    run(
        [
            "ffmpeg",
            "-y",
            *inputs,
            "-filter_complex",
            ";".join(filters),
            "-map",
            "[out]",
            "-ac",
            "1",
            "-ar",
            "48000",
            str(dest),
        ]
    )


def main() -> None:
    started = time.perf_counter()
    if sha256(APPROVED_30S) != APPROVED_30S_SHA:
        raise SystemExit("approved 30-second master hash changed; refusing to continue")
    source = asset_root()
    OUT.mkdir(parents=True, exist_ok=True)
    WORK.mkdir(parents=True, exist_ok=True)
    (WORK / "voice60").mkdir(parents=True, exist_ok=True)

    first = [row for row in LINES if row[1] < 30]
    second = [(name, round(start - 30.0, 2), text, spoken) for name, start, text, spoken in LINES if start >= 30]

    pass1 = WORK / "pass1"
    pass2 = WORK / "pass2"
    order1 = prepare_pass_root(pass1, source, first, close=False)
    order2 = prepare_pass_root(pass2, source, second, close=True)
    for name, _start, _text, spoken in LINES:
        mp3 = WORK / f"{name}-full.mp3"
        wav = WORK / "voice60" / f"{name}.wav"
        asyncio.run(synthesize(spoken, mp3))
        to_wav(mp3, wav)

    silent1 = compose_pass(pass1, order1, WORK / "compose1")
    if (pass1 / "mattes").is_dir():
        if (pass2 / "mattes").exists():
            shutil.rmtree(pass2 / "mattes")
        shutil.copytree(pass1 / "mattes", pass2 / "mattes")
        motion = pass2 / "recovered" / "motion-raw.mp4"
        (pass2 / "mattes" / "VERSION").write_text(
            f"shoes-v2:{motion.stat().st_size}:{int(motion.stat().st_mtime)}\n",
            encoding="utf-8",
        )
    silent2 = compose_pass(pass2, order2, WORK / "compose2")
    concat_list = WORK / "concat.txt"
    concat_list.write_text(f"file '{silent1}'\nfile '{silent2}'\n", encoding="utf-8")
    silent60 = WORK / "composited-60s-silent.mp4"
    run(
        [
            "ffmpeg",
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(concat_list),
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-r",
            "24",
            "-an",
            str(silent60),
        ],
        timeout=180,
    )
    narration = OUT / "narration-60s.wav"
    build_narration(narration)
    final = OUT / "crystal-product-commercial-60s.mp4"
    run(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(silent60),
            "-i",
            str(narration),
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-crf",
            "18",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-shortest",
            "-movflags",
            "+faststart",
            "-t",
            "60",
            str(final),
        ]
    )
    probe = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(final)],
        text=True,
    ).strip()
    summary = {
        "output": str(final),
        "duration_seconds": float(probe),
        "sha256": sha256(final),
        "source_motion_sha256": sha256(source / "recovered" / "motion-raw.mp4"),
        "approved_30s_sha256": APPROVED_30S_SHA,
        "paid_generation": False,
        "footage_note": "Only one recovered 30-second Crystal platform take exists. The 60-second cut uses that take twice.",
        "lip_sync": "pending-local-wav2lip",
        "lines": [{"name": n, "start": s, "text": t, "spoken": sp} for n, s, t, sp in LINES],
        "elapsed_seconds": round(time.perf_counter() - started, 2),
        "products": ["personal", "business", "growth", "operations", "work", "studio"],
    }
    (OUT / "compose-summary-60s.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
