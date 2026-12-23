"""Customer Creative Studio helpers for script-true storyboards and 30s production.

Uses the existing Crystal footage pack, local narration, and local lip sync.
Paid generation stays off. Unsupported durations fail closed at the caller.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import uuid
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[5]


def resolve_asset_root() -> Path:
    """Find the recovered Crystal pack without depending on one ephemeral directory."""
    configured = os.environ.get("CRYSTAL30_SOURCE_ASSETS", "").strip()
    candidates = []
    if configured:
        candidates.append(Path(configured))
    candidates.extend(
        [
            Path("/opt/cursor/artifacts/crystal-30s-continuous"),
            REPO_ROOT / "commercial" / "crystal-assets",
        ]
    )
    for candidate in candidates:
        if (candidate / "recovered" / "motion-raw.mp4").is_file() and (candidate / "screens").is_dir():
            return candidate
    return candidates[0]


ASSET_ROOT = resolve_asset_root()


def crystal_review_commercial(duration_seconds: int) -> Path | None:
    """Owner-review Crystal commercials. These files are not a public release."""
    if os.environ.get("PYTEST_CURRENT_TEST") and os.environ.get("NOVA_CREATIVE_CRYSTAL_OWNER_REVIEW", "").strip().lower() not in {
        "1",
        "true",
        "yes",
        "on",
    }:
        return None
    if duration_seconds == 30:
        path = REPO_ROOT / "commercial" / "crystal-30s" / "deliver" / "crystal-product-commercial-30s.mp4"
    elif duration_seconds == 60:
        candidates = [
            REPO_ROOT / "commercial" / "crystal-60s" / "deliver" / "crystal-product-commercial-60s.mp4",
            Path("/opt/cursor/artifacts/crystal-60s/deliver/crystal-product-commercial-60s.mp4"),
            Path("/opt/cursor/artifacts/commercial-review/crystal-product-commercial-60s.mp4"),
        ]
        path = next((item for item in candidates if item.is_file()), None)
    else:
        return None
    return path if path and path.is_file() else None


def review_commercial_script(duration_seconds: int) -> str:
    """Caption lines baked into the owner-review Crystal commercial."""
    if duration_seconds == 30:
        summary = REPO_ROOT / "commercial" / "crystal-30s" / "deliver" / "compose-summary.json"
    elif duration_seconds == 60:
        summary = REPO_ROOT / "commercial" / "crystal-60s" / "deliver" / "compose-summary-60s.json"
    else:
        return ""
    if not summary.is_file():
        return ""
    payload = json.loads(summary.read_text(encoding="utf-8"))
    lines = payload.get("lines") or []
    return "\n".join(str(row.get("text") or "").strip() for row in lines if str(row.get("text") or "").strip())


def _review_script_lines(script: str) -> list[str]:
    return [re.sub(r"\s+", " ", part).strip() for part in split_customer_script(script, limit=12)]


def review_commercial_matches_request(duration_seconds: int, script: str, speech_rate: str) -> bool:
    """A canned review cut may be delivered only when it matches the requested script and rate."""
    expected = _review_script_lines(review_commercial_script(duration_seconds))
    requested = _review_script_lines(script)
    if not expected or requested != expected:
        return False
    return normalize_speech_rate(speech_rate) == "+0%"


WAV2LIP_CHECKPOINT = Path(os.environ.get("CRYSTAL_WAV2LIP_CHECKPOINT", "/tmp/wav2lip/Wav2Lip/checkpoints/wav2lip_gan.pth"))
PRODUCT_PATTERNS = (
    ("personal", re.compile(r"voiceledger pro personal", re.I)),
    ("business", re.compile(r"voiceledger pro business", re.I)),
    ("growth", re.compile(r"growth agent", re.I)),
    ("operations", re.compile(r"operations agent", re.I)),
    ("work", re.compile(r"work\s*(?:&|and)\s*revenue", re.I)),
    ("studio", re.compile(r"creative studio", re.I)),
)
ALL_PRODUCTS = [name for name, _pattern in PRODUCT_PATTERNS]
RATE_CHOICES = {
    "slow": "-12%",
    "natural": "+0%",
    "brisk": "+12%",
    "-12%": "-12%",
    "-8%": "-8%",
    "+0%": "+0%",
    "+8%": "+8%",
    "+12%": "+12%",
}


def normalize_speech_rate(value: object) -> str:
    text = str(value or "natural").strip().lower()
    if text in RATE_CHOICES:
        return RATE_CHOICES[text]
    if re.fullmatch(r"[+-]\d{1,2}%", text):
        return text
    return "+0%"


def spoken_brand(text: str) -> str:
    """Keep captions as AMICOR while narration uses the approved pronunciation."""
    spoken = str(text or "")
    spoken = re.sub(r"getamicor\.com", "get AH-mih-kor dot com", spoken, flags=re.I)
    spoken = re.sub(r"\bAMICOR\b", "AH-mih-kor", spoken)
    return spoken


def split_customer_script(script: str, *, limit: int = 8) -> list[str]:
    raw = str(script or "").replace("\r", "\n")
    lines = [part.strip() for part in raw.split("\n") if part.strip()]
    if len(lines) <= 1:
        lines = [part.strip() for part in re.split(r"(?<=[.!?])\s+", raw.strip()) if part.strip()]
    if not lines:
        return []
    if len(lines) <= limit:
        return lines
    # Keep the customer's wording. Fold overflow into the closing line.
    kept = lines[: limit - 1]
    kept.append(" ".join(lines[limit - 1 :]))
    return kept


def products_from_script(script: str) -> list[str]:
    text = str(script or "")
    found = [name for name, pattern in PRODUCT_PATTERNS if pattern.search(text)]
    if len(found) == len(ALL_PRODUCTS) or re.search(r"\bsix\b.*\bproducts?\b", text, re.I):
        return list(ALL_PRODUCTS)
    return found or list(ALL_PRODUCTS)


def storyboard_from_customer_script(
    script: str,
    *,
    brief_topic: str,
    brief_cta: str,
    duration_seconds: int,
    audience: str,
    project_type: str = "",
    platform: str = "",
    style: str = "",
    tone: str = "",
) -> dict[str, Any]:
    lines = split_customer_script(script, limit=8 if duration_seconds <= 30 else 12)
    if not lines:
        raise ValueError("customer script is empty")
    weight = round(float(duration_seconds) / len(lines), 2)
    scenes = []
    for index, line in enumerate(lines, start=1):
        products = [name for name, pattern in PRODUCT_PATTERNS if pattern.search(line)]
        crystal_commercial = str(project_type or "") in {"short_video", "promo_video", "ad_creative", ""}
        if crystal_commercial:
            visual = (
                f"Crystal walks and gestures beside the authentic {', '.join(products)} screen."
                if products
                else "Crystal walks and gestures on the existing product stage, full body visible."
            )
            if index == len(lines):
                visual = "Closing scene with the official AMICOR logo and getamicor.com."
        else:
            visual = (
                f"{platform or 'Vertical'} {style or 'clean'} scene, {tone or 'clear'} tone, "
                f"for {audience or 'the stated audience'}: {line}"
            )
        scenes.append(
            {
                "index": index,
                "heading": f"Line {index}",
                "description": f"{brief_topic or 'Customer brief'}: {line}",
                "visual_prompt": visual,
                "voiceover_text": line,
                "subtitle_text": line,
                "duration_seconds": weight,
                "transition_note": "Hard cut" if index < len(lines) else "End card hold",
                "music_mood_note": f"Clear pacing for {audience or 'customers'}",
            }
        )
    return {
        "full_script": "\n".join(lines),
        "scenes": scenes,
        "final_cta": brief_cta or "Visit getamicor.com.",
        "media_generated": False,
        "script_source": "customer_script",
        "brief_topic": brief_topic,
    }


def production_lines(script: str) -> list[dict[str, Any]]:
    lines = split_customer_script(script, limit=8)
    starts = [0.12, 1.42, 5.72, 10.64, 13.52, 17.42, 20.78, 24.12]
    rows = []
    for index, text in enumerate(lines):
        rows.append(
            {
                "name": f"line{index + 1}",
                "start": starts[index] if index < len(starts) else round(0.12 + index * 3.4, 2),
                "text": text,
                "spoken": spoken_brand(text),
            }
        )
    return rows


def commercial_license_blockers() -> list[str]:
    """Asset files alone never clear commercial narration or lip-sync rights."""
    if str(REPO_ROOT) not in sys.path:
        sys.path.insert(0, str(REPO_ROOT))
    try:
        from commercial.independent_worker.readiness import commercial_blockers
    except ImportError:
        return ["Commercial worker package is not installed"]
    return commercial_blockers()


def existing_asset_engine_available() -> bool:
    flag = os.environ.get("NOVA_CREATIVE_EXISTING_ASSET_COMMERCIAL", "1").strip().lower()
    if flag in {"0", "false", "no", "off"}:
        return False
    # Unit tests keep the fast preview renderer unless a test opts in.
    if os.environ.get("PYTEST_CURRENT_TEST") and os.environ.get("NOVA_CREATIVE_EXISTING_ASSET_COMMERCIAL", "").strip().lower() not in {
        "1",
        "true",
        "yes",
        "on",
    }:
        return False
    assets_present = (
        (ASSET_ROOT / "recovered" / "motion-raw.mp4").is_file()
        and (ASSET_ROOT / "screens").is_dir()
        and WAV2LIP_CHECKPOINT.is_file()
    )
    return assets_present and not commercial_license_blockers()


def render_existing_asset_commercial(
    *,
    project_id: str,
    script: str,
    speech_rate: str,
    cta_url: str = "https://getamicor.com",
) -> dict[str, Any]:
    blockers = commercial_license_blockers()
    if blockers:
        raise RuntimeError("commercial production is not ready: " + "; ".join(blockers))
    if str(REPO_ROOT) not in sys.path:
        sys.path.insert(0, str(REPO_ROOT))
    from commercial.studio_jobs import runner
    from commercial.studio_jobs.job_spec import validate_job_spec

    spec = validate_job_spec(
        {
            "job_kind": "existing_asset_commercial_30s",
            "duration_seconds": 30,
            "character_id": "crystal",
            "asset_pack": "crystal-existing-footage",
            "products": products_from_script(script),
            "lines": production_lines(script),
            "cta_url": cta_url,
            "paid_generation": False,
            "narration_rate": normalize_speech_rate(speech_rate),
        }
    )
    jobs_root = Path(os.environ.get("NOVA_CREATIVE_JOBS_ROOT", "/tmp/nova-creative-jobs"))
    runner.JOBS_ROOT = jobs_root
    runner.SOURCE_ASSETS = ASSET_ROOT
    job_id = uuid.uuid4().hex[:12]
    state = runner.run_job(job_id, spec)
    if state.get("status") != "complete":
        raise RuntimeError(state.get("error") or state.get("message") or "existing-asset production failed")
    commercial = Path(str(state["commercial"]))
    probe = subprocess.check_output(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=nw=1:nk=1",
            str(commercial),
        ],
        text=True,
    ).strip()
    audio = subprocess.check_output(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "a:0",
            "-show_entries",
            "stream=codec_type",
            "-of",
            "default=nw=1:nk=1",
            str(commercial),
        ],
        text=True,
    ).strip()
    summary_path = commercial.parent / "compose-summary.json"
    summary = {}
    if summary_path.exists():
        import json

        summary = json.loads(summary_path.read_text(encoding="utf-8"))
    return {
        "job_id": job_id,
        "commercial": commercial,
        "duration_seconds": float(probe),
        "audio_present": audio == "audio",
        "sha256": state.get("commercial_sha256"),
        "elapsed_seconds": state.get("elapsed_seconds"),
        "products": spec["products"],
        "lines": spec["lines"],
        "narration_rate": spec["narration_rate"],
        "compose_summary": summary,
        "cta_url": spec["cta_url"],
        "script": "\n".join(row["text"] for row in spec["lines"]),
    }


def copy_delivery(src: Path, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dest)
