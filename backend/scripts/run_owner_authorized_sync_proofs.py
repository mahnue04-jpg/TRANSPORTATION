#!/usr/bin/env python3
"""Owner-authorized Genova sync proofs A then B.

Hard combined spend cap: $0.60 including retries.
Uses approved Audition 1 voice settings: Jenny Neural +8%, AM ih core.
Does NOT enable LIVE Stripe. Does NOT run a full 30s commercial.

Provider constraint: Kling I2V duration enum is only 5 or 10.
10s alone is $0.70 and exceeds the $0.60 cap, so Test B uses 5s standing
natural I2V (closest feasible under remaining budget after Test A).
"""

from __future__ import annotations

import base64
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import wave
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parent
sys.path.insert(0, str(ROOT))

MAX_SPEND = Decimal("0.60")
LIPSYNC_MODEL = "fal-ai/kling-video/lipsync/audio-to-video"
I2V_MODEL = "fal-ai/kling-video/v2.5-turbo/pro/image-to-video"
QUEUE = "https://queue.fal.run/"

# Speech-length sync script sized for ≤5s video → one $0.014 lipsync unit.
# Captions retain AMICOR Nova and getamicor.com; spoken uses approved Ammicor TTS.
SYNC_SCRIPT = "Meet AMICOR Nova. Visit getamicor.com today."

STANDING_MOTION_PROMPT = (
    "Photorealistic young adult African-American woman in a navy professional suit "
    "stands in a modern executive office and speaks naturally to camera, subtle head "
    "nods and natural facial expression, shoulders and upper body only slight natural "
    "movement, no walking, consistent face hair and complexion, cinematic lighting, "
    "5 seconds, no text, no logos"
)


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
        self.entries.append(
            {
                "label": label,
                "usd": str(usd),
                "model": model,
                "note": note,
                "running_total_usd": str(self.spent + usd),
            }
        )


def _key() -> str:
    key = str(os.getenv("FAL_KEY") or "").strip()
    if not key:
        raise RuntimeError("FAL_KEY missing")
    return key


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
        body = exc.read()[:500].decode("utf-8", "ignore")
        raise RuntimeError(f"fal HTTP {exc.code}: {body}") from None


def probe_prices() -> dict:
    out = {}
    for model in (LIPSYNC_MODEL, I2V_MODEL):
        url = "https://api.fal.ai/v1/models/pricing?" + urllib.parse.urlencode({"endpoint_id": model})
        req = urllib.request.Request(url, headers={"Authorization": f"Key {_key()}", "Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode())
        price = data["prices"][0]
        out[model] = {
            "unit_price": Decimal(str(price["unit_price"])),
            "unit": price["unit"],
            "currency": price["currency"],
            "raw": price,
        }
    return out


def lipsync_cost_for_video_seconds(seconds: float, unit_price: Decimal) -> Decimal:
    """fal bills lipsync at $unit per 5s increment of input VIDEO duration."""
    import math

    increments = max(1, int(math.ceil(float(seconds) / 5.0)))
    return (unit_price * increments).quantize(Decimal("0.0001"))


def enable_kling_live() -> None:
    os.environ["NOVA_CREATIVE_VIDEO_PROVIDER"] = "kling"
    os.environ["NOVA_CREATIVE_VIDEO_LIVE_ENABLED"] = "1"
    os.environ["NOVA_CREATIVE_KLING_LIVE_ENABLED"] = "1"
    os.environ["NOVA_CREATIVE_STRIPE_LIVE_ENABLED"] = "0"
    os.environ["NOVA_OWNER_SYNC_PROOF_AUTHORIZED"] = "1"
    os.environ.pop("OWNER_APPROVED_LIVE_CHECKOUT", None)
    os.environ.pop("NOVA_CREATIVE_STRIPE_LIVE_OWNER_CONFIRM", None)


def approve_voice_lock() -> dict:
    from app.core.nova.creative_studio.brand_pronunciation import approve_variant
    from app.core.nova.creative_studio.voice_engine import (
        approve_voice_profile,
        recovered_default_profile,
        save_voice_profile,
    )

    approve_variant("am_ih_core", notes="Owner approved Audition 1 starting pronunciation")
    profile = recovered_default_profile()
    profile.profile_id = "owner_approved_jenny_plus8"
    profile.pronunciation_variant_id = "am_ih_core"
    profile.speaking_rate = "+8%"
    profile.notes = "Owner approved Audition 1 Jenny Neural +8%"
    save_voice_profile(profile)
    return approve_voice_profile(
        "owner_approved_jenny_plus8",
        notes="Locked for sync proofs A/B and future reusable productions",
    )


def synthesize_master_audio(out_dir: Path) -> dict:
    from app.core.nova.creative_studio.voice_engine import synthesize_preview

    # Match Audition 1: Jenny +8%, plain text (no SSML read-aloud), AM ih core
    result = synthesize_preview(
        text=SYNC_SCRIPT,
        voice_catalog_id="edge_jenny",
        speaking_rate="+8%",
        pitch="+0Hz",
        pronunciation_variant_id="am_ih_core",
        out_dir=out_dir,
        filename_stem="sync_proof_master_jenny_plus8",
        apply_brand_pronunciation=True,
        pause_ms_between_sentences=280,
        use_ssml_controls=False,
    )
    wav = Path(result["audio_path"])
    # Ensure ≤5MB for lipsync; convert/compress if needed
    if wav.stat().st_size > 4_500_000:
        mp3 = out_dir / "sync_proof_master_jenny_plus8.mp3"
        subprocess.run(
            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(wav), "-codec:a", "libmp3lame", "-qscale:a", "4", str(mp3)],
            check=True,
        )
        result["audio_path_mp3"] = str(mp3)
    with wave.open(str(wav), "rb") as wf:
        dur = wf.getnframes() / float(wf.getframerate() or 1)
    result["duration_seconds"] = round(dur, 3)
    result["display_script"] = SYNC_SCRIPT
    result["captions_preserve"] = ["AMICOR Nova", "getamicor.com"]
    return result


def write_srt(path: Path, script: str, duration: float) -> None:
    words = script.replace("—", "-").split()
    if not words:
        return
    per = duration / len(words)

    def ts(t: float) -> str:
        h = int(t // 3600)
        m = int((t % 3600) // 60)
        s = int(t % 60)
        ms = int(round((t - int(t)) * 1000))
        return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"

    # Two caption cues matching sentences
    sentences = [s.strip() for s in script.replace("—", "-").split(".") if s.strip()]
    lines = []
    t = 0.0
    for i, sent in enumerate(sentences, 1):
        wcount = max(1, len(sent.split()))
        end = min(duration, t + wcount * per)
        lines.append(f"{i}\n{ts(t)} --> {ts(end)}\n{sent.strip()}.\n")
        t = end
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def make_still_plate_video(still: Path, duration: float, dest: Path) -> Path:
    """Frozen Genova still matching speech length (2–10s Kling lipsync limit).

    Kling lipsync requires 720p/1080p with width/height in 720–1920. Use portrait 720x1280.
    """
    dur = max(2.0, min(10.0, float(duration)))
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-loop",
            "1",
            "-i",
            str(still),
            "-t",
            f"{dur:.3f}",
            "-r",
            "24",
            "-vf",
            "scale=720:1280:force_original_aspect_ratio=decrease,pad=720:1280:(ow-iw)/2:(oh-ih)/2",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            "-an",
            str(dest),
        ],
        check=True,
    )
    return dest


def fal_upload(path: Path) -> str:
    """Upload local media to fal storage; returns https URL (avoids data-URI 422s)."""
    import fal_client

    url = fal_client.upload_file(str(path))
    if not isinstance(url, str) or not url.startswith("https://"):
        raise RuntimeError(f"fal upload failed for {path}")
    return url


def poll_lipsync(video_url: str, audio_url: str) -> dict:
    from app.core.nova.creative_studio.kling import FalKlingLipSyncProvider

    provider = FalKlingLipSyncProvider()
    result = provider.generate_lipsync(video_url=video_url, audio_url=audio_url)
    attempts = 0
    while str(result.get("status") or "").upper() == "PROCESSING" and result.get("task_id") and attempts < 48:
        time.sleep(8)
        attempts += 1
        result = provider.generate_lipsync(
            video_url=video_url,
            audio_url=audio_url,
            resume_task_id=result["task_id"],
        )
    return result


def resolve_local_mp4(public_url: str) -> Path:
    from app.core.nova.creative_studio.providers import _resolve_creative_media_url

    path = _resolve_creative_media_url(public_url)
    if path is None or not path.is_file():
        # May already be a local path
        p = Path(str(public_url))
        if p.is_file():
            return p
        raise RuntimeError(f"Could not resolve generated MP4: {public_url}")
    return path


def stage_media(path: Path, stem: str) -> str:
    """Copy into creative media root; return studio-relative URL for data-URI resolution."""
    from app.core.nova.creative_studio.providers import _creative_media_root_and_prefix

    root, prefix = _creative_media_root_and_prefix()
    root.mkdir(parents=True, exist_ok=True)
    dest = root / f"{stem}-{int(time.time())}{path.suffix.lower()}"
    dest.write_bytes(path.read_bytes())
    return f"{prefix}/{dest.name}"


def run_test_a(*, still: Path, audio_wav: Path, audio_dur: float, ledger: SpendLedger, prices: dict, out_dir: Path) -> dict:
    lip_price = prices[LIPSYNC_MODEL]["unit_price"]
    plate_dur = min(5.0, max(2.0, audio_dur))
    expected = lipsync_cost_for_video_seconds(plate_dur, lip_price)
    if not ledger.can_afford(expected):
        raise RuntimeError(f"Cannot afford Test A lipsync ${expected}")

    plate = out_dir / "test_a_still_plate.mp4"
    make_still_plate_video(still, plate_dur, plate)

    # Trim/pad audio to plate duration so speech fills the clip (no silent mouth tail)
    audio_fit = out_dir / "test_a_audio_fit.wav"
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(audio_wav),
            "-t",
            f"{plate_dur:.3f}",
            "-ac",
            "1",
            "-ar",
            "24000",
            str(audio_fit),
        ],
        check=True,
    )

    print("Uploading Test A plate + audio to fal storage...")
    video_url = fal_upload(plate)
    audio_url = fal_upload(audio_fit)

    print(f"Submitting Test A lipsync (est ${expected})...")
    result = poll_lipsync(video_url, audio_url)
    if not result.get("asset_generated") or not result.get("url"):
        raise RuntimeError(f"Test A lipsync failed: {result.get('status')} {result.get('message')}")

    local = resolve_local_mp4(result["url"])
    dest = out_dir / "test_a_still_presenter_lipsync.mp4"
    dest.write_bytes(local.read_bytes())

    # Prefer provider CDN URL for chaining
    provider_url = result.get("provider_source_url") or result.get("url")
    ledger.add(label="test_a_still_lipsync", usd=expected, model=LIPSYNC_MODEL, note=str(result.get("task_id")))
    return {
        "status": "GENERATED",
        "local_path": str(dest),
        "provider_source_url": provider_url,
        "task_id": result.get("task_id"),
        "plate_duration_s": plate_dur,
        "estimated_usd": str(expected),
        "message": result.get("message"),
    }


def run_test_b(*, still: Path, audio_wav: Path, audio_dur: float, ledger: SpendLedger, prices: dict, out_dir: Path) -> dict:
    i2v_unit = prices[I2V_MODEL]["unit_price"]
    # Only duration 5 is affordable under remaining budget (10s = 10*0.07 = $0.70)
    i2v_seconds = 5
    i2v_cost = (i2v_unit * i2v_seconds).quantize(Decimal("0.0001"))
    lip_cost = lipsync_cost_for_video_seconds(float(i2v_seconds), prices[LIPSYNC_MODEL]["unit_price"])
    total_est = i2v_cost + lip_cost
    if not ledger.can_afford(total_est):
        raise RuntimeError(f"Cannot afford Test B ${total_est}; remaining ${ledger.remaining()}")

    enable_kling_live()
    from app.core.nova.creative_studio.kling import FalKlingVideoProvider

    provider = FalKlingVideoProvider()
    data_uri = "data:image/jpeg;base64," + base64.b64encode(still.read_bytes()).decode("ascii")
    remaining = ledger.remaining()
    brief = {
        "prompt_text": STANDING_MOTION_PROMPT,
        "prompt_image_url": data_uri,
        "controlled_first_shot": True,
        "max_cost_usd": float(min(Decimal("1.00"), remaining)),
        "persist_task_before_poll": False,
    }
    print(f"Submitting Test B standing I2V {i2v_seconds}s (est ${i2v_cost})...")
    result = provider.generate(brief=brief)
    attempts = 0
    while str(result.get("status") or "").upper() == "PROCESSING" and result.get("task_id") and attempts < 48:
        time.sleep(8)
        attempts += 1
        result = provider.generate(
            brief={
                "resume_task_id": result["task_id"],
                "controlled_first_shot": True,
                "max_cost_usd": float(min(Decimal("1.00"), remaining)),
            }
        )
    if not result.get("asset_generated") or not result.get("url"):
        raise RuntimeError(f"Test B I2V failed: {result.get('status')} {result.get('message')}")

    charged = Decimal(str((result.get("submission_price_check") or {}).get("checked_cost_usd") or i2v_cost))
    ledger.add(label="test_b_standing_i2v_5s", usd=charged, model=I2V_MODEL, note=str(result.get("task_id")))

    i2v_local = resolve_local_mp4(result["url"])
    i2v_dest = out_dir / "test_b_standing_i2v_5s.mp4"
    i2v_dest.write_bytes(i2v_local.read_bytes())

    # Fit audio to 5s for lipsync
    audio_fit = out_dir / "test_b_audio_fit.wav"
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(audio_wav),
            "-t",
            "5.0",
            "-ac",
            "1",
            "-ar",
            "24000",
            str(audio_fit),
        ],
        check=True,
    )

    # Prefer fal CDN URL for lipsync chain; fall back to re-upload local I2V
    video_for_lip = result.get("provider_source_url")
    if not (isinstance(video_for_lip, str) and video_for_lip.startswith("https://")):
        print("Uploading Test B I2V to fal storage for lipsync...")
        video_for_lip = fal_upload(i2v_dest)
    audio_url = fal_upload(audio_fit)

    if not ledger.can_afford(lip_cost):
        raise RuntimeError(f"Cannot afford Test B lipsync ${lip_cost}")

    print(f"Submitting Test B lipsync (est ${lip_cost})...")
    lip = poll_lipsync(video_for_lip, audio_url)
    if not lip.get("asset_generated") or not lip.get("url"):
        raise RuntimeError(f"Test B lipsync failed: {lip.get('status')} {lip.get('message')}")

    lip_local = resolve_local_mp4(lip["url"])
    lip_dest = out_dir / "test_b_natural_presenter_lipsync.mp4"
    lip_dest.write_bytes(lip_local.read_bytes())
    ledger.add(label="test_b_lipsync", usd=lip_cost, model=LIPSYNC_MODEL, note=str(lip.get("task_id")))

    return {
        "status": "GENERATED",
        "i2v_local_path": str(i2v_dest),
        "local_path": str(lip_dest),
        "i2v_task_id": result.get("task_id"),
        "lipsync_task_id": lip.get("task_id"),
        "duration_requested_s": i2v_seconds,
        "duration_note": (
            "Owner estimate was ~8s / $0.574; Kling I2V only supports duration 5 or 10. "
            "10s ($0.70) exceeds the $0.60 combined cap after Test A, so Test B used 5s standing natural."
        ),
        "estimated_i2v_usd": str(charged),
        "estimated_lipsync_usd": str(lip_cost),
        "provider_source_url": lip.get("provider_source_url"),
    }


def ffprobe(path: Path) -> dict:
    raw = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration,size:stream=codec_name,width,height,codec_type",
            "-of",
            "json",
            str(path),
        ],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    return json.loads(raw)


def main() -> int:
    out_dir = Path(
        os.environ.get("NOVA_SYNC_PROOF_OUT")
        or REPO / "evidence" / "creative_studio" / "sync_proofs_owner_authorized"
    )
    out_dir.mkdir(parents=True, exist_ok=True)
    ledger = SpendLedger(MAX_SPEND)
    report: dict = {
        "schema": "nova_owner_authorized_sync_proofs_v1",
        "owner_authorized_max_usd": str(MAX_SPEND),
        "live_customer_payments": False,
        "full_commercial_blocked": True,
        "approved_voice": {
            "audition": "audition_1_jenny_plus8",
            "voice": "en-US-JennyNeural",
            "speaking_rate": "+8%",
            "pronunciation": "am_ih_core",
        },
        "provider_request_submitted": False,
        "spend_ledger": [],
    }

    print("Reconfirming fal pricing...")
    prices = probe_prices()
    report["pre_submit_pricing"] = {
        k: {"unit_price": str(v["unit_price"]), "unit": v["unit"], "currency": v["currency"]}
        for k, v in prices.items()
    }
    print(json.dumps(report["pre_submit_pricing"], indent=2))

    lip_unit = prices[LIPSYNC_MODEL]["unit_price"]
    i2v_unit = prices[I2V_MODEL]["unit_price"]
    assert lip_unit == Decimal("0.014"), lip_unit
    assert i2v_unit == Decimal("0.07"), i2v_unit

    enable_kling_live()
    report["voice_profile"] = approve_voice_lock()

    still = Path(
        os.environ.get("NOVA_GENOVA_STILL")
        or REPO / "evidence" / "creative_studio" / "productions" / "genova_5s_photoreal_still.png"
    )
    if not still.is_file():
        raise RuntimeError(f"Missing Genova still: {still}")
    report["genova_still"] = str(still)

    print("Synthesizing master narration (Jenny +8%, AM ih core, $0)...")
    narr = synthesize_master_audio(out_dir)
    report["narration"] = {
        k: narr[k]
        for k in ("audio_path", "duration_seconds", "spoken_text", "display_script", "voice", "rate", "captions_preserve")
        if k in narr
    } or {
        "audio_path": narr.get("audio_path"),
        "duration_seconds": narr.get("duration_seconds"),
        "display_script": narr.get("display_script"),
        "spoken_text": narr.get("spoken_text") or narr.get("spoken_script"),
        "captions_preserve": narr.get("captions_preserve"),
    }
    # synthesize_preview field names
    report["narration"]["spoken_text"] = narr.get("spoken_text") or narr.get("spoken_script") or narr.get("text")
    report["narration"]["audio_path"] = narr["audio_path"]
    report["narration"]["duration_seconds"] = narr["duration_seconds"]
    srt = out_dir / "sync_proof_master.srt"
    write_srt(srt, SYNC_SCRIPT, float(narr["duration_seconds"]))
    report["narration"]["srt_path"] = str(srt)

    audio_wav = Path(narr["audio_path"])
    audio_dur = float(narr["duration_seconds"])
    print(f"Master audio {audio_dur}s at {audio_wav}")

    # --- Test A ---
    report["provider_request_submitted"] = True
    try:
        test_a = run_test_a(
            still=still,
            audio_wav=audio_wav,
            audio_dur=audio_dur,
            ledger=ledger,
            prices=prices,
            out_dir=out_dir,
        )
        report["test_a"] = test_a
        report["test_a"]["ffprobe"] = ffprobe(Path(test_a["local_path"]))
        report["test_a"]["human_inspection_required"] = True
        report["test_a"]["automated_pass"] = False
        print(f"Test A saved: {test_a['local_path']} spend=${ledger.spent}")
    except Exception as exc:
        report["test_a"] = {"status": "FAILED", "error": str(exc)}
        report["stopped"] = "test_a_failed"
        report["spend_ledger"] = ledger.entries
        report["actual_spend_usd"] = str(ledger.spent)
        (out_dir / "SYNC_PROOF_EXECUTION_REPORT.json").write_text(json.dumps(report, indent=2) + "\n")
        print("TEST A FAILED — stopping before Test B:", exc)
        return 2

    report["spend_ledger"] = list(ledger.entries)
    report["actual_spend_usd"] = str(ledger.spent)
    (out_dir / "SYNC_PROOF_EXECUTION_REPORT.json").write_text(json.dumps(report, indent=2) + "\n")
    print("Test A complete. Awaiting human audiovisual inspection before Test B.")
    print("INTERMEDIATE_REPORT", out_dir / "SYNC_PROOF_EXECUTION_REPORT.json")
    return 0


def continue_test_b_if_authorized() -> int:
    """Second stage: only after Test A human pass (NOVA_SYNC_TEST_A_PASSED=1)."""
    out_dir = Path(
        os.environ.get("NOVA_SYNC_PROOF_OUT")
        or REPO / "evidence" / "creative_studio" / "sync_proofs_owner_authorized"
    )
    report_path = out_dir / "SYNC_PROOF_EXECUTION_REPORT.json"
    report = json.loads(report_path.read_text())
    if str(os.environ.get("NOVA_SYNC_TEST_A_PASSED") or "").strip() not in {"1", "true", "yes"}:
        raise RuntimeError("Set NOVA_SYNC_TEST_A_PASSED=1 only after human watch/listen of Test A")

    ledger = SpendLedger(MAX_SPEND)
    for e in report.get("spend_ledger") or []:
        ledger.add(label=e["label"], usd=Decimal(str(e["usd"])), model=e["model"], note=e.get("note") or "")

    prices = {
        k: {"unit_price": Decimal(str(v["unit_price"])), "unit": v["unit"], "currency": v["currency"]}
        for k, v in report["pre_submit_pricing"].items()
    }
    # refresh live prices
    live = probe_prices()
    prices = live

    enable_kling_live()
    still = Path(report["genova_still"])
    audio_wav = Path(report["narration"]["audio_path"])
    audio_dur = float(report["narration"]["duration_seconds"])

    try:
        test_b = run_test_b(
            still=still,
            audio_wav=audio_wav,
            audio_dur=audio_dur,
            ledger=ledger,
            prices=prices,
            out_dir=out_dir,
        )
        report["test_b"] = test_b
        report["test_b"]["ffprobe"] = ffprobe(Path(test_b["local_path"]))
        report["test_b"]["human_inspection_required"] = True
        report["test_b"]["automated_pass"] = False
    except Exception as exc:
        report["test_b"] = {"status": "FAILED", "error": str(exc)}
        report["stopped"] = "test_b_failed"
        report["spend_ledger"] = ledger.entries
        report["actual_spend_usd"] = str(ledger.spent)
        report_path.write_text(json.dumps(report, indent=2) + "\n")
        print("TEST B FAILED:", exc)
        return 3

    report["spend_ledger"] = ledger.entries
    report["actual_spend_usd"] = str(ledger.spent)
    report["test_a_human_pass"] = True
    report_path.write_text(json.dumps(report, indent=2) + "\n")
    print(f"Test B saved. Total spend ${ledger.spent}")
    return 0


if __name__ == "__main__":
    if "--continue-b" in sys.argv:
        raise SystemExit(continue_test_b_if_authorized())
    raise SystemExit(main())
