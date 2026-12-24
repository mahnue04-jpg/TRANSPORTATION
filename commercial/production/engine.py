"""Render a 30-second commercial from script, voice, presenter, and product assets."""

from __future__ import annotations

import hashlib
import json
import re
import wave
from pathlib import Path
from typing import Callable

from commercial.production.assets import PRODUCT_ORDER, PRODUCTS, verify_product_assets
from commercial.production.compose import (
    FPS,
    HEIGHT,
    WIDTH,
    build_timelines,
    encode_commercial,
    mix_narration,
    render_frame,
    validate_commercial,
)
from commercial.production.narration import NarrationError, apply_pronunciation, synthesize_line, wav_duration
from commercial.production.presenter import PRESENTER_ID
from commercial.production.readiness import production_blockers

PRODUCT_PATTERNS = (
    ("work", re.compile(r"work\s*(?:&|and)\s*revenue", re.I)),
    ("personal", re.compile(r"voiceledger pro personal", re.I)),
    ("business", re.compile(r"voiceledger pro business", re.I)),
    ("growth", re.compile(r"growth agent", re.I)),
    ("operations", re.compile(r"operations agent", re.I)),
    ("studio", re.compile(r"creative studio", re.I)),
)
DEFAULT_SCRIPT = "\n".join(
    [
        "Meet AMICOR.",
        "VoiceLedger Pro Personal tracks income, expenses, and mileage.",
        "VoiceLedger Pro Business manages company finances and tax reserves.",
        "Growth Agent plans your marketing.",
        "Operations Agent prepares tasks for your review.",
        "Work & Revenue tracks business opportunities.",
        "Creative Studio plans your productions.",
        "Explore AMICOR at getamicor.com.",
    ]
)

Synthesizer = Callable[..., dict]


class ProductionError(RuntimeError):
    pass


def line_limit(duration_seconds: float) -> int:
    seconds = int(round(float(duration_seconds)))
    if seconds == 15:
        return 4
    if seconds == 60:
        return 12
    return 8


def _pack_sentences(sentences: list[str], limit: int) -> list[str]:
    """Keep every sentence. Pack overflow into the caption line budget."""
    if len(sentences) <= limit:
        return sentences
    packed: list[str] = []
    count = len(sentences)
    for index in range(limit):
        start = round(index * count / limit)
        end = round((index + 1) * count / limit)
        text = " ".join(sentences[start:end]).strip()
        if text:
            packed.append(text)
    return packed or sentences[:limit]


def split_script(script: str, *, duration_seconds: float = 30.0) -> list[str]:
    explicit = [part.strip() for part in str(script or "").replace("\r", "\n").split("\n") if part.strip()]
    limit = line_limit(duration_seconds)
    if len(explicit) > 1:
        if len(explicit) > limit:
            raise ProductionError(f"{int(duration_seconds)}-second production supports at most {limit} script lines")
        return explicit
    lines = [part.strip() for part in re.split(r"(?<=[.!?])\s+", str(script or "").strip()) if part.strip()]
    if not lines:
        raise ProductionError("approved script is required")
    return _pack_sentences(lines, limit)


def product_for_line(text: str, index: int, products: list[str] | None = None) -> str:
    selected = list(products or PRODUCT_ORDER)
    for name, pattern in PRODUCT_PATTERNS:
        if name in selected and pattern.search(text):
            return name
    return selected[min(index, len(selected) - 1)]


def _safe_dir(path: Path) -> Path:
    resolved = path.resolve()
    if ".." in path.parts:
        raise ProductionError("job directory is not allowed")
    resolved.mkdir(parents=True, exist_ok=True)
    return resolved


def render_production(
    *,
    job_dir: Path,
    script: str,
    voice: str = "female",
    speech_rate: str = "natural",
    presenter: str = "realistic-human",
    style: str = "realistic_human",
    products: list[str] | None = None,
    pronunciations: dict[str, str] | None = None,
    cta_url: str = "https://getamicor.com",
    duration_seconds: float = 30.0,
    fps: int = FPS,
    size: tuple[int, int] = (WIDTH, HEIGHT),
    synthesizer: Synthesizer | None = None,
    require_ready: bool = True,
    background: str = "studio",
    background_image: Path | None = None,
    product_image: Path | None = None,
    presenter_image: Path | None = None,
) -> dict:
    from commercial.production.presenter_rights import cleared_presenter_blockers
    from commercial.production.styles import STYLES, StyleError, normalize_style, style_for_presenter

    try:
        if presenter and presenter not in {"realistic-human", "realistic_human"}:
            selected_style = style_for_presenter(presenter)
        else:
            selected_style = normalize_style(style)
    except StyleError as exc:
        raise ProductionError(str(exc)) from exc
    rights_blockers = cleared_presenter_blockers(selected_style)
    if rights_blockers:
        raise ProductionError("; ".join(rights_blockers))
    drawn = {
        "internal_avery": {PRESENTER_ID, "original-avery", "avery", "internal-avery", ""},
        "internal_jordan": {"original-jordan", "jordan", "internal-jordan"},
    }
    if selected_style in drawn and presenter not in drawn[selected_style]:
        raise ProductionError("internal preview presenter does not match the selected style")
    if background not in {"studio", "office", "daylight"}:
        raise ProductionError("background must be studio, office, or daylight")
    if float(duration_seconds) not in {15.0, 30.0, 60.0} and require_ready:
        raise ProductionError("commercial duration must be 15, 30, or 60 seconds")
    if cta_url != "https://getamicor.com":
        raise ProductionError("CTA must be https://getamicor.com")
    selected = list(products or PRODUCT_ORDER)
    if not selected or any(name not in PRODUCT_ORDER for name in selected):
        raise ProductionError("production requires at least one known AMICOR product")
    asset_blockers = verify_product_assets()
    if asset_blockers:
        raise ProductionError("; ".join(asset_blockers))
    if require_ready:
        blockers = production_blockers()
        if blockers:
            raise ProductionError("production is not ready: " + "; ".join(blockers))

    import time

    started = time.perf_counter()
    root = _safe_dir(job_dir)
    voice_dir = root / "voice"
    voice_dir.mkdir(parents=True, exist_ok=True)
    synth = synthesizer or synthesize_line
    texts = split_script(script, duration_seconds=duration_seconds)
    narration_started = time.perf_counter()
    chosen_rate = speech_rate
    gap = 0.12
    lines, last_end = _synthesize_lines(
        texts,
        voice_dir,
        synth,
        voice=voice,
        speech_rate=chosen_rate,
        pronunciations=pronunciations,
        selected=selected,
        gap=gap,
    )
    if last_end > duration_seconds:
        # Keep every spoken word. Tighten pauses, then speed up within the natural range.
        gap = 0.04
        lines, last_end = _reschedule_lines(lines, gap=gap)
    if last_end > duration_seconds:
        from commercial.production.narration import normalize_rate

        current = normalize_rate(speech_rate)
        for faster in (8, 12, 20):
            if faster <= current:
                continue
            chosen_rate = f"+{faster}%"
            lines, last_end = _synthesize_lines(
                texts,
                voice_dir,
                synth,
                voice=voice,
                speech_rate=chosen_rate,
                pronunciations=pronunciations,
                selected=selected,
                gap=gap,
            )
            if last_end <= duration_seconds:
                break
        if last_end > duration_seconds:
            raise ProductionError(
                f"narration is {last_end:.1f}s and does not fit in the {int(duration_seconds)}-second commercial"
            )
    narration_seconds = round(time.perf_counter() - narration_started, 3)

    timelines = build_timelines(lines)
    frame_count = max(1, int(round(duration_seconds * fps)))
    mixed = root / "narration-mix.wav"
    mix_narration(lines, voice_dir, mixed, duration_seconds)
    commercial = root / f"amicor-commercial-{int(duration_seconds)}s.mp4"
    drawn_presenter = "original-jordan" if selected_style == "internal_jordan" else PRESENTER_ID
    compose_started = time.perf_counter()
    shown: list[str] = []

    def frames():
        for index in range(frame_count):
            moment = index / float(fps)
            from commercial.production.compose import product_for_moment

            product = product_for_moment(lines, moment, selected, duration_seconds)
            if product not in shown:
                shown.append(product)
            yield render_frame(
                lines,
                timelines,
                moment,
                duration_seconds,
                size,
                style=selected_style,
                presenter_id=drawn_presenter,
                background=background,
                products=selected,
                background_image=background_image,
                product_image=product_image,
                presenter_image=presenter_image,
            )

    from commercial.production.stage import close_presenter_videos

    try:
        encode_commercial(frames(), mixed, commercial, fps, size)
    finally:
        close_presenter_videos()
    validation = validate_commercial(
        commercial,
        duration=duration_seconds,
        products=shown,
        required_products=selected,
    )
    compose_seconds = round(time.perf_counter() - compose_started, 3)
    digest = hashlib.sha256(commercial.read_bytes()).hexdigest()
    summary = {
        "commercial": str(commercial),
        "sha256": digest,
        "presenter": STYLES[selected_style]["presenter"],
        "style": selected_style,
        "public_release_approved": False,
        "voice": voice,
        "speech_rate": chosen_rate,
        "cta_url": cta_url,
        "clickable_cta": True,
        "lines": lines,
        "products_seen": shown,
        "product_titles": [PRODUCTS[name]["title"] for name in selected],
        "validation": validation,
        "crystal_footage_used": False,
        "wav2lip_used": False,
        "edge_tts_used": False,
        "background": background,
        "customer_background": bool(background_image),
        "customer_product_image": bool(product_image),
        "customer_presenter_image": bool(presenter_image),
        "duration_seconds": duration_seconds,
        "stage_seconds": {
            "narration": narration_seconds,
            "compose_and_encode": compose_seconds,
            "total": round(time.perf_counter() - started, 3),
        },
    }
    (root / "production-summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return summary


def _synthesize_lines(
    texts: list[str],
    voice_dir: Path,
    synth: Synthesizer,
    *,
    voice: str,
    speech_rate: str,
    pronunciations: dict[str, str] | None,
    selected: list[str],
    gap: float,
) -> tuple[list[dict], float]:
    lines = []
    cursor = 0.16
    for index, text in enumerate(texts):
        name = f"line{index + 1}"
        wav = voice_dir / f"{name}.wav"
        try:
            produced = synth(
                text,
                wav,
                voice=voice,
                speech_rate=speech_rate,
                pronunciations=pronunciations,
            )
        except NarrationError as exc:
            raise ProductionError(str(exc)) from exc
        duration = float(produced.get("duration_seconds") or wav_duration(wav))
        spoken = str(produced.get("spoken") or apply_pronunciation(text, pronunciations))
        lines.append(
            {
                "name": name,
                "text": text,
                "spoken": spoken,
                "start": round(cursor, 3),
                "duration": round(duration, 3),
                "product": product_for_line(text, index, selected),
            }
        )
        cursor += duration + gap
    last_end = float(lines[-1]["start"]) + float(lines[-1]["duration"])
    return lines, last_end


def _reschedule_lines(lines: list[dict], *, gap: float) -> tuple[list[dict], float]:
    cursor = 0.16
    rescheduled = []
    for line in lines:
        updated = dict(line)
        updated["start"] = round(cursor, 3)
        rescheduled.append(updated)
        cursor += float(line["duration"]) + gap
    last_end = float(rescheduled[-1]["start"]) + float(rescheduled[-1]["duration"])
    return rescheduled, last_end


def write_tone_wav(path: Path, seconds: float, sample_rate: int = 48000) -> None:
    """Test helper. Not a narration engine."""
    import math
    import struct

    path.parent.mkdir(parents=True, exist_ok=True)
    frames = int(seconds * sample_rate)
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(sample_rate)
        payload = bytearray()
        for index in range(frames):
            sample = int(4000 * math.sin(2 * math.pi * 220 * index / sample_rate))
            payload.extend(struct.pack("<h", sample))
        handle.writeframes(payload)
