#!/usr/bin/env python3
"""Owner-authorized Option C: Kling AI Avatar v2 short speaking proof.

Hard remaining sync budget: $0.586 (after Test A $0.014).
Target: ~$0.281 avatar (5s × $0.0562) + optional ≤$0.05 neutral-mouth still.
Does NOT enable LIVE Stripe. Does NOT run a full commercial.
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

MAX_REMAINING = Decimal("0.586")
AVATAR_MODEL = "fal-ai/kling-video/ai-avatar/v2/standard"
FLUX_I2I = "fal-ai/flux/dev/image-to-image"
QUEUE = "https://queue.fal.run/"

PHRASE_A = "Meet AMICOR Nova."
PHRASE_B = "Visit getamicor.com today."
PAUSE_S = 0.75

NEUTRAL_PROMPT = (
    "Photorealistic close-up portrait of the exact same young adult African-American woman, "
    "identical face, warm brown complexion, long neat braids, navy blazer over white blouse, "
    "calm professional expression with mouth gently closed in a neutral resting pose, "
    "no teeth visible, soft closed lips, looking at camera, same lighting and background, "
    "preserve identity, no text, no logos"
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


def _request_json(method: str, url: str, payload: dict | None = None, *, timeout: int = 90) -> dict:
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


def probe_avatar_price_per_second() -> Decimal:
    url = "https://api.fal.ai/v1/models/pricing?" + urllib.parse.urlencode({"endpoint_id": AVATAR_MODEL})
    req = urllib.request.Request(url, headers={"Authorization": f"Key {_key()}", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        data = json.loads(resp.read().decode())
    price = data["prices"][0]
    assert price["endpoint_id"] == AVATAR_MODEL
    assert price["unit"] == "seconds"
    return Decimal(str(price["unit_price"]))


def enable_kling() -> None:
    os.environ["NOVA_CREATIVE_VIDEO_PROVIDER"] = "kling"
    os.environ["NOVA_CREATIVE_VIDEO_LIVE_ENABLED"] = "1"
    os.environ["NOVA_CREATIVE_KLING_LIVE_ENABLED"] = "1"
    os.environ["NOVA_CREATIVE_STRIPE_LIVE_ENABLED"] = "0"
    os.environ["NOVA_OWNER_SYNC_PROOF_AUTHORIZED"] = "1"
    os.environ.pop("OWNER_APPROVED_LIVE_CHECKOUT", None)


def fal_upload(path: Path) -> str:
    import fal_client

    url = fal_client.upload_file(str(path))
    if not isinstance(url, str) or not url.startswith("https://"):
        raise RuntimeError(f"upload failed: {path}")
    return url


def prepare_closeup(out_dir: Path) -> Path:
    from app.core.nova.creative_studio.genova_framing import crop_framing

    still = Path(
        os.environ.get("NOVA_GENOVA_STILL")
        or REPO / "evidence/creative_studio/productions/genova_5s_photoreal_still.png"
    )
    dest = out_dir / "genova_close_up_for_avatar.png"
    crop_framing(still, framing="close_up_face", out_path=dest, target_size=(720, 1280))
    return dest


def make_neutral_mouth(closeup: Path, out_dir: Path, ledger: SpendLedger) -> dict:
    """Identity-preserving flux i2i toward closed/neutral mouth. Optional low-cost step."""
    est = Decimal("0.05")  # reserve; 720x1280 ≈ 0.92 MP × $0.03 ≈ $0.0276
    if not ledger.can_afford(est):
        return {"skipped": True, "reason": "budget", "path": str(closeup)}

    image_url = fal_upload(closeup)
    submitted = _request_json(
        "POST",
        QUEUE + FLUX_I2I,
        {
            "image_url": image_url,
            "prompt": NEUTRAL_PROMPT,
            "strength": 0.35,
            "num_images": 1,
            "enable_safety_checker": True,
            "image_size": {"width": 720, "height": 1280},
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
                raise RuntimeError(f"neutral mouth failed: {status.get('error')}")
            output = _request_json("GET", response_url)
            images = output.get("images") or []
            if not images:
                raise RuntimeError("no neutral image")
            img_url = images[0]["url"]
            with urllib.request.urlopen(img_url, timeout=120) as resp:
                data = resp.read()
            dest = out_dir / "genova_neutral_mouth_closeup.png"
            dest.write_bytes(data)
            mp = Decimal(str((720 * 1280) / 1_000_000))
            cost = (mp * Decimal("0.03")).quantize(Decimal("0.0001"))
            ledger.add(label="neutral_mouth_flux_i2i", usd=cost, model=FLUX_I2I, note=request_id)
            return {
                "path": str(dest),
                "request_id": request_id,
                "cost_usd": str(cost),
                "mouth_pose": "neutral_candidate",
            }
        if st not in {"IN_QUEUE", "IN_PROGRESS"}:
            raise RuntimeError(f"unexpected flux status {st}")
        time.sleep(2)
    raise RuntimeError("neutral mouth timed out")


def synthesize_master_with_pause(out_dir: Path) -> dict:
    from app.core.nova.creative_studio.brand_pronunciation import approve_variant
    from app.core.nova.creative_studio.voice_engine import synthesize_preview

    approve_variant("am_ih_core", notes="Option C avatar proof")
    a = synthesize_preview(
        text=PHRASE_A,
        voice_catalog_id="edge_jenny",
        speaking_rate="+8%",
        pronunciation_variant_id="am_ih_core",
        out_dir=out_dir,
        filename_stem="opt_c_phrase_a",
        use_ssml_controls=False,
    )
    b = synthesize_preview(
        text=PHRASE_B,
        voice_catalog_id="edge_jenny",
        speaking_rate="+8%",
        pronunciation_variant_id="am_ih_core",
        out_dir=out_dir,
        filename_stem="opt_c_phrase_b",
        use_ssml_controls=False,
    )
    silence = out_dir / "pause.wav"
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "anullsrc=r=24000:cl=mono",
            "-t",
            str(PAUSE_S),
            str(silence),
        ],
        check=True,
    )
    master = out_dir / "option_c_master_jenny_plus8_pause.wav"
    concat = out_dir / "concat.txt"
    concat.write_text(
        f"file '{Path(a['audio_path']).resolve()}'\n"
        f"file '{silence.resolve()}'\n"
        f"file '{Path(b['audio_path']).resolve()}'\n",
        encoding="utf-8",
    )
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(concat),
            "-ac",
            "1",
            "-ar",
            "24000",
            str(master),
        ],
        check=True,
    )
    with wave.open(str(master), "rb") as wf:
        duration = wf.getnframes() / float(wf.getframerate() or 1)

    # Captions synced to phrases + pause
    def ts(t: float) -> str:
        h = int(t // 3600)
        m = int((t % 3600) // 60)
        s = int(t % 60)
        ms = int(round((t - int(t)) * 1000))
        return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"

    dur_a = float(a["duration_seconds"])
    t0 = 0.0
    t1 = dur_a
    t2 = t1 + PAUSE_S
    t3 = duration
    srt = out_dir / "option_c_master.srt"
    srt.write_text(
        f"1\n{ts(t0)} --> {ts(t1)}\nMeet AMICOR Nova.\n\n"
        f"2\n{ts(t2)} --> {ts(t3)}\nVisit getamicor.com today.\n",
        encoding="utf-8",
    )
    display_script = f"{PHRASE_A} {PHRASE_B}"
    return {
        "audio_path": str(master),
        "srt_path": str(srt),
        "duration_seconds": round(duration, 3),
        "display_script": display_script,
        "spoken_parts": [a.get("spoken_text"), b.get("spoken_text")],
        "pause_seconds": PAUSE_S,
        "phrase_a_end": t1,
        "phrase_b_start": t2,
        "cost_usd": 0.0,
    }


def run_avatar(*, image: Path, audio: Path, ledger: SpendLedger, per_sec: Decimal, out_dir: Path) -> dict:
    with wave.open(str(audio), "rb") as wf:
        audio_dur = wf.getnframes() / float(wf.getframerate() or 1)
    # Bill by ceil-ish audio duration seconds (provider unit = seconds)
    bill_s = max(1, int(round(audio_dur + 0.049)))  # slight round up for safety
    est = (per_sec * bill_s).quantize(Decimal("0.0001"))
    if not ledger.can_afford(est):
        raise RuntimeError(f"Cannot afford avatar ${est}; remaining ${ledger.remaining()}")

    enable_kling()
    from app.core.nova.creative_studio.kling import FalKlingAvatarProvider

    image_url = fal_upload(image)
    audio_url = fal_upload(audio)
    provider = FalKlingAvatarProvider()
    prompt = (
        "Natural professional presenter speaking to camera with accurate lip movement, "
        "calm expressions, mouth rests closed during silence, preserve exact identity"
    )
    result = provider.generate_avatar(
        image_url=image_url,
        audio_url=audio_url,
        prompt=prompt,
        persist_task_before_poll=False,
    )
    attempts = 0
    while str(result.get("status") or "").upper() == "PROCESSING" and result.get("task_id") and attempts < 60:
        time.sleep(8)
        attempts += 1
        result = provider.generate_avatar(
            image_url=image_url,
            audio_url=audio_url,
            prompt=prompt,
            resume_task_id=result["task_id"],
            persist_task_before_poll=False,
        )
    if not result.get("asset_generated") or not result.get("url"):
        raise RuntimeError(f"Avatar failed: {result.get('status')} {result.get('message')}")

    from app.core.nova.creative_studio.providers import _resolve_creative_media_url

    local = _resolve_creative_media_url(result["url"])
    if local is None or not local.is_file():
        # download via provider_source if needed
        raise RuntimeError(f"Could not resolve avatar mp4: {result.get('url')}")
    dest = out_dir / "option_c_kling_avatar_proof.mp4"
    dest.write_bytes(local.read_bytes())
    ledger.add(label="option_c_kling_avatar", usd=est, model=AVATAR_MODEL, note="billed_estimate")
    return {
        "local_path": str(dest),
        "studio_url": result.get("url"),
        "status": result.get("status"),
        "estimated_usd": str(est),
        "billable_seconds_estimate": bill_s,
        "audio_duration_seconds": round(audio_dur, 3),
        "message": result.get("message"),
        # Do not persist provider CDN URL / raw task tokens in owner-facing reports
        "task_saved": bool(result.get("task_id")),
    }


def inspect_proof(video: Path, narr: dict, out_dir: Path) -> dict:
    from app.core.nova.creative_studio.caption_verify import verify_captions, parse_srt
    from app.core.nova.creative_studio.facial_qc import inspect_presenter_video
    from app.core.nova.creative_studio.script_alignment import analyze_audio_against_script

    # Extract audio for ASR
    wav = out_dir / "option_c_proof_audio.wav"
    subprocess.run(
        ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(video), "-ac", "1", "-ar", "16000", str(wav)],
        check=True,
    )
    facial = inspect_presenter_video(
        video,
        work_dir=out_dir / "facial_qc_frames",
        framing="close_up_face",
        speech_duration_s=float(narr["duration_seconds"]),
    )
    asr = analyze_audio_against_script(wav_path=wav, display_script=narr["display_script"])
    cues = parse_srt(Path(narr["srt_path"]).read_text(encoding="utf-8"))
    asr_words = (asr.get("asr") or {}).get("words") or []
    caps = verify_captions(
        caption_cues=cues,
        speech_words=asr_words,
        display_script=narr["display_script"],
        audio_duration=float(narr["duration_seconds"]),
    )
    # Silence window should exist mid-clip
    pause_ok = float(narr["phrase_b_start"]) - float(narr["phrase_a_end"]) >= 0.5
    blockers = []
    if not facial.get("ok"):
        blockers.extend(facial.get("blockers") or ["FACIAL_QC_FAIL"])
    if facial.get("mouth_motion", {}).get("static_mouth_suspected"):
        blockers.append("STATIC_MOUTH_SHAPES")
    high_caption = [d for d in (caps.get("defects") or []) if d.get("severity") == "high"]
    if high_caption or not caps.get("passed"):
        blockers.append("CAPTION_HIGH_SEVERITY")
    if not pause_ok:
        blockers.append("SILENCE_PAUSE_MISSING")
    # Provider success alone is not acceptance
    automated_pass = False
    return {
        "facial_qc": facial,
        "asr": {
            "transcript": (asr.get("asr") or {}).get("transcript"),
            "brand_checks": (asr.get("alignment") or {}).get("brand_checks"),
            "missing_words": (asr.get("alignment") or {}).get("missing_words"),
        },
        "captions": {
            "passed": caps.get("passed"),
            "defect_count": len(caps.get("defects") or []),
            "high_severity_defects": high_caption,
            "caption_cue_count": caps.get("caption_cue_count"),
            "speech_word_count": caps.get("speech_word_count"),
        },
        "silence_pause_in_master": pause_ok,
        "automated_acceptance": automated_pass,
        "human_audiovisual_inspection_required": True,
        "blockers": list(dict.fromkeys(blockers)),
        "preliminary_ok": not blockers,
    }


def integrate_avatar_engine() -> dict:
    """Mark avatar route as permanently integrated for future owner-authorized proofs."""
    # Soft integration via module flag file + presenter_engine update already recommends it.
    marker = REPO / "evidence/creative_studio/presenter_engine/AVATAR_ENGINE_INTEGRATED.json"
    payload = {
        "schema": "nova_avatar_engine_integrated_v1",
        "provider": "fal_kling_avatar_v2",
        "model": AVATAR_MODEL,
        "default_voice": {"catalog_id": "edge_jenny", "speaking_rate": "+8%", "pronunciation": "am_ih_core"},
        "requires_owner_spend_each_submit": True,
        "full_commercial_blocked_until_owner_approval": True,
        "live_stripe": False,
    }
    marker.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return payload


def main() -> int:
    out_dir = Path(
        os.environ.get("NOVA_OPTION_C_OUT")
        or REPO / "evidence/creative_studio/option_c_avatar_proof"
    )
    out_dir.mkdir(parents=True, exist_ok=True)
    ledger = SpendLedger(MAX_REMAINING)
    report: dict = {
        "schema": "nova_option_c_avatar_proof_v1",
        "live_customer_payments": False,
        "full_commercial_blocked": True,
        "authorized_option": "C_kling_avatar_5s_closeup",
        "provider_request_submitted": False,
    }

    print("Reconfirming Kling Avatar pricing...")
    per_sec = probe_avatar_price_per_second()
    report["avatar_unit_price_usd"] = str(per_sec)
    report["reconfirmed_5s_estimate_usd"] = str((per_sec * 5).quantize(Decimal("0.0001")))
    print(f"Avatar ${per_sec}/s → 5s estimate ${report['reconfirmed_5s_estimate_usd']}")
    assert per_sec == Decimal("0.0562")

    print("Preparing close-up Genova plate...")
    closeup = prepare_closeup(out_dir)
    report["closeup_source"] = str(closeup)

    print("Preparing neutral-mouth reference (flux i2i, low cost)...")
    try:
        neutral = make_neutral_mouth(closeup, out_dir, ledger)
    except Exception as exc:
        print("Neutral mouth generation failed, falling back to close-up:", exc)
        neutral = {"path": str(closeup), "fallback": True, "error": str(exc), "mouth_pose": "open_smile_closeup_fallback"}
    report["neutral_mouth"] = {k: v for k, v in neutral.items() if k != "request_id"}
    image_path = Path(neutral["path"])

    print("Synthesizing Jenny +8% master with silence pause...")
    narr = synthesize_master_with_pause(out_dir)
    report["narration"] = narr
    print(f"Master duration {narr['duration_seconds']}s")

    print("Submitting Kling AI Avatar v2...")
    report["provider_request_submitted"] = True
    try:
        avatar = run_avatar(
            image=image_path,
            audio=Path(narr["audio_path"]),
            ledger=ledger,
            per_sec=per_sec,
            out_dir=out_dir,
        )
        report["avatar"] = avatar
    except Exception as exc:
        report["avatar"] = {"status": "FAILED", "error": str(exc)}
        report["spend_ledger"] = ledger.entries
        report["actual_spend_usd"] = str(ledger.spent)
        (out_dir / "OPTION_C_REPORT.json").write_text(json.dumps(report, indent=2) + "\n")
        print("AVATAR FAILED:", exc)
        return 2

    print("Inspecting proof (facial QC + ASR + captions)...")
    inspection = inspect_proof(Path(avatar["local_path"]), narr, out_dir)
    report["inspection"] = inspection
    report["spend_ledger"] = ledger.entries
    report["actual_spend_usd"] = str(ledger.spent)
    report["integration"] = integrate_avatar_engine()
    # Acceptance: never solely because provider returned video
    report["owner_acceptance"] = {
        "provider_returned_video": True,
        "automated_pass": False,
        "preliminary_qc_ok": inspection.get("preliminary_ok"),
        "requires_owner_watch_listen": True,
        "verdict": "PENDING_OWNER_REVIEW",
    }
    (out_dir / "OPTION_C_REPORT.json").write_text(json.dumps(report, indent=2) + "\n")
    print(f"Saved {avatar['local_path']} spend=${ledger.spent} preliminary_ok={inspection.get('preliminary_ok')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
