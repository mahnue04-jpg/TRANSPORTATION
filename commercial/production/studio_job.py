"""General Creative Studio production job.

This path selects registered presenters, voices, environments, and products.
It does not load Crystal footage, Wav2Lip, or the Crystal demo filenames.
"""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import subprocess
import time
import wave
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Iterator

from PIL import Image, ImageDraw, ImageFont

from commercial.production.compose import encode_commercial, mix_narration
from commercial.production.engine import ProductionError, split_script, write_tone_wav
from commercial.production.narration import NarrationError, apply_pronunciation, synthesize_line
from commercial.production.registry import (
    RegistryError,
    asset_blockers,
    cache_root,
    load_asset,
)
from commercial.production.stage import PresenterVideo, font

ALLOWED_DURATIONS = {15, 30, 60}
LINE_LIMITS = {15: 4, 30: 8, 60: 12}
Synthesizer = Callable[..., dict]


def plan_duration(duration_seconds: object, *, test_fixture: bool) -> int | float:
    try:
        duration = float(duration_seconds)
    except (TypeError, ValueError) as exc:
        raise ProductionError("duration must be 15, 30, or 60 seconds") from exc
    if duration in ALLOWED_DURATIONS:
        return int(duration)
    if test_fixture and 1.0 <= duration <= 4.0:
        return duration
    raise ProductionError("duration must be 15, 30, or 60 seconds")


def validate_studio_job(payload: dict[str, Any]) -> dict[str, Any]:
    if payload.get("paid_generation") is True:
        raise ProductionError("paid generation stays owner-gated and off")
    tenant_id = str(payload.get("tenant_id") or "").strip()
    project_id = str(payload.get("project_id") or "").strip()
    if not tenant_id or not project_id:
        raise ProductionError("tenant and project are required")
    presenter_id = str(payload.get("presenter_id") or "").strip()
    voice_id = str(payload.get("voice_id") or "").strip()
    environment_id = str(payload.get("environment_id") or "").strip()
    products = payload.get("product_ids") or payload.get("products") or []
    if not presenter_id or not voice_id or not environment_id:
        raise ProductionError("presenter, voice, and environment are required")
    if not isinstance(products, list) or not products:
        raise ProductionError("select at least one product asset")
    script = str(payload.get("script") or "").strip()
    if not script:
        raise ProductionError("approved script is required")
    if "crystal" in presenter_id.lower() or presenter_id.lower() in {"crystal", "crystal-demo"}:
        raise ProductionError("Crystal is a demo adapter and is not a general presenter")
    records = {
        "presenter": load_asset(tenant_id, "presenter", presenter_id),
        "voice": load_asset(tenant_id, "voice", voice_id),
        "environment": load_asset(tenant_id, "environment", environment_id),
        "products": [load_asset(tenant_id, "product", str(item)) for item in products],
    }
    test_fixture = all(
        record.get("rights") == "test-fixture"
        for record in [records["presenter"], records["voice"], records["environment"], *records["products"]]
    )
    duration = plan_duration(payload.get("duration_seconds", 30), test_fixture=test_fixture)
    limit = LINE_LIMITS.get(int(duration), 4 if duration <= 4 else 8)
    lines = split_script(script, max_lines=limit)
    if len(lines) > limit:
        raise ProductionError(f"{duration:g}-second production supports at most {limit} script lines")
    pronunciations = payload.get("pronunciations") if isinstance(payload.get("pronunciations"), dict) else {}
    from commercial.production.studio_capability import plan_scenes

    return {
        "job_kind": "studio_production",
        "tenant_id": tenant_id,
        "project_id": project_id,
        "duration_seconds": duration,
        "presenter_id": presenter_id,
        "voice_id": voice_id,
        "environment_id": environment_id,
        "product_ids": [str(item) for item in products],
        "script": script,
        "lines": lines,
        "pronunciations": {str(key): str(value) for key, value in pronunciations.items()},
        "speech_rate": str(payload.get("speech_rate") or "natural"),
        "paid_generation": False,
        "test_fixture": test_fixture,
        "fps": int(payload.get("fps") or (8 if test_fixture else 24)),
        "size": tuple(payload.get("size") or ((360, 640) if test_fixture else (720, 1280))),
        "records": records,
        "scenes": plan_scenes(lines, float(duration)),
    }


def studio_job_blockers(payload: dict[str, Any]) -> list[str]:
    try:
        spec = validate_studio_job(payload)
    except (ProductionError, RegistryError) as exc:
        return [str(exc)]
    allow_test = bool(spec["test_fixture"])
    blockers: list[str] = []
    for record in [spec["records"]["presenter"], spec["records"]["voice"], spec["records"]["environment"], *spec["records"]["products"]]:
        blockers.extend(asset_blockers(record, allow_test_fixture=allow_test))
    from commercial.production.studio_capability import capability_report

    blockers.extend(capability_report(spec)["blockers"])
    return blockers


def _cache_key(spec: dict[str, Any]) -> str:
    material = {
        "tenant_id": spec["tenant_id"],
        "duration_seconds": spec["duration_seconds"],
        "script": spec["script"],
        "pronunciations": spec["pronunciations"],
        "speech_rate": spec["speech_rate"],
        "fps": spec["fps"],
        "size": list(spec["size"]),
        "assets": {
            "presenter": spec["records"]["presenter"]["sha256"],
            "voice": spec["records"]["voice"]["sha256"],
            "voice_config": str(spec["records"]["voice"].get("config_sha256") or "") or _voice_config_hash(spec["records"]["voice"]),
            "environment": spec["records"]["environment"]["sha256"],
            "products": [item["sha256"] for item in spec["records"]["products"]],
        },
    }
    encoded = json.dumps(material, sort_keys=True).encode()
    return hashlib.sha256(encoded).hexdigest()


def _tone_voice(text: str, dest: Path, **_kwargs: Any) -> dict[str, Any]:
    write_tone_wav(dest, 0.45)
    return {"duration_seconds": 0.45, "spoken": text}


def _voice_config_hash(record: dict[str, Any]) -> str:
    voice_path = Path(record["path"])
    for config in (voice_path.with_suffix(".onnx.json"), voice_path.with_name(voice_path.name + ".json")):
        if config.is_file():
            return hashlib.sha256(config.read_bytes()).hexdigest()
    return ""


def _synthesize_registered_voice(spec: dict[str, Any], spoken: str, dest: Path) -> dict[str, Any]:
    import subprocess

    from commercial.production.narration import length_scale, normalize_rate, piper_command, piper_version, wav_duration
    from commercial.production.tools import ensure_tool_path

    voice_path = Path(spec["records"]["voice"]["path"])
    if voice_path.suffix.lower() != ".onnx":
        raise ProductionError("registered voice media must be a Piper .onnx model or a test-fixture tone")
    config = voice_path.with_suffix(".onnx.json")
    if not config.is_file():
        config = voice_path.with_name(voice_path.name + ".json")
    if not config.is_file():
        raise ProductionError("registered voice model is missing its config")
    command = piper_command()
    if command is None:
        raise ProductionError("Piper is not installed for the registered voice")
    if "1.9.2" not in piper_version():
        raise ProductionError("Installed Piper is not version 1.9.2")
    ensure_tool_path()
    dest.parent.mkdir(parents=True, exist_ok=True)
    raw = dest.with_suffix(".piper.wav")
    rate = normalize_rate(spec["speech_rate"])
    subprocess.run(
        [*command, "--model", str(voice_path), "--config", str(config), "--length-scale", str(length_scale(rate)), "--output_file", str(raw)],
        input=spoken,
        text=True,
        check=True,
        capture_output=True,
    )
    subprocess.run(["ffmpeg", "-y", "-i", str(raw), "-ac", "1", "-ar", "48000", str(dest)], check=True, capture_output=True)
    raw.unlink(missing_ok=True)
    return {"duration_seconds": wav_duration(dest), "spoken": spoken, "voice": spec["voice_id"]}


def _synthesize(spec: dict[str, Any], text: str, dest: Path, synthesizer: Synthesizer | None) -> dict[str, Any]:
    spoken = apply_pronunciation(text, spec["pronunciations"])
    if synthesizer is not None:
        produced = synthesizer(spoken, dest, voice=spec["voice_id"], speech_rate=spec["speech_rate"])
        produced["spoken"] = spoken
        return produced
    voice = spec["records"]["voice"]
    if voice.get("rights") == "test-fixture" and Path(voice["path"]).suffix.lower() == ".json":
        produced = _tone_voice(spoken, dest)
        produced["spoken"] = spoken
        return produced
    try:
        return _synthesize_registered_voice(spec, spoken, dest)
    except ProductionError:
        raise
    except Exception as exc:
        raise ProductionError(str(exc)) from exc


STILL_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp"}


def _presenter_frame(path: Path, moment: float, decoder: PresenterVideo | None) -> tuple[Image.Image, PresenterVideo | None]:
    if path.suffix.lower() in STILL_SUFFIXES:
        with Image.open(path) as image:
            return image.convert("RGBA"), decoder
    if decoder is None:
        decoder = PresenterVideo(path)
    return decoder.frame_at(moment), decoder


def render_studio_job(
    payload: dict[str, Any],
    job_dir: Path,
    *,
    synthesizer: Synthesizer | None = None,
) -> dict[str, Any]:
    started = time.perf_counter()
    timings: dict[str, float] = {}
    mark = started

    def lap(name: str) -> None:
        nonlocal mark
        now = time.perf_counter()
        timings[name] = round(now - mark, 3)
        mark = now

    blockers = studio_job_blockers(payload)
    if blockers:
        raise ProductionError("studio production is not ready: " + "; ".join(blockers))
    spec = validate_studio_job(payload)
    lap("validate")

    job_dir.mkdir(parents=True, exist_ok=True)
    cache_key = _cache_key(spec)
    cached = cache_root() / cache_key / "commercial.mp4"
    commercial = job_dir / "commercial.mp4"
    if _copy_valid_cache(cached, commercial, float(spec["duration_seconds"])):
        lap("cache_hit")
        summary = {
            "commercial": str(commercial),
            "sha256": hashlib.sha256(commercial.read_bytes()).hexdigest(),
            "cache_hit": True,
            "cache_key": cache_key,
            "timings": timings,
            "elapsed_seconds": round(time.perf_counter() - started, 3),
            "presenter_id": spec["presenter_id"],
            "voice_id": spec["voice_id"],
            "environment_id": spec["environment_id"],
            "product_ids": spec["product_ids"],
            "duration_seconds": spec["duration_seconds"],
            "crystal_footage_used": False,
            "wav2lip_used": False,
            "public_release_approved": False,
            "test_fixture": spec["test_fixture"],
            "preview_only": True,
            "genuine_motion": False,
            "lip_sync_used": False,
            "scenes": spec["scenes"],
            "validation": _probe(commercial, float(spec["duration_seconds"])),
        }
        (job_dir / "studio-summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
        return summary

    voice_dir = job_dir / "voice"
    voice_dir.mkdir(parents=True, exist_ok=True)
    lines = []
    cursor = 0.12
    for index, text in enumerate(spec["lines"]):
        name = f"line{index + 1}"
        wav = voice_dir / f"{name}.wav"
        produced = _synthesize(spec, text, wav, synthesizer)
        duration = float(produced.get("duration_seconds") or 0)
        if duration <= 0:
            with wave.open(str(wav), "rb") as handle:
                duration = handle.getnframes() / float(handle.getframerate())
        product = spec["records"]["products"][index % len(spec["records"]["products"])]
        lines.append(
            {
                "name": name,
                "text": text,
                "spoken": str(produced.get("spoken") or text),
                "start": round(cursor, 3),
                "duration": round(duration, 3),
                "product_path": product["path"],
                "product_id": product["id"],
            }
        )
        cursor += duration + 0.08
    if lines[-1]["start"] + lines[-1]["duration"] > float(spec["duration_seconds"]):
        raise ProductionError("narration does not fit in the commercial duration")
    lap("narration")

    mixed = job_dir / "narration-mix.wav"
    mix_narration(lines, voice_dir, mixed, float(spec["duration_seconds"]))
    lap("mix")

    width, height = spec["size"]
    with Image.open(spec["records"]["environment"]["path"]) as environment_source:
        environment = environment_source.convert("RGB").resize((width, height), Image.Resampling.LANCZOS)
    presenter_path = Path(spec["records"]["presenter"]["path"])
    still_presenter = None
    if presenter_path.suffix.lower() in STILL_SUFFIXES:
        with Image.open(presenter_path) as presenter_source:
            still_presenter = presenter_source.convert("RGBA")
            still_presenter.thumbnail((int(width * 0.42), int(height * 0.46)), Image.Resampling.LANCZOS)
    product_cache: dict[str, Image.Image] = {}
    decoder: PresenterVideo | None = None
    frame_count = max(1, int(round(float(spec["duration_seconds"]) * int(spec["fps"]))))
    caption_font = font(22)

    def product_image(path: str) -> Image.Image:
        cached = product_cache.get(path)
        if cached is None:
            with Image.open(path) as product_source:
                cached = product_source.convert("RGB")
                cached.thumbnail((int(width * 0.86), int(height * 0.28)), Image.Resampling.LANCZOS)
            product_cache[path] = cached
        return cached

    def frames():
        nonlocal decoder
        for index in range(frame_count):
            moment = index / float(spec["fps"])
            frame = environment.copy()
            active = lines[0]
            for line in lines:
                if line["start"] <= moment:
                    active = line
            product = product_image(active["product_path"])
            frame.paste(product, ((width - product.size[0]) // 2, int(height * 0.04)))
            if still_presenter is not None:
                presenter = still_presenter
            else:
                presenter, decoder = _presenter_frame(presenter_path, moment, decoder)
                presenter.thumbnail((int(width * 0.42), int(height * 0.46)), Image.Resampling.LANCZOS)
            frame.paste(presenter, ((width - presenter.size[0]) // 2, int(height * 0.42)), presenter if presenter.mode == "RGBA" else None)
            draw = ImageDraw.Draw(frame)
            draw.rectangle((16, height - 78, width - 16, height - 18), fill=(12, 18, 28))
            draw.text((28, height - 62), active["text"][:42], fill=(245, 248, 250), font=caption_font)
            yield frame

    try:
        encode_commercial(frames(), mixed, commercial, int(spec["fps"]), (width, height))
    finally:
        if decoder is not None:
            decoder.close()
    lap("compose_encode")
    timings["face_detection"] = 0.0
    timings["lip_sync"] = 0.0
    timings["motion"] = 0.0

    _publish_cache(commercial, cached)
    digest = hashlib.sha256(commercial.read_bytes()).hexdigest()
    summary = {
        "commercial": str(commercial),
        "sha256": digest,
        "cache_hit": False,
        "cache_key": cache_key,
        "timings": timings,
        "elapsed_seconds": round(time.perf_counter() - started, 3),
        "presenter_id": spec["presenter_id"],
        "voice_id": spec["voice_id"],
        "environment_id": spec["environment_id"],
        "product_ids": spec["product_ids"],
        "lines": [{key: line[key] for key in ("name", "text", "spoken", "start", "duration", "product_id")} for line in lines],
        "duration_seconds": spec["duration_seconds"],
        "crystal_footage_used": False,
        "wav2lip_used": False,
        "public_release_approved": False,
        "test_fixture": spec["test_fixture"],
        "preview_only": True,
        "genuine_motion": False,
        "lip_sync_used": False,
        "scenes": spec["scenes"],
        "capability": {
            "face_detection": "not run",
            "motion": "still preview" if still_presenter is not None else "presenter video frames",
            "lip_sync": "not run; cleared lip-sync renderer is not installed",
        },
        "validation": _probe(commercial, float(spec["duration_seconds"])),
    }
    (job_dir / "studio-summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return summary


def _lock_cache_file(handle) -> None:
    if os.name == "nt":
        import msvcrt

        handle.seek(0)
        if handle.read(1) == "":
            handle.write("0")
            handle.flush()
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
        return
    import fcntl

    fcntl.flock(handle.fileno(), fcntl.LOCK_EX)


def _unlock_cache_file(handle) -> None:
    if os.name == "nt":
        import msvcrt

        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        return
    import fcntl

    fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


@contextmanager
def _cache_lock(cached: Path) -> Iterator[None]:
    cached.parent.mkdir(parents=True, exist_ok=True)
    lock_path = cached.with_name("commercial.lock")
    with lock_path.open("a+") as handle:
        _lock_cache_file(handle)
        try:
            yield
        finally:
            _unlock_cache_file(handle)


def _publish_cache(source: Path, cached: Path) -> None:
    with _cache_lock(cached):
        token = f"{os.getpid()}.{secrets.token_hex(8)}"
        partial = cached.with_name(f".{cached.name}.{token}.partial")
        data = source.read_bytes()
        partial.write_bytes(data)
        partial.replace(cached)
        sidecar = cached.with_name("commercial.sha256")
        hash_partial = sidecar.with_name(f".{sidecar.name}.{token}.partial")
        hash_partial.write_text(hashlib.sha256(data).hexdigest() + "\n", encoding="utf-8")
        hash_partial.replace(sidecar)


def _copy_valid_cache(cached: Path, commercial: Path, expected_duration: float) -> bool:
    with _cache_lock(cached):
        sidecar = cached.with_name("commercial.sha256")
        if not cached.is_file() or not sidecar.is_file():
            return False
        data = cached.read_bytes()
        expected_hash = sidecar.read_text(encoding="utf-8").strip()
        if not expected_hash or hashlib.sha256(data).hexdigest() != expected_hash:
            return False
        commercial.write_bytes(data)
    try:
        _probe(commercial, expected_duration)
    except Exception:
        commercial.unlink(missing_ok=True)
        return False
    return True


def _probe(path: Path, expected_duration: float | None = None) -> dict[str, Any]:
    probe = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type,codec_name", "-of", "json", str(path)],
        text=True,
    )
    payload = json.loads(probe)
    streams = payload.get("streams") or []
    video = next((stream for stream in streams if stream.get("codec_type") == "video"), None)
    audio = next((stream for stream in streams if stream.get("codec_type") == "audio"), None)
    if not video or video.get("codec_name") != "h264" or not audio or audio.get("codec_name") != "aac":
        raise ProductionError("studio commercial is not H.264/AAC")
    duration = float((payload.get("format") or {}).get("duration") or 0)
    if expected_duration is not None and abs(duration - float(expected_duration)) > 0.35:
        raise ProductionError("studio commercial duration does not match the job")
    decoded = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(path), "-f", "null", "-"],
        check=False,
        capture_output=True,
        text=True,
    )
    if decoded.returncode != 0 or decoded.stderr.strip():
        raise ProductionError("studio commercial did not decode cleanly")
    return {
        "duration_seconds": duration,
        "video_codec": "h264",
        "audio_codec": "aac",
    }
