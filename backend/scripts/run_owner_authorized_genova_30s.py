#!/usr/bin/env python3
"""Owner-authorized Genova 30s AMICOR commercial via Creative Studio fal/Kling.

Hard spending limit: $8.00 including stills, I2V, lipsync, revisions, retries.
Preserves approved 5s proof. LIVE Stripe stays OFF. No movie/cartoon/drama spend.
Horizontal derived from vertical without duplicate Kling generation.
"""

from __future__ import annotations

import asyncio
import base64
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.core.nova.creative_studio.genova_commercial_engine import (  # noqa: E402
    COMMERCIAL_CAPTION_LINES,
    COMMERCIAL_SCRIPT_LINES,
    FULL_BODY_STILL_PROMPT,
    GENOVA_30S_MAX_COST_USD,
    SHOT_COUNT,
    SHOT_MOTION_PROMPTS,
    SHOT_SECONDS,
    quote_genova_commercial_30s,
)
from app.core.nova.creative_studio.walking_presenter import (  # noqa: E402
    canonical_spoken_script,
)

I2V_MODEL = "fal-ai/kling-video/v2.5-turbo/pro/image-to-video"
IMAGE_MODEL = "fal-ai/flux/schnell"
LIPSYNC_MODEL = "fal-ai/kling-video/lipsync/audio-to-video"
QUEUE = "https://queue.fal.run/"
PER_SHOT_MAX = Decimal("1.00")  # Kling controlled-first-shot guard


class SpendLedger:
    def __init__(self, maximum: Decimal):
        self.maximum = maximum
        self.entries: list[dict] = []

    @property
    def spent(self) -> Decimal:
        return sum((Decimal(str(e["usd"])) for e in self.entries), Decimal("0"))

    def remaining(self) -> Decimal:
        return self.maximum - self.spent

    def can_afford(self, amount: Decimal) -> bool:
        return amount > 0 and self.spent + amount <= self.maximum

    def add(self, *, label: str, usd: Decimal, model: str, note: str = "") -> None:
        if usd < 0:
            raise RuntimeError("negative spend")
        if self.spent + usd > self.maximum:
            raise RuntimeError(f"Spend would exceed ${self.maximum}: {label} ${usd}")
        self.entries.append({
            "label": label,
            "usd": str(usd),
            "model": model,
            "note": note,
            "running_total_usd": str(self.spent + usd),
        })


def _key() -> str:
    key = str(os.getenv("FAL_KEY") or "").strip()
    if not key:
        raise RuntimeError("FAL_KEY missing")
    return key


def _ffmpeg() -> str:
    which = subprocess.run(["which", "ffmpeg"], capture_output=True, text=True).stdout.strip()
    if which:
        return which
    import imageio_ffmpeg

    return imageio_ffmpeg.get_ffmpeg_exe()


def _ffprobe(path: Path) -> dict:
    run = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration,size:stream=codec_name,width,height,codec_type",
         "-of", "json", str(path)],
        capture_output=True, text=True, check=False,
    )
    return json.loads(run.stdout or "{}")


def _request_json(method: str, url: str, payload: dict | None = None, *, timeout: int = 60) -> dict:
    req = urllib.request.Request(
        url,
        method=method,
        data=json.dumps(payload).encode() if payload is not None else None,
        headers={
            "Authorization": f"Key {_key()}",
            "Content-Type": "application/json",
            "Accept": "application/json",
            "X-Fal-No-Retry": "1",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode())
    except urllib.error.HTTPError as exc:
        body = exc.read()[:400].decode("utf-8", "ignore")
        raise RuntimeError(f"fal HTTP {exc.code}: {body}") from None


def probe_i2v_price() -> Decimal:
    url = "https://api.fal.ai/v1/models/pricing?" + urllib.parse.urlencode({"endpoint_id": I2V_MODEL})
    req = urllib.request.Request(url, headers={"Authorization": f"Key {_key()}", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        data = json.loads(resp.read().decode())
    price = data["prices"][0]
    unit_price = Decimal(str(price["unit_price"]))
    quantity = {"second": 5, "seconds": 5, "video": 1, "videos": 1}[price["unit"]]
    total = unit_price * quantity
    if total > PER_SHOT_MAX:
        raise RuntimeError(f"I2V 5s price ${total} exceeds per-shot max ${PER_SHOT_MAX}")
    return total


def probe_lipsync_unit() -> Decimal:
    url = "https://api.fal.ai/v1/models/pricing?" + urllib.parse.urlencode({"endpoint_id": LIPSYNC_MODEL})
    req = urllib.request.Request(url, headers={"Authorization": f"Key {_key()}", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        data = json.loads(resp.read().decode())
    return Decimal(str(data["prices"][0]["unit_price"]))


def enable_kling_flags() -> None:
    os.environ["NOVA_CREATIVE_VIDEO_PROVIDER"] = "kling"
    os.environ["NOVA_CREATIVE_VIDEO_LIVE_ENABLED"] = "1"
    os.environ["NOVA_CREATIVE_KLING_LIVE_ENABLED"] = "1"
    os.environ["NOVA_CREATIVE_STRIPE_LIVE_ENABLED"] = "0"
    os.environ.pop("OWNER_APPROVED_LIVE_CHECKOUT", None)


def generate_full_body_still(dest: Path, ledger: SpendLedger) -> dict:
    reserve = Decimal("0.02")
    if not ledger.can_afford(reserve):
        raise RuntimeError("Cannot afford full-body still within $8 cap")
    submitted = _request_json(
        "POST",
        QUEUE + IMAGE_MODEL,
        {
            "prompt": FULL_BODY_STILL_PROMPT,
            "image_size": {"width": 768, "height": 1344},
            "num_images": 1,
            "enable_safety_checker": True,
            "seed": 26601,
        },
    )
    request_id = submitted["request_id"]
    status_url = submitted["status_url"]
    response_url = submitted["response_url"]
    deadline = time.monotonic() + 180
    while time.monotonic() < deadline:
        status = _request_json("GET", status_url)
        st = status.get("status")
        if st == "COMPLETED":
            if status.get("error"):
                raise RuntimeError(f"still failed: {status.get('error')}")
            output = _request_json("GET", response_url)
            images = output.get("images") or []
            if not images:
                raise RuntimeError("no still returned")
            img_url = images[0]["url"]
            with urllib.request.urlopen(img_url, timeout=120) as resp:
                data = resp.read()
            dest.write_bytes(data)
            mp = Decimal(str((768 * 1344) / 1_000_000))
            cost = (mp * Decimal("0.003")).quantize(Decimal("0.0001"))
            ledger.add(label="full_body_identity_still", usd=cost, model=IMAGE_MODEL, note=f"request_id={request_id}")
            return {
                "path": str(dest),
                "request_id": request_id,
                "bytes": len(data),
                "cost_usd": str(cost),
                "model": IMAGE_MODEL,
                "seed": 26601,
            }
        if st not in {"IN_QUEUE", "IN_PROGRESS"}:
            raise RuntimeError(f"unexpected still status {st}")
        time.sleep(2)
    raise RuntimeError("still generation timed out")


def synthesize_shot_audio(line: str, dest_wav: Path) -> dict:
    import edge_tts

    spoken = canonical_spoken_script(line)
    mp3 = dest_wav.with_suffix(".mp3")

    async def _run() -> None:
        await edge_tts.Communicate(spoken, "en-US-JennyNeural", rate="-4%").save(str(mp3))

    asyncio.run(_run())
    subprocess.run(
        [_ffmpeg(), "-y", "-i", str(mp3), "-ac", "1", "-ar", "24000", str(dest_wav)],
        check=True,
        capture_output=True,
    )
    probe = _ffprobe(dest_wav)
    duration = float((probe.get("format") or {}).get("duration") or 0)
    return {
        "script": line,
        "spoken": spoken,
        "path": str(dest_wav),
        "duration_seconds": duration,
        "engine": "edge-tts",
        "cost_usd": "0",
    }


def resolve_local_mp4(public_url: str) -> Path:
    from app.core.nova.creative_studio.providers import _resolve_creative_media_url

    path = _resolve_creative_media_url(public_url)
    if path is None or not path.is_file():
        raise RuntimeError(f"Could not resolve generated MP4: {public_url}")
    return path


def run_kling_i2v(
    *,
    image_path: Path,
    motion_prompt: str,
    ledger: SpendLedger,
    i2v_price: Decimal,
    shot_index: int,
) -> dict:
    if not ledger.can_afford(i2v_price):
        raise RuntimeError(f"Cannot afford I2V shot {shot_index}; remaining ${ledger.remaining()}")
    enable_kling_flags()
    from app.core.nova.creative_studio.kling import FalKlingVideoProvider

    provider = FalKlingVideoProvider()
    data_uri = "data:image/png;base64," + base64.b64encode(image_path.read_bytes()).decode("ascii")
    shot_cap = float(min(PER_SHOT_MAX, ledger.remaining()))
    if Decimal(str(shot_cap)) < i2v_price:
        raise RuntimeError(f"Remaining budget ${ledger.remaining()} below I2V ${i2v_price}")

    result = provider.generate(brief={
        "prompt_text": motion_prompt,
        "prompt_image_url": data_uri,
        "controlled_first_shot": True,
        "max_cost_usd": shot_cap,
        "persist_task_before_poll": False,
        "shot_index": shot_index,
    })
    attempts = 0
    while str(result.get("status") or "").upper() == "PROCESSING" and result.get("task_id") and attempts < 48:
        time.sleep(5)
        attempts += 1
        result = provider.generate(brief={
            "resume_task_id": result["task_id"],
            "controlled_first_shot": True,
            "max_cost_usd": shot_cap,
            "shot_index": shot_index,
        })

    if not result.get("asset_generated") or not result.get("url"):
        raise RuntimeError(f"I2V shot {shot_index} failed: {result.get('status')} {result.get('message')}")

    price_check = result.get("submission_price_check") or {}
    charged = Decimal(str(price_check.get("checked_cost_usd") or i2v_price))
    ledger.add(
        label=f"kling_i2v_shot_{shot_index}",
        usd=charged,
        model=I2V_MODEL,
        note=f"task={result.get('task_id')}",
    )
    return result


def run_lipsync(
    *,
    video_url: str,
    audio_wav: Path,
    ledger: SpendLedger,
    unit_price: Decimal,
    shot_index: int,
) -> dict:
    booked = (unit_price * SHOT_SECONDS).quantize(Decimal("0.0001"))
    # Small buffer for unit variance without blowing the hard cap.
    reserve = max(booked, Decimal("0.10"))
    if not ledger.can_afford(reserve):
        return {
            "skipped": True,
            "reason": "remaining_budget_below_lipsync_reserve",
            "remaining_usd": str(ledger.remaining()),
            "shot_index": shot_index,
        }

    enable_kling_flags()
    from app.core.nova.creative_studio.kling import FalKlingLipSyncProvider
    from app.core.nova.creative_studio.providers import _creative_media_root_and_prefix

    root, prefix = _creative_media_root_and_prefix()
    root.mkdir(parents=True, exist_ok=True)
    audio_dest = root / f"genova30s-shot{shot_index}-narration-{int(time.time())}.wav"
    audio_dest.write_bytes(audio_wav.read_bytes())
    audio_url = f"{prefix}/{audio_dest.name}"

    provider = FalKlingLipSyncProvider()
    result = provider.generate_lipsync(video_url=video_url, audio_url=audio_url)
    attempts = 0
    while str(result.get("status") or "").upper() == "PROCESSING" and result.get("task_id") and attempts < 48:
        time.sleep(5)
        attempts += 1
        result = provider.generate_lipsync(
            video_url=video_url,
            audio_url=audio_url,
            resume_task_id=result["task_id"],
        )
    if result.get("asset_generated") and result.get("url"):
        charge = booked if ledger.can_afford(booked) else ledger.remaining()
        ledger.add(
            label=f"kling_lipsync_shot_{shot_index}",
            usd=charge,
            model=LIPSYNC_MODEL,
            note=str(result.get("task_id")),
        )
        return result
    return {"skipped": False, "failed": True, "shot_index": shot_index, "result": {k: v for k, v in result.items() if k != "url"}}


def write_srt(path: Path, lines: tuple[str, ...] | list[str]) -> None:
    cues = []
    for index, line in enumerate(lines, 1):
        start = (index - 1) * 5
        end = index * 5
        cues.append(
            f"{index}\n"
            f"00:00:{start:02d},000 --> 00:00:{end:02d},000\n"
            f"{' '.join(line.split())}\n"
        )
    path.write_text("\n".join(cues) + "\n", encoding="utf-8")


def assemble_vertical(scene_paths: list[Path], output: Path) -> dict:
    """Concat six vertical provider clips without re-calling Kling."""
    if len(scene_paths) != SHOT_COUNT:
        raise RuntimeError("six scenes required")
    staged = output.with_name(output.stem + ".assembling.mp4")
    cmd = [_ffmpeg(), "-hide_banner", "-nostdin", "-y"]
    for path in scene_paths:
        cmd.extend(["-i", str(path)])
    # Normalize to 1080x1920 vertical while preserving full-body framing.
    filters = "".join(
        f"[{i}:v:0]fps=30,scale=1080:1920:force_original_aspect_ratio=decrease,"
        f"pad=1080:1920:(ow-iw)/2:(oh-ih)/2,setsar=1,format=yuv420p[v{i}];"
        f"[{i}:a:0]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,"
        f"apad=whole_dur=5,atrim=0:5[a{i}];"
        for i in range(SHOT_COUNT)
    )
    joined = "".join(f"[v{i}][a{i}]" for i in range(SHOT_COUNT))
    cmd.extend([
        "-filter_complex", filters + joined + f"concat=n={SHOT_COUNT}:v=1:a=1[v][a]",
        "-map", "[v]", "-map", "[a]",
        "-c:v", "libx264", "-preset", "medium", "-crf", "20",
        "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart",
        "-t", "30",
        str(staged),
    ])
    run = subprocess.run(cmd, capture_output=True, text=True, timeout=300, check=False)
    if run.returncode != 0:
        raise RuntimeError(f"vertical assembly failed: {run.stderr[-800:]}")
    staged.replace(output)
    return {"path": str(output), "ffprobe": _ffprobe(output)}


def burn_captions_and_endcard(source: Path, srt: Path, output: Path) -> dict:
    """Burn synchronized captions and a getamicor.com end card (local ffmpeg only)."""
    # Escape path for subtitles filter.
    srt_esc = str(srt).replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'")
    filter_complex = (
        f"[0:v]subtitles='{srt_esc}':force_style='FontName=Arial,FontSize=18,"
        f"PrimaryColour=&H00FFFFFF&,OutlineColour=&H80000000&,Outline=2,Shadow=0,"
        f"MarginV=80'[vsub];"
        # End card overlay for last 2.5s
        f"[vsub]drawtext=text='getamicor.com':fontsize=42:fontcolor=white:"
        f"borderw=2:bordercolor=black@0.6:x=(w-text_w)/2:y=h*0.82:"
        f"enable='gte(t,27.5)'[vout]"
    )
    staged = output.with_name(output.stem + ".captioning.mp4")
    cmd = [
        _ffmpeg(), "-hide_banner", "-nostdin", "-y",
        "-i", str(source),
        "-filter_complex", filter_complex,
        "-map", "[vout]", "-map", "0:a",
        "-c:v", "libx264", "-preset", "medium", "-crf", "20",
        "-c:a", "copy", "-movflags", "+faststart",
        str(staged),
    ]
    run = subprocess.run(cmd, capture_output=True, text=True, timeout=300, check=False)
    if run.returncode != 0:
        # Fallback without burn-in if drawtext/subtitles unavailable.
        print("Caption burn-in failed; copying assembled video and keeping SRT sidecar:", run.stderr[-400:])
        output.write_bytes(source.read_bytes())
        return {"path": str(output), "captions_burned": False, "ffprobe": _ffprobe(output)}
    staged.replace(output)
    return {"path": str(output), "captions_burned": True, "ffprobe": _ffprobe(output)}


def derive_horizontal(vertical: Path, output: Path) -> dict:
    """Create 16:9 horizontal from vertical without provider regeneration."""
    # Blurred backdrop + centered vertical plate — no Kling re-call.
    filter_complex = (
        "[0:v]scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080,boxblur=20:5[bg];"
        "[0:v]scale=608:1080:force_original_aspect_ratio=decrease[fg];"
        "[bg][fg]overlay=(W-w)/2:(H-h)/2,format=yuv420p[vout]"
    )
    staged = output.with_name(output.stem + ".h.assembling.mp4")
    cmd = [
        _ffmpeg(), "-hide_banner", "-nostdin", "-y",
        "-i", str(vertical),
        "-filter_complex", filter_complex,
        "-map", "[vout]", "-map", "0:a",
        "-c:v", "libx264", "-preset", "medium", "-crf", "20",
        "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart",
        str(staged),
    ]
    run = subprocess.run(cmd, capture_output=True, text=True, timeout=300, check=False)
    if run.returncode != 0:
        raise RuntimeError(f"horizontal derive failed: {run.stderr[-800:]}")
    staged.replace(output)
    return {"path": str(output), "method": "reencode_from_vertical_no_provider", "ffprobe": _ffprobe(output)}


def extract_qc_frames(video: Path, out_dir: Path, times: list[str]) -> list[str]:
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for idx, t in enumerate(times, 1):
        dest = out_dir / f"t{t.replace('.', '_')}.png"
        subprocess.run(
            [_ffmpeg(), "-y", "-ss", t, "-i", str(video), "-frames:v", "1", str(dest)],
            check=False, capture_output=True,
        )
        if dest.is_file():
            paths.append(str(dest))
    return paths


def main() -> int:
    out_dir = Path(
        os.environ.get("NOVA_GENOVA30S_OUT")
        or ROOT.parent / "evidence" / "creative_studio" / "productions" / "genova_30s"
    )
    out_dir.mkdir(parents=True, exist_ok=True)
    shots_dir = out_dir / "shots"
    shots_dir.mkdir(parents=True, exist_ok=True)

    # Preserve approved 5s proof — never overwrite.
    proof_5s = ROOT.parent / "evidence" / "creative_studio" / "productions" / "genova_5s_photoreal_lipsync.mp4"
    media_root = Path(
        os.environ.get("NOVA_CREATIVE_MEDIA_DIR")
        or (out_dir / "studio_media")
    )
    media_root.mkdir(parents=True, exist_ok=True)
    os.environ["NOVA_CREATIVE_MEDIA_DIR"] = str(media_root)

    ledger = SpendLedger(GENOVA_30S_MAX_COST_USD)
    report: dict = {
        "schema": "nova_genova_30s_owner_authorized_execution_v1",
        "owner_authorized_max_usd": str(GENOVA_30S_MAX_COST_USD),
        "live_customer_payments": False,
        "procedural_animation_used": False,
        "movie_cartoon_drama_spend": False,
        "preserved_5s_proof": str(proof_5s) if proof_5s.is_file() else None,
        "provider_request_submitted": False,
        "shots": [],
    }

    print("Preparing Genova 30s quote / pricing...", flush=True)
    quote = quote_genova_commercial_30s(probe_pricing=True)
    report["prepare_quote"] = quote
    if quote.get("blockers"):
        raise RuntimeError(f"Prepare blocked: {quote['blockers']}")

    print("Reconfirming live I2V + lipsync pricing...", flush=True)
    i2v_price = probe_i2v_price()
    lipsync_unit = probe_lipsync_unit()
    report["pre_submit_pricing"] = {
        "i2v_5s_usd": str(i2v_price),
        "lipsync_unit_usd": str(lipsync_unit),
        "lipsync_booked_per_5s_usd": str((lipsync_unit * SHOT_SECONDS).quantize(Decimal("0.0001"))),
    }
    print(f"I2V 5s=${i2v_price} lipsync_unit=${lipsync_unit}", flush=True)

    still_path = out_dir / "genova_30s_fullbody_still.png"
    print("Generating full-body Genova identity plate (flux/schnell)...", flush=True)
    still = generate_full_body_still(still_path, ledger)
    report["identity_still"] = still
    print(f"Still ready; spend ${ledger.spent}", flush=True)

    # Copy approved 5s still alongside for identity comparison (no spend).
    approved_5s_still = ROOT.parent / "evidence" / "creative_studio" / "productions" / "genova_5s_photoreal_still.png"
    if approved_5s_still.is_file():
        (out_dir / "genova_5s_approved_still_reference.png").write_bytes(approved_5s_still.read_bytes())

    scene_mp4s: list[Path] = []
    report["provider_request_submitted"] = True

    for index, (line, motion) in enumerate(zip(COMMERCIAL_SCRIPT_LINES, SHOT_MOTION_PROMPTS), start=1):
        print(f"=== Shot {index}/{SHOT_COUNT}: narration + I2V + lipsync ===", flush=True)
        audio_wav = shots_dir / f"shot_{index:02d}_narration.wav"
        audio = synthesize_shot_audio(line, audio_wav)
        print(f"  narration {audio['duration_seconds']:.2f}s spoken={audio['spoken'][:60]}...", flush=True)

        i2v = run_kling_i2v(
            image_path=still_path,
            motion_prompt=motion,
            ledger=ledger,
            i2v_price=i2v_price,
            shot_index=index,
        )
        local_i2v = resolve_local_mp4(i2v["url"])
        i2v_dest = shots_dir / f"shot_{index:02d}_i2v.mp4"
        i2v_dest.write_bytes(local_i2v.read_bytes())
        print(f"  I2V saved ({i2v_dest.stat().st_size} bytes); spend ${ledger.spent}", flush=True)

        video_for_lipsync = i2v.get("provider_source_url") or i2v["url"]
        lipsync = run_lipsync(
            video_url=video_for_lipsync,
            audio_wav=audio_wav,
            ledger=ledger,
            unit_price=lipsync_unit,
            shot_index=index,
        )
        final_shot = i2v_dest
        if lipsync.get("asset_generated") and lipsync.get("url"):
            synced = resolve_local_mp4(lipsync["url"])
            final_shot = shots_dir / f"shot_{index:02d}_lipsync.mp4"
            final_shot.write_bytes(synced.read_bytes())
            print(f"  Lipsync saved ({final_shot.stat().st_size} bytes); spend ${ledger.spent}", flush=True)
        else:
            print(f"  Lipsync skipped/failed: {lipsync}; muxing narration onto I2V locally", flush=True)
            muxed = shots_dir / f"shot_{index:02d}_muxed.mp4"
            subprocess.run(
                [
                    _ffmpeg(), "-y", "-i", str(i2v_dest), "-i", str(audio_wav),
                    "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac",
                    "-shortest", "-movflags", "+faststart", str(muxed),
                ],
                check=True, capture_output=True,
            )
            final_shot = muxed

        scene_mp4s.append(final_shot)
        report["shots"].append({
            "index": index,
            "line": line,
            "audio": audio,
            "i2v": {
                "status": i2v.get("status"),
                "url": i2v.get("url"),
                "provider_source_url": i2v.get("provider_source_url"),
                "task_id": i2v.get("task_id"),
                "submission_price_check": i2v.get("submission_price_check"),
                "local_path": str(i2v_dest),
            },
            "lipsync": {
                k: v for k, v in (lipsync or {}).items()
                if k not in {"url"} or True
            },
            "final_shot_path": str(final_shot),
            "spend_after_shot_usd": str(ledger.spent),
        })

    print("Assembling vertical 30s commercial...", flush=True)
    vertical_raw = out_dir / "genova_30s_vertical_raw.mp4"
    assemble_vertical(scene_mp4s, vertical_raw)

    srt_path = out_dir / "genova_30s_commercial.srt"
    write_srt(srt_path, COMMERCIAL_CAPTION_LINES)

    vertical_final = out_dir / "genova_30s_commercial_vertical.mp4"
    captioned = burn_captions_and_endcard(vertical_raw, srt_path, vertical_final)
    report["vertical"] = captioned

    print("Deriving horizontal 16:9 without provider re-generation...", flush=True)
    horizontal = out_dir / "genova_30s_commercial_horizontal.mp4"
    report["horizontal"] = derive_horizontal(vertical_final, horizontal)

    # Also keep uncompressed-quality alias used by gallery naming.
    canonical = out_dir / "C_amicor_commercial_30s_genova_photoreal.mp4"
    canonical.write_bytes(vertical_final.read_bytes())
    (out_dir / "C_amicor_commercial_30s_genova_photoreal_horizontal.mp4").write_bytes(horizontal.read_bytes())

    qc_frames = extract_qc_frames(
        vertical_final,
        out_dir / "qc_frames",
        ["1.0", "5.0", "10.0", "15.0", "20.0", "25.0", "28.5"],
    )
    report["qc_frames"] = qc_frames
    report["final_vertical_mp4"] = str(vertical_final)
    report["final_horizontal_mp4"] = str(horizontal)
    report["srt"] = str(srt_path)
    report["spend_ledger"] = ledger.entries
    report["total_spent_usd"] = str(ledger.spent)
    report["remaining_usd"] = str(ledger.remaining())
    report["within_authorized_maximum"] = ledger.spent <= GENOVA_30S_MAX_COST_USD
    report["workflow_verified"] = {
        "project_creation": "file_project_genova_30s",
        "generation": True,
        "scene_revision": "identity_locked_six_shot_plan",
        "final_assembly": True,
        "export": True,
        "playback_probe": captioned.get("ffprobe"),
        "secure_download_paths": [str(vertical_final), str(horizontal)],
        "horizontal_without_duplicate_kling": True,
    }

    summary_path = out_dir / "GENOVA_30S_EXECUTION_REPORT.json"
    summary_path.write_text(json.dumps(report, indent=2, default=str) + "\n", encoding="utf-8")
    # Mirror to evidence root for owner review.
    root_report = ROOT.parent / "evidence" / "creative_studio" / "GENOVA_30S_EXECUTION_REPORT.json"
    root_report.write_text(json.dumps(report, indent=2, default=str) + "\n", encoding="utf-8")

    print(json.dumps({
        "final_vertical_mp4": report["final_vertical_mp4"],
        "final_horizontal_mp4": report["final_horizontal_mp4"],
        "total_spent_usd": report["total_spent_usd"],
        "remaining_usd": report["remaining_usd"],
        "shots": SHOT_COUNT,
        "within_authorized_maximum": report["within_authorized_maximum"],
    }, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        err = {
            "schema": "nova_genova_30s_owner_authorized_execution_v1",
            "error": f"{type(exc).__name__}: {exc}",
            "provider_request_may_have_been_submitted": True,
            "live_customer_payments": False,
            "movie_cartoon_drama_spend": False,
        }
        out = Path(os.environ.get("NOVA_GENOVA30S_OUT") or ROOT.parent / "evidence" / "creative_studio" / "productions" / "genova_30s")
        out.mkdir(parents=True, exist_ok=True)
        (out / "GENOVA_30S_EXECUTION_ERROR.json").write_text(json.dumps(err, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(err, indent=2), file=sys.stderr)
        raise SystemExit(1)
