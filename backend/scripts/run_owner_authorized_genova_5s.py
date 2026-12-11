#!/usr/bin/env python3
"""Owner-authorized Genova 5s photoreal test via Creative Studio fal/Kling engine.

Hard spending limit: $1.00 including image still, I2V, lipsync, and retries.
Does NOT enable LIVE Stripe. Does NOT use local procedural animation as output.
"""

from __future__ import annotations

import base64
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

MAX_SPEND = Decimal("1.00")
I2V_MODEL = "fal-ai/kling-video/v2.5-turbo/pro/image-to-video"
IMAGE_MODEL = "fal-ai/flux/schnell"
LIPSYNC_MODEL = "fal-ai/kling-video/lipsync/audio-to-video"
QUEUE = "https://queue.fal.run/"

IMAGE_PROMPT = (
    "Photorealistic full-body portrait of a young adult African-American woman in her "
    "late twenties, professional navy blazer and matching trousers with a light blouse, "
    "natural coily dark hair, consistent warm brown complexion, standing in a modern "
    "executive office with glass windows and soft daylight, confident welcoming expression, "
    "head-to-toe framing with shoes visible, realistic skin texture, cinematic professional "
    "lighting, shallow depth of field, no text, no logos, no watermarks, no illustrations"
)

MOTION_PROMPT = (
    "Photorealistic young adult African-American woman in a navy professional suit walks "
    "naturally toward the camera in a modern executive office, full-body framing, natural "
    "walking gait and arm swing, subtle hand gesture, natural facial movement while speaking, "
    "consistent face hair and complexion, smooth cinematic camera follow, professional lighting, "
    "5 seconds, no text, no logos"
)

SCRIPT = "Meet AMICOR Nova — your AI workspace for everyday business work."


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
            raise RuntimeError(f"Spend would exceed ${self.maximum}: {label}")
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
    if total > MAX_SPEND:
        raise RuntimeError(f"I2V price ${total} exceeds max ${MAX_SPEND}")
    return total


def generate_photoreal_still(dest: Path, ledger: SpendLedger) -> dict:
    # flux/schnell ~$0.003/MP; 768x1344 ≈ 1.03 MP ≈ $0.003
    est = Decimal("0.01")  # conservative reserve
    if not ledger.can_afford(est):
        raise RuntimeError("Cannot afford photoreal still within $1 cap")
    submitted = _request_json(
        "POST",
        QUEUE + IMAGE_MODEL,
        {
            "prompt": IMAGE_PROMPT,
            "image_size": {"width": 768, "height": 1344},
            "num_images": 1,
            "enable_safety_checker": True,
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
                raise RuntimeError(f"image generation failed: {status.get('error')}")
            output = _request_json("GET", response_url)
            images = output.get("images") or []
            if not images:
                raise RuntimeError("no image returned")
            img_url = images[0].get("url")
            with urllib.request.urlopen(img_url, timeout=120) as resp:
                data = resp.read()
            dest.write_bytes(data)
            # Prefer reported megapixels if present; else estimate.
            mp = Decimal(str((768 * 1344) / 1_000_000))
            cost = (mp * Decimal("0.003")).quantize(Decimal("0.0001"))
            ledger.add(label="photoreal_still", usd=cost, model=IMAGE_MODEL, note=f"request_id={request_id}")
            return {
                "path": str(dest),
                "request_id": request_id,
                "bytes": len(data),
                "cost_usd": str(cost),
                "model": IMAGE_MODEL,
            }
        if st not in {"IN_QUEUE", "IN_PROGRESS"}:
            raise RuntimeError(f"unexpected image status {st}")
        time.sleep(2)
    raise RuntimeError("image generation timed out")


def run_kling_i2v(image_path: Path, ledger: SpendLedger, *, i2v_price: Decimal) -> dict:
    if not ledger.can_afford(i2v_price):
        raise RuntimeError("Cannot afford Kling I2V within remaining budget")
    # Reconfirm via Studio provider price guard semantics.
    os.environ["NOVA_CREATIVE_VIDEO_PROVIDER"] = "kling"
    os.environ["NOVA_CREATIVE_VIDEO_LIVE_ENABLED"] = "1"
    os.environ["NOVA_CREATIVE_KLING_LIVE_ENABLED"] = "1"
    # Stripe LIVE stays off
    os.environ["NOVA_CREATIVE_STRIPE_LIVE_ENABLED"] = "0"
    os.environ.pop("OWNER_APPROVED_LIVE_CHECKOUT", None)

    from app.core.nova.creative_studio.kling import FalKlingVideoProvider

    provider = FalKlingVideoProvider()
    data_uri = "data:image/png;base64," + base64.b64encode(image_path.read_bytes()).decode("ascii")
    brief = {
        "prompt_text": MOTION_PROMPT,
        "prompt_image_url": data_uri,
        "controlled_first_shot": True,
        "max_cost_usd": float(MAX_SPEND - ledger.spent),  # remaining hard cap for this post
        "persist_task_before_poll": False,
    }
    # max_cost for price check must be <= 1 and cover the shot; use remaining but at least i2v_price
    remaining = ledger.remaining()
    if remaining < i2v_price:
        raise RuntimeError("Remaining budget below I2V price")
    # Provider requires 0 < max <= 1
    brief["max_cost_usd"] = float(min(MAX_SPEND, remaining))

    result = provider.generate(brief=brief)
    # First call may return PROCESSING with task_id; poll via resume.
    attempts = 0
    while str(result.get("status") or "").upper() == "PROCESSING" and result.get("task_id") and attempts < 36:
        time.sleep(5)
        attempts += 1
        result = provider.generate(brief={
            "resume_task_id": result["task_id"],
            "controlled_first_shot": True,
            "max_cost_usd": float(min(MAX_SPEND, remaining)),
        })

    if not result.get("asset_generated") or not result.get("url"):
        raise RuntimeError(f"Kling I2V did not produce video: {result.get('status')} {result.get('message')}")

    # Charge the pre-checked I2V amount only after successful generation.
    price_check = result.get("submission_price_check") or {}
    charged = Decimal(str(price_check.get("checked_cost_usd") or i2v_price))
    ledger.add(
        label="kling_i2v_5s",
        usd=charged,
        model=I2V_MODEL,
        note=f"task={result.get('task_id')}",
    )
    return result


def maybe_lipsync(video_public_url: str, audio_wav: Path, ledger: SpendLedger) -> dict | None:
    """Attempt lipsync only if a conservative estimate fits remaining budget."""
    # Unit price $0.014; assume up to 5 units (= $0.07) with buffer to $0.15.
    est = Decimal("0.15")
    if not ledger.can_afford(est):
        return {"skipped": True, "reason": "remaining_budget_below_lipsync_reserve", "remaining_usd": str(ledger.remaining())}

    os.environ["NOVA_CREATIVE_VIDEO_PROVIDER"] = "kling"
    os.environ["NOVA_CREATIVE_VIDEO_LIVE_ENABLED"] = "1"
    os.environ["NOVA_CREATIVE_KLING_LIVE_ENABLED"] = "1"

    from app.core.nova.creative_studio.kling import FalKlingLipSyncProvider
    from app.core.nova.creative_studio.providers import _creative_media_root_and_prefix

    # Copy wav into creative media so provider can data-URI or resolve it.
    root, prefix = _creative_media_root_and_prefix()
    root.mkdir(parents=True, exist_ok=True)
    audio_dest = root / f"genova5s-narration-{int(time.time())}.wav"
    audio_dest.write_bytes(audio_wav.read_bytes())
    audio_url = f"{prefix}/{audio_dest.name}"

    provider = FalKlingLipSyncProvider()
    result = provider.generate_lipsync(video_url=video_public_url, audio_url=audio_url)
    attempts = 0
    while str(result.get("status") or "").upper() == "PROCESSING" and result.get("task_id") and attempts < 36:
        time.sleep(5)
        attempts += 1
        result = provider.generate_lipsync(
            video_url=video_public_url,
            audio_url=audio_url,
            resume_task_id=result["task_id"],
        )
    if result.get("asset_generated") and result.get("url"):
        # Conservative booked cost until invoice known.
        booked = Decimal("0.07")
        if not ledger.can_afford(booked):
            booked = ledger.remaining()
        ledger.add(label="kling_lipsync", usd=booked, model=LIPSYNC_MODEL, note=str(result.get("task_id")))
        return result
    return {"skipped": False, "failed": True, "result": {k: v for k, v in result.items() if k != "url"}}


def synthesize_audio(dest_wav: Path) -> dict:
    from app.core.nova.creative_studio.walking_presenter import canonical_spoken_script
    import asyncio
    import edge_tts
    import subprocess

    spoken = canonical_spoken_script(SCRIPT)
    mp3 = dest_wav.with_suffix(".mp3")

    async def _run():
        await edge_tts.Communicate(spoken, "en-US-JennyNeural", rate="-4%").save(str(mp3))

    asyncio.run(_run())
    ffmpeg = subprocess.run(["which", "ffmpeg"], capture_output=True, text=True).stdout.strip()
    if not ffmpeg:
        import imageio_ffmpeg
        ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    subprocess.run([ffmpeg, "-y", "-i", str(mp3), "-ac", "1", "-ar", "24000", str(dest_wav)], check=True, capture_output=True)
    return {"script": SCRIPT, "spoken": spoken, "path": str(dest_wav), "engine": "edge-tts", "cost_usd": "0"}


def resolve_local_mp4(public_url: str) -> Path:
    from app.core.nova.creative_studio.providers import _resolve_creative_media_url

    path = _resolve_creative_media_url(public_url)
    if path is None or not path.is_file():
        raise RuntimeError(f"Could not resolve generated MP4: {public_url}")
    return path


def main() -> int:
    out_dir = Path(os.environ.get("NOVA_GENOVA5S_OUT") or ROOT.parent / "evidence" / "creative_studio" / "productions")
    out_dir.mkdir(parents=True, exist_ok=True)
    ledger = SpendLedger(MAX_SPEND)
    report: dict = {
        "schema": "nova_genova_5s_owner_authorized_execution_v1",
        "owner_authorized_max_usd": str(MAX_SPEND),
        "live_customer_payments": False,
        "procedural_animation_used": False,
        "provider_request_submitted": False,
    }

    print("Reconfirming I2V pricing...")
    i2v_price = probe_i2v_price()
    report["pre_submit_i2v_price_usd"] = str(i2v_price)
    print(f"I2V 5s price: ${i2v_price}")

    still_path = out_dir / "genova_5s_photoreal_still.png"
    print("Generating photoreal Genova still via fal flux/schnell...")
    still = generate_photoreal_still(still_path, ledger)
    report["still"] = still
    print(f"Still ready ({still['bytes']} bytes), spend so far ${ledger.spent}")

    audio_wav = out_dir / "genova_5s_narration.wav"
    print("Synthesizing narration (free edge-tts)...")
    audio = synthesize_audio(audio_wav)
    report["narration"] = audio

    print("Submitting Kling I2V (controlled first shot, hard cap)...")
    report["provider_request_submitted"] = True
    i2v = run_kling_i2v(still_path, ledger, i2v_price=i2v_price)
    local_mp4 = resolve_local_mp4(i2v["url"])
    dest_mp4 = out_dir / "genova_5s_photoreal_test.mp4"
    dest_mp4.write_bytes(local_mp4.read_bytes())
    report["i2v"] = {
        "status": i2v.get("status"),
        "url": i2v.get("url"),
        "local_path": str(dest_mp4),
        "model": i2v.get("model"),
        "task_id": i2v.get("task_id"),
        "submission_price_check": i2v.get("submission_price_check"),
        "message": i2v.get("message"),
    }
    print(f"I2V saved to {dest_mp4} ({dest_mp4.stat().st_size} bytes)")

    print("Attempting lipsync if budget allows...")
    lipsync = maybe_lipsync(i2v["url"], audio_wav, ledger)
    report["lipsync"] = lipsync
    final_mp4 = dest_mp4
    if lipsync and lipsync.get("asset_generated") and lipsync.get("url"):
        synced = resolve_local_mp4(lipsync["url"])
        final_mp4 = out_dir / "genova_5s_photoreal_lipsync.mp4"
        final_mp4.write_bytes(synced.read_bytes())
        report["lipsync"]["local_path"] = str(final_mp4)
        print(f"Lipsync saved to {final_mp4}")

    # ffprobe
    import subprocess

    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_name,width,height", "-of", "json", str(final_mp4)],
        capture_output=True,
        text=True,
        check=False,
    )
    report["final_mp4"] = str(final_mp4)
    report["ffprobe"] = json.loads(probe.stdout or "{}")
    report["spend_ledger"] = ledger.entries
    report["total_spent_usd"] = str(ledger.spent)
    report["remaining_usd"] = str(ledger.remaining())
    report["within_authorized_maximum"] = ledger.spent <= MAX_SPEND

    summary_path = out_dir / "GENOVA_5S_EXECUTION_REPORT.json"
    summary_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "final_mp4": report["final_mp4"],
        "total_spent_usd": report["total_spent_usd"],
        "remaining_usd": report["remaining_usd"],
        "lipsync": bool(lipsync and lipsync.get("asset_generated")),
    }, indent=2))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        err = {
            "schema": "nova_genova_5s_owner_authorized_execution_v1",
            "error": f"{type(exc).__name__}: {exc}",
            "provider_request_may_have_been_submitted": True,
            "live_customer_payments": False,
        }
        out = Path(os.environ.get("NOVA_GENOVA5S_OUT") or ROOT.parent / "evidence" / "creative_studio" / "productions")
        out.mkdir(parents=True, exist_ok=True)
        (out / "GENOVA_5S_EXECUTION_ERROR.json").write_text(json.dumps(err, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(err, indent=2), file=sys.stderr)
        raise SystemExit(1)
