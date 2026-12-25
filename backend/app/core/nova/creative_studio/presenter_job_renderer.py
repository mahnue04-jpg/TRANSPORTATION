"""Local 10-second presenter renderer for Creative Studio jobs.

Uses authorized presenter footage, a generated bright office plate, local
narration, and the official AMICOR close. Paid Kling, D-ID, and fal stay off.
Photoreal lip-sync runs only when a commercially cleared engine is installed.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import subprocess
import time
import wave
from pathlib import Path
from typing import Any, Callable

from PIL import Image, ImageDraw, ImageFilter, ImageFont

FPS = 24
WIDTH = 720
HEIGHT = 1280
DURATION_SECONDS = 10.0
FRAME_COUNT = int(round(DURATION_SECONDS * FPS))
WALK_SECONDS = 4.0
FACE_START_SECONDS = 23.4
CLOSE_START_SECONDS = 8.2
CRYSTAL_MOTION_SHA256 = "130d0eaad23bcc81df51a3ac6c7566825bfb2152185e79a5a2ac681c40b876e5"
VOICE_MAP = {
    "coral": "en-US-JennyNeural",
    "nova": "en-US-AriaNeural",
    "shimmer": "en-US-MichelleNeural",
}
ProgressFn = Callable[[float, str], None]
CancelFn = Callable[[], bool]


class PresenterRenderError(RuntimeError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def repo_root() -> Path:
    return Path(__file__).resolve().parents[5]


def crystal_motion_path() -> Path:
    configured = str(os.getenv("CRYSTAL_MOTION_RAW") or "").strip()
    if configured:
        return Path(configured)
    return repo_root() / "commercial" / "crystal-assets" / "recovered" / "motion-raw.mp4"


def official_logo_path() -> Path:
    root = repo_root()
    for candidate in (
        root / "assets" / "branding" / "amicor-official-source.png",
        root / "backend" / "static" / "branding" / "amicor-official-source.png",
        root / "assets" / "branding" / "amicor-logo-primary.png",
    ):
        if candidate.is_file():
            return candidate
    raise PresenterRenderError("LOGO_MISSING", "Official AMICOR logo file is not available.")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def lipsync_engine_status() -> dict[str, Any]:
    """Report whether a commercially cleared local lip-sync engine can run."""
    wav2lip = Path(os.getenv("CRYSTAL_WAV2LIP_CHECKPOINT") or "/tmp/wav2lip/Wav2Lip/checkpoints/wav2lip_gan.pth")
    musetalk_root = str(os.getenv("AMICOR_MUSETALK_ROOT") or "").strip()
    musetalk = Path(musetalk_root) if musetalk_root else None
    cleared = str(os.getenv("CRYSTAL_LIPSYNC_COMMERCIAL_CLEARED") or "").strip() == "1"
    wav2lip_cleared = str(os.getenv("CRYSTAL_WAV2LIP_COMMERCIAL_CLEARED") or "").strip() == "1"
    blockers = [
        "Open Wav2Lip weights are not commercially licensed",
        "No commercially cleared photoreal lip-sync engine is installed on this host",
    ]
    if wav2lip.is_file() and not wav2lip_cleared:
        blockers.append("Wav2Lip checkpoint is present but remains commercially uncleared")
    if musetalk is not None and musetalk.is_dir() and not cleared:
        blockers.append("MuseTalk files are present but commercial clearance is not recorded")
    return {
        "available": False,
        "cleared": False,
        "wav2lip_checkpoint_present": wav2lip.is_file(),
        "blockers": blockers,
        "resolution": (
            "Install a commercially cleared local lip-sync engine and set "
            "CRYSTAL_LIPSYNC_COMMERCIAL_CLEARED=1. Do not use open Wav2Lip for commercial output. "
            "Paid Kling, D-ID, and fal stay off."
        ),
    }


def _font(size: int) -> ImageFont.ImageFont:
    for path in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    ):
        if Path(path).is_file():
            return ImageFont.truetype(path, size=size)
    return ImageFont.load_default()


def build_bright_office_plate(path: Path) -> Path:
    """Create a bright modern executive office plate. This is a generated set, not a photograph."""
    image = Image.new("RGB", (WIDTH, HEIGHT), (236, 242, 248))
    draw = ImageDraw.Draw(image)
    for y in range(HEIGHT):
        mix = y / float(HEIGHT)
        color = (
            int(214 + 30 * (1 - mix)),
            int(228 + 18 * (1 - mix)),
            int(240 + 10 * (1 - mix)),
        )
        draw.line((0, y, WIDTH, y), fill=color)
    draw.rectangle((0, 860, WIDTH, HEIGHT), fill=(214, 196, 168))
    draw.polygon([(0, 860), (WIDTH, 860), (WIDTH, 910), (0, 930)], fill=(196, 176, 148))
    draw.rectangle((48, 120, 330, 520), fill=(186, 214, 232), outline=(248, 252, 255), width=10)
    draw.rectangle((390, 120, 672, 520), fill=(176, 208, 230), outline=(248, 252, 255), width=10)
    draw.rectangle((70, 150, 308, 300), fill=(232, 244, 252))
    draw.rectangle((412, 150, 650, 300), fill=(228, 242, 250))
    draw.rectangle((40, 700, 250, 860), fill=(168, 132, 96))
    draw.rectangle((470, 700, 680, 860), fill=(168, 132, 96))
    draw.ellipse((300, 980, 430, 1040), fill=(190, 174, 150))
    image = image.filter(ImageFilter.SMOOTH)
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path)
    return path


def _logo_rgba() -> Image.Image:
    logo = Image.open(official_logo_path()).convert("RGBA")
    pixels = logo.load()
    width, height = logo.size
    for y in range(height):
        for x in range(width):
            r, g, b, a = pixels[x, y]
            if r < 18 and g < 18 and b < 18:
                pixels[x, y] = (r, g, b, 0)
    logo.thumbnail((420, 90), Image.Resampling.LANCZOS)
    return logo


def probe_footage_duration(path: Path) -> float:
    raw = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", str(path)],
        text=True,
    )
    duration = float((json.loads(raw).get("format") or {}).get("duration") or 0)
    if duration <= 0:
        raise PresenterRenderError("FOOTAGE_INVALID", "Presenter footage duration could not be read.")
    return duration


def primary_video_stream_index(path: Path) -> int:
    """Return the presenter video stream, skipping cover art when it is stored first."""
    raw = subprocess.check_output(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "stream=index,codec_type,nb_frames,width,height:stream_disposition=attached_pic",
            "-of",
            "json",
            str(path),
        ],
        text=True,
    )
    candidates: list[tuple[int, int]] = []
    for stream in json.loads(raw).get("streams") or []:
        if stream.get("codec_type") != "video":
            continue
        disposition = stream.get("disposition") or {}
        if disposition.get("attached_pic") in (1, "1", True):
            continue
        area = int(stream.get("width") or 0) * int(stream.get("height") or 0)
        candidates.append((area, int(stream["index"])))
    if not candidates:
        raise PresenterRenderError("FOOTAGE_INVALID", "Presenter footage has no usable video stream.")
    if len(candidates) == 1:
        return candidates[0][1]
    # Reported nb_frames is often missing, so measure each remaining stream before choosing.
    scored: list[tuple[int, int, int]] = []
    for area, index in candidates:
        count = _measure_stream_frames(path, index)
        if count is None:
            # An unreadable track cannot be the presenter. A decodable track with no count stays unsafe to skip.
            if _stream_decodes(path, index):
                raise PresenterRenderError(
                    "FOOTAGE_INVALID",
                    "Presenter footage frame counts could not be read.",
                )
            continue
        scored.append((count, area, index))
    if not scored:
        raise PresenterRenderError("FOOTAGE_INVALID", "Presenter footage frame counts could not be read.")
    scored.sort(reverse=True)
    return scored[0][2]


def _measure_stream_frames(path: Path, stream_index: int) -> int | None:
    counted = _probe_stream_count(path, stream_index, "-count_frames", "stream=nb_read_frames")
    if counted is not None:
        return counted
    return _probe_stream_count(path, stream_index, "-count_packets", "stream=nb_read_packets")


def _probe_stream_count(path: Path, stream_index: int, count_flag: str, entry: str) -> int | None:
    try:
        raw = subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-select_streams",
                str(stream_index),
                count_flag,
                "-show_entries",
                entry,
                "-of",
                "csv=p=0",
                str(path),
            ],
            text=True,
            stderr=subprocess.DEVNULL,
        )
    except (subprocess.CalledProcessError, OSError):
        return None
    try:
        return int((raw.strip().splitlines() or [""])[0])
    except ValueError:
        return None


def _stream_decodes(path: Path, stream_index: int) -> bool:
    result = subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-i",
            str(path),
            "-map",
            f"0:{stream_index}",
            "-frames:v",
            "1",
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
        text=True,
    )
    return result.returncode == 0


def probe_frame_timestamps(path: Path) -> list[float]:
    """Return presenter frame times relative to the first frame. Do not use r_frame_rate."""
    stream_index = primary_video_stream_index(path)
    raw = subprocess.check_output(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            str(stream_index),
            "-show_entries",
            "frame=best_effort_timestamp_time",
            "-of",
            "csv=p=0",
            str(path),
        ],
        text=True,
    )
    stamps: list[float] = []
    for line in raw.splitlines():
        value = line.strip().rstrip(",")
        if not value or value.upper() == "N/A":
            continue
        stamps.append(float(value))
    if not stamps:
        raise PresenterRenderError("FOOTAGE_INVALID", "Presenter footage frame times could not be read.")
    origin = stamps[0]
    return [stamp - origin for stamp in stamps]


def nearest_frame_index(timestamps: list[float], stamp: float) -> int:
    if not timestamps:
        raise PresenterRenderError("FOOTAGE_INVALID", "Presenter footage frame times could not be read.")
    best = 0
    best_delta = abs(timestamps[0] - stamp)
    for index, moment in enumerate(timestamps[1:], start=1):
        delta = abs(moment - stamp)
        if delta < best_delta:
            best = index
            best_delta = delta
    return best


def _source_time(frame_index: int, footage_duration: float, *, crystal_timeline: bool) -> float:
    moment = frame_index / float(FPS)
    last = max(0.0, footage_duration - (1.0 / FPS))
    if crystal_timeline:
        stamp = moment if moment < WALK_SECONDS else FACE_START_SECONDS + (moment - WALK_SECONDS)
        return min(stamp, last)
    if footage_duration < 2.0:
        raise PresenterRenderError("FOOTAGE_TOO_SHORT", "Presenter footage must be at least 2 seconds.")
    walk_span = min(WALK_SECONDS, max(0.5, footage_duration * 0.4))
    if moment < WALK_SECONDS:
        return min((moment / WALK_SECONDS) * walk_span, last)
    face_start = min(max(walk_span, footage_duration - (DURATION_SECONDS - WALK_SECONDS)), last)
    face_span = max(0.1, last - face_start)
    face_moment = moment - WALK_SECONDS
    face_window = DURATION_SECONDS - WALK_SECONDS
    return min(face_start + (face_moment / face_window) * face_span, last)


def _extract_source_frames(
    footage: Path,
    dest_dir: Path,
    *,
    progress: ProgressFn | None = None,
    cancelled: CancelFn | None = None,
) -> list[Path]:
    dest_dir.mkdir(parents=True, exist_ok=True)
    footage_duration = probe_footage_duration(footage)
    crystal_timeline = sha256_file(footage) == CRYSTAL_MOTION_SHA256
    if cancelled and cancelled():
        raise PresenterRenderError("CANCELLED", "Presenter job was cancelled.")
    if progress:
        progress(0.12, "Reading presenter frame times.")
    timestamps = probe_frame_timestamps(footage)
    needed: list[int] = []
    for index in range(FRAME_COUNT):
        stamp = _source_time(index, footage_duration, crystal_timeline=crystal_timeline)
        needed.append(nearest_frame_index(timestamps, stamp))
    unique = sorted(set(needed))
    if progress:
        progress(0.12, "Decoding the presenter frames this job uses.")
    decoded_dir = dest_dir / "decoded"
    decoded_dir.mkdir(parents=True, exist_ok=True)
    select = "+".join(f"eq(n\\,{frame_index})" for frame_index in unique)
    stream_index = primary_video_stream_index(footage)
    log_path = decoded_dir / "ffmpeg-select.log"
    process: subprocess.Popen[bytes] | None = None
    try:
        with log_path.open("wb") as log_handle:
            process = subprocess.Popen(
                [
                    "ffmpeg",
                    "-y",
                    "-i",
                    str(footage),
                    "-map",
                    f"0:{stream_index}",
                    "-vf",
                    f"select='{select}'",
                    "-vsync",
                    "0",
                    str(decoded_dir / "sel-%04d.png"),
                ],
                stdout=subprocess.DEVNULL,
                stderr=log_handle,
            )
            while process.poll() is None:
                if cancelled and cancelled():
                    raise PresenterRenderError("CANCELLED", "Presenter job was cancelled.")
                time.sleep(0.2)
    finally:
        if process is not None and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
    if process is None or process.returncode != 0:
        detail = log_path.read_text(encoding="utf-8", errors="replace")[-400:]
        raise PresenterRenderError("FOOTAGE_INVALID", f"Presenter footage frames could not be decoded. {detail}".strip())
    decoded = sorted(decoded_dir.glob("sel-*.png"), key=lambda path: int(path.stem.split("-")[1]))
    if len(decoded) != len(unique):
        raise PresenterRenderError("FOOTAGE_INVALID", "Presenter footage frames could not be decoded.")
    by_source = dict(zip(unique, decoded))
    return [by_source[frame_index] for frame_index in needed]


def _key_presenter(frame_path: Path, session: Any) -> Image.Image:
    from rembg import remove

    with Image.open(frame_path) as source:
        keyed = remove(source.convert("RGBA"), session=session)
    return keyed.convert("RGBA")


def _paste_presenter(office: Image.Image, presenter: Image.Image) -> Image.Image:
    canvas = office.copy()
    fitted = presenter.copy()
    fitted.thumbnail((WIDTH, HEIGHT), Image.Resampling.LANCZOS)
    x = (WIDTH - fitted.size[0]) // 2
    y = HEIGHT - fitted.size[1]
    canvas.paste(fitted, (x, y), fitted)
    return canvas


def _draw_close(frame: Image.Image, logo: Image.Image) -> Image.Image:
    canvas = frame.convert("RGBA")
    overlay = Image.new("RGBA", canvas.size, (255, 255, 255, 0))
    draw = ImageDraw.Draw(overlay)
    draw.rectangle((24, 20, WIDTH - 24, 176), fill=(248, 250, 252, 235))
    canvas = Image.alpha_composite(canvas, overlay)
    canvas.paste(logo, ((WIDTH - logo.size[0]) // 2, 32), logo)
    draw = ImageDraw.Draw(canvas)
    text = "getamicor.com"
    font = _font(30)
    bbox = draw.textbbox((0, 0), text, font=font)
    text_w = bbox[2] - bbox[0]
    draw.text(((WIDTH - text_w) // 2, 32 + logo.size[1] + 8), text, fill=(16, 42, 74, 255), font=font)
    return canvas.convert("RGB")


def _wav_duration(path: Path) -> float:
    with wave.open(str(path), "rb") as handle:
        return handle.getnframes() / float(handle.getframerate())


def tts_pronunciation_script(script: str) -> str:
    """Spell AMICOR for JennyNeural so the brand is spoken, not read as letters."""
    from app.core.nova.creative_studio.walking_presenter import canonical_spoken_script

    spoken = canonical_spoken_script(script)
    spoken = spoken.replace("get AH-mih-kor dot com", "get Ahmih Kor dot com")
    return spoken.replace("AH-mih-kor", "Ahmih Kor")


def synthesize_narration(script: str, voice: str, dest: Path) -> dict[str, Any]:
    from app.core.nova.creative_studio.walking_presenter import canonical_spoken_script

    spoken = canonical_spoken_script(script)
    tts_script = tts_pronunciation_script(script)
    dest.parent.mkdir(parents=True, exist_ok=True)
    mp3 = dest.with_suffix(".mp3")
    edge_voice = VOICE_MAP.get(voice, VOICE_MAP["coral"])
    rate = "+0%"
    try:
        import edge_tts
    except ImportError as exc:
        raise PresenterRenderError("NARRATION_ENGINE_MISSING", "edge-tts is not installed for local narration.") from exc

    async def _save() -> None:
        communicate = edge_tts.Communicate(tts_script, edge_voice, rate=rate)
        await communicate.save(str(mp3))

    try:
        asyncio.run(_save())
        subprocess.run(
            ["ffmpeg", "-y", "-i", str(mp3), "-ac", "1", "-ar", "48000", str(dest)],
            check=True,
            capture_output=True,
        )
    except Exception as exc:  # noqa: BLE001
        raise PresenterRenderError("NARRATION_FAILED", f"Local narration failed: {exc}") from exc
    duration = _wav_duration(dest)
    if duration > 8.0:
        raise PresenterRenderError(
            "NARRATION_TOO_LONG",
            "Narration is longer than the 10-second presenter job can hold without cutting the spoken script.",
        )
    return {
        "spoken": spoken,
        "tts_script": tts_script,
        "voice": edge_voice,
        "rate": rate,
        "duration_seconds": duration,
        "engine": "edge-tts",
        "path": str(dest),
    }


def _mix_timeline(narration: Path, dest: Path) -> None:
    delay_ms = 400
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(narration),
            "-af",
            f"adelay={delay_ms}|{delay_ms},apad=whole_dur={DURATION_SECONDS}",
            "-t",
            str(DURATION_SECONDS),
            "-ac",
            "1",
            "-ar",
            "48000",
            str(dest),
        ],
        check=True,
        capture_output=True,
    )


def _encode(frames_dir: Path, audio: Path, dest: Path) -> None:
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-framerate",
            str(FPS),
            "-i",
            str(frames_dir / "out-%04d.png"),
            "-i",
            str(audio),
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-shortest",
            "-movflags",
            "+faststart",
            str(dest),
        ],
        check=True,
        capture_output=True,
    )


def probe_mp4(path: Path) -> dict[str, Any]:
    raw = subprocess.check_output(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration:stream=codec_type,codec_name,width,height",
            "-of",
            "json",
            str(path),
        ],
        text=True,
    )
    payload = json.loads(raw)
    streams = payload.get("streams") or []
    video = next((row for row in streams if row.get("codec_type") == "video"), None)
    audio = next((row for row in streams if row.get("codec_type") == "audio"), None)
    if not video or video.get("codec_name") != "h264" or not audio or audio.get("codec_name") != "aac":
        raise PresenterRenderError("OUTPUT_INVALID", "Rendered file is not H.264/AAC.")
    duration = float((payload.get("format") or {}).get("duration") or 0)
    if abs(duration - DURATION_SECONDS) > 0.4:
        raise PresenterRenderError("OUTPUT_DURATION", f"Rendered duration {duration:.3f}s is outside the 10-second band.")
    return {
        "duration_seconds": duration,
        "width": video.get("width"),
        "height": video.get("height"),
        "video_codec": "h264",
        "audio_codec": "aac",
    }


def render_presenter_job(
    *,
    footage_path: Path,
    script: str,
    voice: str,
    job_dir: Path,
    progress: ProgressFn | None = None,
    cancelled: CancelFn | None = None,
) -> dict[str, Any]:
    started = time.perf_counter()
    timings: dict[str, float] = {}

    def mark(name: str, previous: float) -> float:
        now = time.perf_counter()
        timings[name] = round(now - previous, 3)
        return now

    def report(pct: float, message: str) -> None:
        if cancelled and cancelled():
            raise PresenterRenderError("CANCELLED", "Presenter job was cancelled.")
        if progress:
            progress(pct, message)

    if not footage_path.is_file():
        raise PresenterRenderError("FOOTAGE_MISSING", "Authorized presenter footage file is missing.")
    job_dir.mkdir(parents=True, exist_ok=True)
    report(0.04, "Checking that the narration fits the 10-second job.")
    narration = job_dir / "narration.wav"
    lap = time.perf_counter()
    voice_meta = synthesize_narration(script, voice, narration)
    lap = mark("narration", lap)

    report(0.08, "Preparing the bright executive office and presenter footage.")
    office_path = build_bright_office_plate(job_dir / "office-plate.png")
    office = Image.open(office_path).convert("RGB")
    logo = _logo_rgba()
    lap = time.perf_counter()

    report(0.12, "Extracting walking and facing presenter frames.")
    source_frames = _extract_source_frames(footage_path, job_dir / "source", progress=progress, cancelled=cancelled)
    lap = mark("extract", lap)

    try:
        from rembg import new_session
    except ImportError as exc:
        raise PresenterRenderError("KEYER_MISSING", "rembg is required to place the presenter in the office.") from exc
    session = new_session("u2net_human_seg")
    out_dir = job_dir / "frames"
    out_dir.mkdir(parents=True, exist_ok=True)
    last_facing: Image.Image | None = None
    for index, source in enumerate(source_frames):
        report(0.15 + 0.55 * (index / FRAME_COUNT), f"Compositing presenter frame {index + 1} of {FRAME_COUNT}.")
        keyed = _key_presenter(source, session)
        composed = _paste_presenter(office, keyed)
        moment = index / float(FPS)
        if moment >= WALK_SECONDS:
            last_facing = composed
        if moment >= CLOSE_START_SECONDS:
            composed = _draw_close(last_facing or composed, logo)
        composed.save(out_dir / f"out-{index:04d}.png")
    lap = mark("composite", lap)

    report(0.74, "Mixing the narration into the 10-second timeline.")
    mixed = job_dir / "mix.wav"
    _mix_timeline(narration, mixed)
    lap = mark("mix", lap)

    lipsync = lipsync_engine_status()
    report(0.84, "Lip-sync engine check complete.")
    commercial = job_dir / "presenter-10s.mp4"
    report(0.88, "Encoding the job MP4.")
    _encode(out_dir, mixed, commercial)
    validation = probe_mp4(commercial)
    mark("encode", lap)
    digest = sha256_file(commercial)
    summary = {
        "commercial": str(commercial),
        "sha256": digest,
        "duration_seconds": validation["duration_seconds"],
        "validation": validation,
        "narration": voice_meta,
        "lip_sync": False,
        "lip_sync_engine": lipsync,
        "genuine_motion": True,
        "preview_only": True,
        "paid_provider_charges": False,
        "crystal_footage_used": sha256_file(footage_path) == CRYSTAL_MOTION_SHA256,
        "environment": "bright_executive_office",
        "environment_plate": "generated_bright_office_not_a_photograph",
        "logo": str(official_logo_path()),
        "close_url": "getamicor.com",
        "timings": timings,
        "elapsed_seconds": round(time.perf_counter() - started, 3),
        "public_release_approved": False,
    }
    (job_dir / "presenter-summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    report(1.0, "Presenter job render finished.")
    return summary
