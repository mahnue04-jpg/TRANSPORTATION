"""fal FLUX Schnell still-image adapter for owner-authorized acceptance only.

Billable submits are refused unless prepaid balance is verified, the cumulative
$6 ceiling has room, and acceptance live generation is explicitly scoped on.
No automatic retries. Secrets are never returned.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from typing import Any

from app.core.nova.creative_studio.providers import (
    AVAILABLE,
    CONFIG_REQUIRED,
    DISABLED,
    ERROR,
    ProviderStatus,
    _creative_media_root_and_prefix,
)

MODEL = "fal-ai/flux/schnell"
QUEUE = "https://queue.fal.run/"
IMAGE_SIZE = "portrait_16_9"
STILL_WIDTH = 576
STILL_HEIGHT = 1024
ALLOWED_DOWNLOAD_HOSTS = ("fal.media", "v3.fal.media", "v3b.fal.media", "storage.googleapis.com")


class FalFluxSchnellError(RuntimeError):
    """Fixed application-owned messages only."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class FalFluxSchnellImageProvider:
    provider_id = "fal_flux_schnell"

    def _key(self) -> str:
        return str(os.getenv("FAL_KEY") or "").strip()

    def acceptance_live_enabled(self) -> bool:
        return str(os.getenv("NOVA_CREATIVE_ACCEPTANCE_LIVE_ENABLED") or "").strip().lower() in {
            "1",
            "true",
            "yes",
            "on",
        }

    def status(self) -> ProviderStatus:
        if not self._key():
            return ProviderStatus(
                self.provider_id,
                "image",
                CONFIG_REQUIRED,
                "Connect the existing fal credential to enable FLUX Schnell stills.",
                False,
            )
        if not self.acceptance_live_enabled():
            return ProviderStatus(
                self.provider_id,
                "image",
                DISABLED,
                "FLUX Schnell is wired for acceptance only and stays OFF until a verified prepaid balance and owner ceiling are present.",
                True,
            )
        return ProviderStatus(
            self.provider_id,
            "image",
            AVAILABLE,
            "FLUX Schnell acceptance stills are available.",
            True,
        )

    def generate(self, *, prompt: str, aspect_ratio: str = "9:16", seed: int | None = None) -> dict[str, Any]:
        st = self.status()
        if st.status != AVAILABLE:
            return {
                "status": st.status,
                "message": st.message,
                "prompt": prompt,
                "aspect_ratio": aspect_ratio,
                "url": None,
                "asset_generated": False,
                "provider": self.provider_id,
                "model": MODEL,
                "genuine_generation": False,
            }
        from app.core.nova.creative_studio.provider_acceptance import assert_acceptance_spend_allowed

        gate = assert_acceptance_spend_allowed(estimated_usd=0.003)
        if not gate.get("allowed"):
            return {
                "status": DISABLED,
                "message": gate.get("reason") or "Acceptance spend is blocked.",
                "prompt": prompt,
                "aspect_ratio": aspect_ratio,
                "url": None,
                "asset_generated": False,
                "provider": self.provider_id,
                "model": MODEL,
                "genuine_generation": False,
                "billing_http": gate.get("billing_http"),
            }
        try:
            submitted = self._request_json(
                "POST",
                QUEUE + MODEL,
                payload={
                    "prompt": prompt,
                    "image_size": IMAGE_SIZE,
                    "num_images": 1,
                    "num_inference_steps": 4,
                    "enable_safety_checker": True,
                    "output_format": "png",
                    **({"seed": int(seed)} if seed is not None else {}),
                },
            )
            result = self._await_result(submitted)
            image = self._first_image(result)
            saved = self._download_image(str(image.get("url") or ""))
        except FalFluxSchnellError as exc:
            return {
                "status": ERROR,
                "message": str(exc),
                "prompt": prompt,
                "aspect_ratio": aspect_ratio,
                "url": None,
                "asset_generated": False,
                "provider": self.provider_id,
                "model": MODEL,
                "genuine_generation": False,
            }
        return {
            "status": "GENERATED",
            "message": "FLUX Schnell still generated for acceptance review.",
            "prompt": prompt,
            "aspect_ratio": aspect_ratio,
            "url": saved["url"],
            "asset_generated": True,
            "provider": self.provider_id,
            "model": MODEL,
            "request_id": submitted.get("request_id") or result.get("request_id"),
            "width": image.get("width") or STILL_WIDTH,
            "height": image.get("height") or STILL_HEIGHT,
            "checksum_sha256": saved["checksum_sha256"],
            "genuine_generation": True,
            "preview_only": False,
        }

    def _request_json(self, method: str, url: str, *, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        parsed = urllib.parse.urlsplit(url)
        if parsed.scheme != "https" or parsed.netloc != "queue.fal.run":
            raise FalFluxSchnellError("Invalid fal queue URL.")
        req = urllib.request.Request(
            url,
            method=method,
            data=json.dumps(payload).encode() if payload is not None else None,
            headers={"Authorization": f"Key {self._key()}", "Content-Type": "application/json"},
        )
        try:
            with urllib.request.build_opener(_NoRedirect()).open(req, timeout=45) as response:
                return json.loads(response.read().decode())
        except urllib.error.HTTPError as exc:
            reasons = {
                401: "fal API key was rejected",
                402: "fal account needs credits",
                403: "fal access denied; check account permissions or funding",
                422: "FLUX Schnell rejected the still input",
                429: "fal is rate limiting requests",
            }
            raise FalFluxSchnellError(reasons.get(exc.code, f"fal request failed (HTTP {exc.code})")) from None
        except (urllib.error.URLError, TimeoutError):
            raise FalFluxSchnellError("fal connection interrupted; do not resubmit until queue usage is checked.") from None

    def _await_result(self, submitted: dict[str, Any]) -> dict[str, Any]:
        status_url = str(submitted.get("status_url") or "")
        response_url = str(submitted.get("response_url") or "")
        if not status_url or not response_url:
            raise FalFluxSchnellError("fal queue response was missing tracking URLs.")
        for _ in range(30):
            status = self._request_json("GET", status_url)
            state = str(status.get("status") or "")
            if state == "COMPLETED":
                return self._request_json("GET", response_url)
            if state in {"FAILED", "ERROR", "CANCELLED"}:
                raise FalFluxSchnellError("FLUX Schnell acceptance still failed. No automatic retry was submitted.")
            import time

            time.sleep(1)
        raise FalFluxSchnellError("FLUX Schnell acceptance still timed out. No automatic retry was submitted.")

    @staticmethod
    def _first_image(result: dict[str, Any]) -> dict[str, Any]:
        images = result.get("images") if isinstance(result, dict) else None
        if not isinstance(images, list) or not images or not isinstance(images[0], dict):
            raise FalFluxSchnellError("FLUX Schnell returned no image.")
        return images[0]

    def _download_image(self, url: str) -> dict[str, str]:
        parsed = urllib.parse.urlsplit(url)
        host = parsed.netloc.lower()
        if parsed.scheme != "https" or not any(host == item or host.endswith("." + item) for item in ALLOWED_DOWNLOAD_HOSTS):
            raise FalFluxSchnellError("FLUX Schnell returned an untrusted image URL.")
        req = urllib.request.Request(url, method="GET")
        try:
            with urllib.request.build_opener(_NoRedirect()).open(req, timeout=45) as response:
                binary = response.read()
        except Exception as exc:
            raise FalFluxSchnellError("FLUX Schnell image download failed.") from exc
        if len(binary) < 32 or len(binary) > 12 * 1024 * 1024:
            raise FalFluxSchnellError("FLUX Schnell image size was rejected.")
        import hashlib

        root, prefix = _creative_media_root_and_prefix()
        root.mkdir(parents=True, exist_ok=True)
        filename = f"nova-flux-schnell-{uuid.uuid4().hex}.png"
        path = Path(root) / filename
        path.write_bytes(binary)
        return {"url": f"{prefix}/{filename}", "checksum_sha256": hashlib.sha256(binary).hexdigest()}
