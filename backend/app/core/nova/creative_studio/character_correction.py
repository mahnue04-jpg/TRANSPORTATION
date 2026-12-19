"""Reference-conditioned cartoon still correction for acceptance review.

Prompt-only FLUX Schnell cannot preserve identity. This path edits from the
accepted cartoon reference still and stays inside the owner correction allowance.
Motion jobs are prepared only; they are not submitted.
"""

from __future__ import annotations

import hashlib
import json
import os
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from typing import Any

from app.core.nova.creative_studio.fal_flux_schnell import (
    ALLOWED_DOWNLOAD_HOSTS,
    FalFluxSchnellError,
    FalFluxSchnellImageProvider,
    _NoRedirect,
)
from app.core.nova.creative_studio.provider_acceptance import (
    ACCEPTANCE_CEILING_USD,
    assert_acceptance_spend_allowed,
    probe_fal_readonly,
)
from app.core.nova.creative_studio.providers import _creative_media_root_and_prefix

KLEIN_EDIT_MODEL = "blackforestlabs/flux-3/klein/edit-image"
KLEIN_EDIT_USD_PER_MEGAPIXEL = 0.009
CORRECTION_ALLOWANCE_USD = 0.05
UPLOAD_INITIATE = "https://rest.alpha.fal.ai/storage/upload/initiate?storage_type=fal-cdn-v3"
ALLOWED_UPLOAD_HOSTS = (
    "fal.media",
    "fal.ai",
    "fal.run",
    "storage.googleapis.com",
)

CARTOON_CORRECTION_PROMPT = (
    "Edit the first image. Keep exactly one character and the same identity: "
    "same face, large dark eyes, long dark hair in a side ponytail, teal jacket, "
    "white shirt, brown shoes, same cartoon animation style and body proportions. "
    "Show that single character seated and turned slightly on a plain white background. "
    "Do not add a second person, duplicate figure, or extra character. No text, no logo."
)


def quote_correction_usd(*, width: int = 576, height: int = 1024) -> float:
    raw = (max(1, width) * max(1, height)) / 1_000_000
    billed = max(1, int(raw) if raw == int(raw) else int(raw) + 1)
    return round(billed * KLEIN_EDIT_USD_PER_MEGAPIXEL, 4)


def prepare_motion_jobs(*, cartoon_reference: str, photoreal_reference: str) -> list[dict[str, Any]]:
    """Prepare 5s motion jobs. Does not submit provider work."""
    return [
        {
            "id": "cartoon_motion_5s",
            "model": "fal-ai/kling-video/v3/pro/image-to-video",
            "duration_seconds": 5,
            "start_image": cartoon_reference,
            "quoted_usd": 0.70,
            "execute": False,
            "blocked_until": "owner_visual_approval",
            "prompt": (
                "Animate the same single cartoon character from the reference still. "
                "Preserve face, hairstyle, teal jacket, body proportions and cartoon style. "
                "Subtle natural motion only. Stable background. No second character."
            ),
        },
        {
            "id": "human_motion_5s",
            "model": "fal-ai/kling-video/v3/pro/image-to-video",
            "duration_seconds": 5,
            "start_image": photoreal_reference,
            "quoted_usd": 0.70,
            "execute": False,
            "blocked_until": "owner_visual_approval",
            "prompt": (
                "Animate the same photorealistic woman from the reference still. "
                "Preserve face, short black hair, navy jacket, white blouse and identity. "
                "Natural subtle motion, stable office background, no identity change."
            ),
        },
    ]


def _trusted_https_host(url: str, allowed: tuple[str, ...]) -> bool:
    parsed = urllib.parse.urlsplit(str(url or ""))
    host = parsed.netloc.lower()
    return parsed.scheme == "https" and any(host == item or host.endswith("." + item) for item in allowed)


def _upload_reference(path: Path) -> str:
    key = str(os.getenv("FAL_KEY") or "").strip()
    if not key:
        raise FalFluxSchnellError("FAL_KEY is absent.")
    initiate = urllib.request.Request(
        UPLOAD_INITIATE,
        method="POST",
        data=json.dumps({"file_name": path.name, "content_type": "image/png"}).encode(),
        headers={
            "Authorization": f"Key {key}",
            "Content-Type": "application/json",
            "X-Fal-Object-Lifecycle": json.dumps({"expiration_duration_seconds": 86400}),
        },
    )
    try:
        with urllib.request.build_opener(_NoRedirect()).open(initiate, timeout=30) as response:
            payload = json.loads(response.read().decode())
    except Exception as exc:
        raise FalFluxSchnellError("Reference upload could not be started.") from exc
    upload_url = str(payload.get("upload_url") or "")
    file_url = str(payload.get("file_url") or "")
    if not _trusted_https_host(upload_url, ALLOWED_UPLOAD_HOSTS) or not _trusted_https_host(file_url, ALLOWED_UPLOAD_HOSTS):
        raise FalFluxSchnellError("Reference upload returned an untrusted URL.")
    put = urllib.request.Request(
        upload_url,
        method="PUT",
        data=path.read_bytes(),
        headers={"Content-Type": "image/png"},
    )
    try:
        with urllib.request.build_opener(_NoRedirect()).open(put, timeout=45) as response:
            if getattr(response, "status", 200) >= 300:
                raise FalFluxSchnellError("Reference upload failed.")
    except FalFluxSchnellError:
        raise
    except Exception as exc:
        raise FalFluxSchnellError("Reference upload failed.") from exc
    return file_url


def correct_cartoon_still(
    *,
    reference_path: Path,
    spent_usd: float,
    allow_retry: bool = False,
) -> dict[str, Any]:
    """Generate one reference-conditioned cartoon still. No automatic retry."""
    quote = quote_correction_usd()
    if quote > CORRECTION_ALLOWANCE_USD:
        return {
            "ok": False,
            "generation_invoked": False,
            "quoted_usd": quote,
            "blocker": "Quoted correction cost exceeds the $0.05 allowance.",
        }
    if spent_usd + quote > ACCEPTANCE_CEILING_USD:
        return {
            "ok": False,
            "generation_invoked": False,
            "quoted_usd": quote,
            "blocker": "Correction would exceed the $6 cumulative ceiling.",
        }
    gate = assert_acceptance_spend_allowed(estimated_usd=quote, spent_usd=spent_usd)
    if not gate.get("allowed"):
        return {
            "ok": False,
            "generation_invoked": False,
            "quoted_usd": quote,
            "blocker": gate.get("reason"),
        }
    provider = FalFluxSchnellImageProvider()
    previous = os.environ.get("NOVA_CREATIVE_ACCEPTANCE_LIVE_ENABLED")
    os.environ["NOVA_CREATIVE_ACCEPTANCE_LIVE_ENABLED"] = "true"
    try:
        reference_url = _upload_reference(reference_path)
        submitted = provider._request_json(
            "POST",
            "https://queue.fal.run/" + KLEIN_EDIT_MODEL,
            payload={
                "prompt": CARTOON_CORRECTION_PROMPT,
                "image_urls": [reference_url],
                "image_size": "portrait_16_9",
                "num_images": 1,
                "enable_prompt_expansion": False,
                "enable_safety_checker": True,
                "output_format": "png",
                "seed": 2901,
            },
        )
        result = provider._await_result(submitted)
        image = provider._first_image(result)
        saved = _download_corrected(str(image.get("url") or ""))
    except FalFluxSchnellError as exc:
        return {
            "ok": False,
            "generation_invoked": True,
            "quoted_usd": quote,
            "blocker": str(exc),
            "retry_allowed": bool(allow_retry),
        }
    finally:
        if previous is None:
            os.environ.pop("NOVA_CREATIVE_ACCEPTANCE_LIVE_ENABLED", None)
        else:
            os.environ["NOVA_CREATIVE_ACCEPTANCE_LIVE_ENABLED"] = previous
    return {
        "ok": True,
        "generation_invoked": True,
        "quoted_usd": quote,
        "model": KLEIN_EDIT_MODEL,
        "request_id": submitted.get("request_id") or result.get("request_id"),
        "reference_checksum_sha256": hashlib.sha256(reference_path.read_bytes()).hexdigest(),
        "url": saved["url"],
        "checksum_sha256": saved["checksum_sha256"],
        "width": image.get("width"),
        "height": image.get("height"),
        "prompt": CARTOON_CORRECTION_PROMPT,
        "genuine_generation": True,
        "owner_visual_review": "pending",
        "acceptance_live_restored_off": True,
    }


def _download_corrected(url: str) -> dict[str, str]:
    parsed = urllib.parse.urlsplit(url)
    host = parsed.netloc.lower()
    if parsed.scheme != "https" or not any(host == item or host.endswith("." + item) for item in ALLOWED_DOWNLOAD_HOSTS):
        raise FalFluxSchnellError("Corrected still returned an untrusted image URL.")
    req = urllib.request.Request(url, method="GET")
    with urllib.request.build_opener(_NoRedirect()).open(req, timeout=45) as response:
        binary = response.read()
    if len(binary) < 32 or len(binary) > 12 * 1024 * 1024:
        raise FalFluxSchnellError("Corrected still size was rejected.")
    root, prefix = _creative_media_root_and_prefix()
    root.mkdir(parents=True, exist_ok=True)
    filename = f"nova-cartoon-corrected-{uuid.uuid4().hex}.png"
    path = Path(root) / filename
    path.write_bytes(binary)
    return {"url": f"{prefix}/{filename}", "checksum_sha256": hashlib.sha256(binary).hexdigest(), "path": str(path)}


def record_acceptance_for_enterprise(report: dict[str, Any], organization_id: str = "AMICOR-DEFAULT") -> dict[str, Any]:
    from app.core.nova.creative_studio.creative_ops_report import store_creative_ops_report

    return store_creative_ops_report(organization_id, report)
