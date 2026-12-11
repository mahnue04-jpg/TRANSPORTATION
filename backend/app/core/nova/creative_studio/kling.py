"""Kling 2.5 Turbo through fal's durable queue; owner activation required."""
from __future__ import annotations

import base64
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from decimal import Decimal, InvalidOperation

from app.core.nova.creative_studio.flags import video_provider_live_enabled
from app.core.nova.creative_studio.providers import (
    AVAILABLE, CONFIG_REQUIRED, DISABLED, ERROR, ProviderStatus, RunwayVideoProvider,
)

MODEL = "fal-ai/kling-video/v2.5-turbo/pro/image-to-video"
QUEUE = "https://queue.fal.run/"
TOKEN_PREFIX = "fal-kling25:"


class _SafeKlingError(RuntimeError):
    """Only fixed, application-owned messages may reach the UI."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class FalKlingVideoProvider(RunwayVideoProvider):
    """Reuse local media encoding/storage; never use the Runway API."""
    provider_id = "fal_kling_video"

    def _key(self):
        return str(os.getenv("FAL_KEY") or "").strip()

    def status(self):
        if not self._key():
            return ProviderStatus(self.provider_id, "video", CONFIG_REQUIRED,
                                  "Connect a funded fal account to enable Kling video.", False)
        if not video_provider_live_enabled():
            return ProviderStatus(self.provider_id, "video", DISABLED,
                                  "Kling is configured; owner activation is required.", True)
        return ProviderStatus(self.provider_id, "video", AVAILABLE,
                              "Nova Studio Kling video generation is available.", True)

    def _request_json(self, method, url, *, payload=None):
        parsed = urllib.parse.urlsplit(url)
        if parsed.scheme != "https" or parsed.netloc != "queue.fal.run":
            raise _SafeKlingError("Invalid fal queue URL.")
        req = urllib.request.Request(url, method=method,
            data=json.dumps(payload).encode() if payload is not None else None,
            headers={"Authorization": f"Key {self._key()}", "Content-Type": "application/json",
                     "X-Fal-No-Retry": "1", "x-app-fal-disable-fallback": "true"})
        try:
            with urllib.request.build_opener(_NoRedirect()).open(req, timeout=45) as response:
                return json.loads(response.read().decode())
        except urllib.error.HTTPError as exc:
            # Provider bodies may echo input or credentials; don't expose them.
            reasons = {401: "fal API key was rejected", 402: "fal account needs credits",
                       403: "fal access denied; check account permissions or funding",
                       422: "Kling rejected the scene input", 429: "fal is rate limiting requests"}
            raise _SafeKlingError(reasons.get(exc.code, f"fal request failed (HTTP {exc.code})")) from None
        except (urllib.error.URLError, TimeoutError):
            raise _SafeKlingError("fal connection interrupted; do not resubmit until queue usage is checked.") from None

    def _first_shot_price(self, max_cost_usd):
        """Check current account pricing immediately before a controlled POST.

        This is a submission price guard, not a provider billing guarantee.
        Unknown pricing, billing units, or limits must never authorize spend.
        No redirects, generated media, account purchases, or balance guesses.
        """
        try:
            if isinstance(max_cost_usd, bool):
                raise ValueError
            limit = Decimal(str(max_cost_usd))
            if not limit.is_finite() or not Decimal('0') < limit <= Decimal('1'):
                raise ValueError
        except (InvalidOperation, ValueError, TypeError):
            raise _SafeKlingError("An explicit five-second spending limit of at most $1 is required.") from None
        url = 'https://api.fal.ai/v1/models/pricing?' + urllib.parse.urlencode({'endpoint_id': MODEL})
        req = urllib.request.Request(url, method='GET', headers={
            'Authorization': f'Key {self._key()}', 'Accept': 'application/json',
        })
        try:
            with urllib.request.build_opener(_NoRedirect()).open(req, timeout=15) as response:
                data = json.loads(response.read(65537).decode())
            prices = data['prices']
            if not isinstance(prices, list) or len(prices) != 1 or data.get('has_more') is True:
                raise ValueError
            price = prices[0]
            if price['endpoint_id'] != MODEL or price['currency'] != 'USD':
                raise ValueError
            unit = price['unit']
            quantity = {'second': 5, 'seconds': 5, 'video': 1, 'videos': 1}.get(unit)
            if quantity is None or isinstance(price['unit_price'], bool):
                raise ValueError
            unit_price = Decimal(str(price['unit_price']))
            if not unit_price.is_finite() or unit_price <= 0:
                raise ValueError
        except (OSError, ValueError, TypeError, KeyError, InvalidOperation, AttributeError):
            raise _SafeKlingError("Current five-second USD pricing could not be verified. No video request was sent.") from None
        # Divide the short approved limit by 1 or 5 (both exact in decimal),
        # avoiding rounding an unusually precise over-limit rate down to $1.
        if unit_price > limit / quantity:
            raise _SafeKlingError("Current five-second price exceeds the approved spending limit. No video request was sent.")
        total = unit_price * quantity
        return {'endpoint_id': MODEL, 'currency': 'USD', 'unit': unit,
                'unit_price': str(unit_price), 'quantity': quantity,
                'checked_cost_usd': str(total), 'max_cost_usd': str(limit),
                'provider_billing_guaranteed': False}

    def _encode_task(self, response):
        task = {key: response.get(key) for key in ("request_id", "status_url", "response_url")}
        self._validate_task(task)
        return TOKEN_PREFIX + base64.urlsafe_b64encode(json.dumps(task).encode()).decode()

    def _validate_task(self, task):
        request_id = task.get("request_id")
        if not isinstance(request_id, str) or not request_id or len(request_id) > 200:
            raise _SafeKlingError("Missing fal request id.")
        for key in ("status_url", "response_url"):
            value = task.get(key)
            if not isinstance(value, str):
                raise _SafeKlingError("Missing fal queue tracking URL.")
            url = urllib.parse.urlsplit(value)
            if (url.scheme != "https" or url.netloc != "queue.fal.run"
                    or not url.path.startswith("/fal-ai/kling-video/requests/")
                    or request_id not in url.path.split("/")
                    or url.query or url.fragment):
                raise _SafeKlingError("Invalid fal queue tracking URL.")

    def generate(self, *, brief):
        result = {"brief": brief, "url": None, "asset_generated": False,
                  "provider": self.provider_id, "model": MODEL,
                  "duration_seconds": 5, "generation_mode": "image_to_motion",
                  "watermark_free": False}
        state = self.status()
        if state.status != AVAILABLE:
            return dict(result, status=state.status, message=state.message)
        token = str(brief.get("resume_task_id") or "")
        try:
            if token:
                if not token.startswith(TOKEN_PREFIX) or len(token) > 4000:
                    raise _SafeKlingError("This saved task does not belong to Kling.")
                task = json.loads(base64.urlsafe_b64decode(token[len(TOKEN_PREFIX):]))
                self._validate_task(task)
            else:
                image = self._prompt_image_value(brief.get("prompt_image_url"))
                if not image:
                    raise _SafeKlingError("Nova could not load source artwork for Kling.")
                if brief.get('controlled_first_shot') is True:
                    result['submission_price_check'] = self._first_shot_price(brief.get('max_cost_usd'))
                submitted = self._request_json("POST", QUEUE + MODEL, payload={
                    "prompt": str(brief.get("prompt_text") or brief.get("objective") or "Cinematic scene")[:2500],
                    "image_url": image, "duration": "5",
                })
                token = self._encode_task(submitted)
                task = json.loads(base64.urlsafe_b64decode(token[len(TOKEN_PREFIX):]))
                if brief.get("persist_task_before_poll"):
                    return dict(result, status="PROCESSING", task_id=token,
                                message="Kling task submitted; its queue reference is saved.")
            # Queue status timeouts preserve the saved reference rather than resubmit.
            deadline = time.monotonic() + 60
            while time.monotonic() < deadline:
                try:
                    status = self._request_json("GET", task["status_url"])
                except RuntimeError:
                    return dict(result, status="PROCESSING", task_id=token,
                                message="Kling queue could not be checked; retry checking the saved task.")
                if status.get("status") == "COMPLETED":
                    if status.get("error"):
                        return dict(result, status=ERROR, task_id=token,
                                    message="Kling generation failed. Review fal usage before starting another shot.")
                    try:
                        output = self._request_json("GET", task["response_url"])
                        url = (output.get("video") or {}).get("url")
                        if not isinstance(url, str) or not url.startswith("https://"):
                            raise ValueError("Kling returned no video output.")
                        saved = self._save_remote_video(url)
                    except Exception:
                        return dict(result, status="PROCESSING", task_id=token,
                                    message="Kling output is not saved yet; retry the same task to recover it.")
                    # Keep fal CDN URL for chained lipsync when local data-URI
                    # payloads would exceed transport limits.
                    return dict(
                        result,
                        status="GENERATED",
                        task_id=token,
                        url=saved,
                        provider_source_url=url,
                        asset_generated=True,
                        message="Kling motion clip generated and saved.",
                    )
                if status.get("status") not in {"IN_QUEUE", "IN_PROGRESS"}:
                    return dict(result, status="PROCESSING", task_id=token,
                                message="Kling returned an unfamiliar queue state; keep this task for review.")
                time.sleep(5)
            return dict(result, status="PROCESSING", task_id=token,
                        message="Kling is generating; continue checking this saved task.")
        except _SafeKlingError as exc:
            reason = str(exc).rstrip(".")
            return dict(result, status=ERROR, task_id=token or None,
                        message=f"Kling request failed: {reason}. Check fal usage before retrying.")
        except (RuntimeError, ValueError, TypeError, KeyError):
            return dict(result, status=ERROR, task_id=token or None,
                        message="Kling request could not proceed. Check fal key, funding, input and queue usage before retrying.")


LIPSYNC_MODEL = "fal-ai/kling-video/lipsync/audio-to-video"
LIPSYNC_TOKEN_PREFIX = "fal-kling-lipsync:"


class FalKlingLipSyncProvider(FalKlingVideoProvider):
    """Apply narration to an existing presenter clip without Render-side encoding."""
    provider_id = "fal_kling_lipsync"

    def _public_media_url(self, value):
        raw = str(value or "").strip()
        if raw.startswith("https://"):
            return raw
        if raw.startswith("data:audio/") or raw.startswith("data:video/"):
            return raw
        # Prefer inline data URIs for local Creative Studio media when no public
        # base URL is configured (cloud-agent / offline hosts).
        local_path = None
        try:
            from app.core.nova.creative_studio.providers import _resolve_creative_media_url

            local_path = _resolve_creative_media_url(raw)
        except Exception:
            local_path = None
        if local_path is not None and local_path.is_file():
            try:
                data = local_path.read_bytes()
            except OSError:
                data = b""
            # Prefer inline data URIs for audio and modest clips; large MP4s
            # should pass provider_source_url (fal CDN) instead.
            if data and len(data) <= 20 * 1024 * 1024:
                suffix = local_path.suffix.lower()
                mime = {
                    ".wav": "audio/wav",
                    ".mp3": "audio/mpeg",
                    ".m4a": "audio/mp4",
                    ".mp4": "video/mp4",
                    ".webm": "video/webm",
                }.get(suffix)
                if mime:
                    return f"data:{mime};base64,{base64.b64encode(data).decode('ascii')}"
        if raw.startswith("/"):
            base = str(
                os.getenv("AMICOR_PUBLIC_URL")
                or os.getenv("RENDER_EXTERNAL_URL")
                or ""
            ).strip().rstrip("/")
            if base.startswith("https://"):
                return base + raw
        return None

    def _encode_lipsync_task(self, response):
        task = {key: response.get(key) for key in ("request_id", "status_url", "response_url")}
        self._validate_task(task)
        return LIPSYNC_TOKEN_PREFIX + base64.urlsafe_b64encode(json.dumps(task).encode()).decode()

    def _decode_lipsync_task(self, token):
        if not token.startswith(LIPSYNC_TOKEN_PREFIX) or len(token) > 4000:
            raise _SafeKlingError("This saved task does not belong to Kling LipSync.")
        task = json.loads(base64.urlsafe_b64decode(token[len(LIPSYNC_TOKEN_PREFIX):]))
        self._validate_task(task)
        return task

    def generate_lipsync(self, *, video_url, audio_url, resume_task_id=None):
        result = {
            "url": None,
            "asset_generated": False,
            "provider": self.provider_id,
            "model": LIPSYNC_MODEL,
            "generation_mode": "audio_to_video_lipsync",
            "watermark_free": False,
        }
        state = self.status()
        if state.status != AVAILABLE:
            return dict(result, status=state.status, message=state.message)

        video = self._public_media_url(video_url)
        audio = self._public_media_url(audio_url)
        if not video or not audio:
            return dict(
                result,
                status=ERROR,
                message="Nova could not expose the presenter video and narration to Kling LipSync.",
            )

        token = str(resume_task_id or "").strip()
        try:
            if token:
                task = self._decode_lipsync_task(token)
            else:
                submitted = self._request_json("POST", QUEUE + LIPSYNC_MODEL, payload={
                    "video_url": video,
                    "audio_url": audio,
                })
                token = self._encode_lipsync_task(submitted)
                task = self._decode_lipsync_task(token)

            deadline = time.monotonic() + 75
            while time.monotonic() < deadline:
                status = self._request_json("GET", task["status_url"])
                provider_state = str(status.get("status") or "").upper()
                if provider_state == "COMPLETED":
                    if status.get("error"):
                        return dict(
                            result,
                            status=ERROR,
                            task_id=token,
                            message="Kling LipSync generation failed. Review fal usage before retrying.",
                        )
                    output = self._request_json("GET", task["response_url"])
                    url = (output.get("video") or {}).get("url")
                    if not isinstance(url, str) or not url.startswith("https://"):
                        return dict(
                            result,
                            status=ERROR,
                            task_id=token,
                            message="Kling LipSync completed but returned no video output.",
                        )
                    saved = self._save_remote_video(url)
                    return dict(
                        result,
                        status="GENERATED",
                        task_id=token,
                        url=saved,
                        provider_source_url=url,
                        asset_generated=True,
                        message="Kling LipSync presenter generated and saved.",
                    )
                if provider_state not in {"IN_QUEUE", "IN_PROGRESS"}:
                    return dict(
                        result,
                        status="PROCESSING",
                        task_id=token,
                        message="Kling LipSync returned an unfamiliar queue state; keep the saved task for review.",
                    )
                time.sleep(5)

            return dict(
                result,
                status="PROCESSING",
                task_id=token,
                message="Kling LipSync is still generating; resume this saved task instead of submitting another.",
            )
        except _SafeKlingError as exc:
            return dict(
                result,
                status=ERROR,
                task_id=token or None,
                message=f"Kling LipSync request failed: {str(exc).rstrip('.')}.",
            )
        except (RuntimeError, ValueError, TypeError, KeyError, json.JSONDecodeError):
            return dict(
                result,
                status=ERROR,
                task_id=token or None,
                message="Kling LipSync could not proceed. Keep the saved task and review fal usage before retrying.",
            )


# Kling AI Avatar v2 Standard takes a verified presenter image and prerecorded
# audio. Keep it separate from local montage and from 5s image-to-motion routes.
AVATAR_MODEL = "fal-ai/kling-video/ai-avatar/v2/standard"
AVATAR_TOKEN_PREFIX = "fal-kling-avatar-v2:"


def _avatar_block_reason(message: str) -> str:
    """Map the fixed local error text to a blocker. Never inspect provider bodies."""
    text = str(message or "").lower()
    if "api key was rejected" in text:
        return "invalid_credential"
    if "access denied" in text:
        return "authorization"
    if "presenter image" in text or "narration" in text or "accessible to fal" in text:
        return "missing_media"
    return "provider_error"


class FalKlingAvatarProvider(FalKlingLipSyncProvider):
    """Owner-gated, queued talking-avatar generation; no implicit paid calls."""

    provider_id = "fal_kling_avatar_v2"

    def status(self):
        """Require the Kling flags even when the selected video provider is Runway.

        FalKlingVideoProvider.status follows the selected video provider. With the
        default Runway selection, a Runway live flag would otherwise mark this
        paid avatar adapter available. This check does not contact fal.
        """
        if not self._key():
            return ProviderStatus(
                self.provider_id,
                "talking_avatar",
                CONFIG_REQUIRED,
                "FAL_KEY is missing. Kling avatar did not send a request.",
                False,
            )
        video_on = str(os.getenv("NOVA_CREATIVE_VIDEO_LIVE_ENABLED") or "").strip().lower() in {"1", "true", "yes", "on"}
        kling_on = str(os.getenv("NOVA_CREATIVE_KLING_LIVE_ENABLED") or "").strip().lower() in {"1", "true", "yes", "on"}
        if not (video_on and kling_on):
            return ProviderStatus(
                self.provider_id,
                "talking_avatar",
                DISABLED,
                "Kling avatar stays off until NOVA_CREATIVE_VIDEO_LIVE_ENABLED and NOVA_CREATIVE_KLING_LIVE_ENABLED are both on. A Runway live flag does not turn this adapter on.",
                True,
            )
        return ProviderStatus(
            self.provider_id,
            "talking_avatar",
            AVAILABLE,
            "Kling avatar flags are on. This status check did not submit a job.",
            True,
        )

    def _validate_task(self, task):
        """fal tracks endpoint jobs under the owner/app, not the model path."""
        request_id = task.get("request_id")
        if not isinstance(request_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,200}", request_id):
            raise _SafeKlingError("Missing fal avatar request id.")
        base = "/fal-ai/kling-video/requests/" + request_id
        for key in ("status_url", "response_url"):
            value = task.get(key)
            if not isinstance(value, str):
                raise _SafeKlingError("Missing fal avatar queue tracking URL.")
            url = urllib.parse.urlsplit(value)
            if (url.scheme != "https" or url.netloc != "queue.fal.run"
                    or url.path != base + ("/status" if key == "status_url" else "")
                    or url.query or url.fragment):
                raise _SafeKlingError("Invalid fal avatar queue tracking URL.")

    @staticmethod
    def validate_avatar_input(*, image_url, audio_url, prompt=""):
        image = str(image_url or "").strip()
        audio = str(audio_url or "").strip()
        # Fal's API accepts hosted URLs or base64 image/audio URIs.
        if not (image.startswith("https://") or image.startswith("data:image/")):
            raise _SafeKlingError("Approved presenter image must be accessible to fal.")
        if not (audio.startswith("https://") or audio.startswith("data:audio/")):
            raise _SafeKlingError("Approved narration must be accessible to fal.")
        return {
            "image_url": image,
            "audio_url": audio,
            "prompt": str(prompt or "Natural business presenter speaking to camera")[:1200],
            "enable_safety_checker": True,
        }

    def generate_avatar(self, *, image_url, audio_url, prompt="", resume_task_id=None,
                        persist_task_before_poll=True):
        result = {"provider": self.provider_id, "model": AVATAR_MODEL,
                  "asset_generated": False, "url": None,
                  "generation_mode": "talking_avatar", "watermark_free": False}
        state = self.status()
        token = str(resume_task_id or "").strip()
        # Turning paid generation off must not strand a previously saved task.
        # A valid resume token permits GET-only recovery while a key is present.
        if state.status != AVAILABLE and (not token or not self._key()):
            reason = "credential_missing" if not state.configured else "live_flag_off"
            return dict(result, status=state.status, message=state.message, block_reason=reason)
        task_validated = False
        submission_attempted = False
        request_id = None
        try:
            if token:
                if not token.startswith(AVATAR_TOKEN_PREFIX) or len(token) > 4000:
                    raise _SafeKlingError("This saved task does not belong to Kling AI Avatar.")
                task = json.loads(base64.urlsafe_b64decode(token[len(AVATAR_TOKEN_PREFIX):]))
                self._validate_task(task)
                task_validated = True
                request_id = task["request_id"]
            else:
                payload = self.validate_avatar_input(
                    image_url=image_url, audio_url=audio_url, prompt=prompt)
                submission_attempted = True
                submitted = self._request_json("POST", QUEUE + AVATAR_MODEL, payload=payload)
                task = {key: submitted.get(key) for key in
                        ("request_id", "status_url", "response_url")}
                self._validate_task(task)
                task_validated = True
                request_id = task["request_id"]
                token = AVATAR_TOKEN_PREFIX + base64.urlsafe_b64encode(
                    json.dumps(task).encode()).decode()
                if persist_task_before_poll:
                    return dict(result, status="PROCESSING", task_id=token,
                                message="Kling avatar task queued; save the reference before polling.")
            deadline = time.monotonic() + 60
            while time.monotonic() < deadline:
                status = self._request_json("GET", task["status_url"])
                stage = str(status.get("status") or "").upper()
                if stage == "COMPLETED":
                    if status.get("error"):
                        return dict(result, status=ERROR, task_id=token,
                                    message="Kling avatar failed; inspect fal usage before retrying.")
                    output = self._request_json("GET", task["response_url"])
                    url = (output.get("video") or {}).get("url")
                    if not isinstance(url, str) or not url.startswith("https://"):
                        return dict(result, status=ERROR, task_id=token,
                                    message="Kling avatar returned no video.")
                    saved = self._save_remote_video(url)
                    return dict(result, status="GENERATED", task_id=token,
                                asset_generated=True, url=saved,
                                message="Kling avatar video saved for owner review.")
                if stage not in {"IN_QUEUE", "IN_PROGRESS"}:
                    return dict(result, status="PROCESSING", task_id=token,
                                message="Keep saved avatar task for status review.")
                time.sleep(5)
            return dict(result, status="PROCESSING", task_id=token,
                        message="Kling avatar still processing; resume existing request.")
        except _SafeKlingError as exc:
            if task_validated and token:
                return dict(result, status="PROCESSING", task_id=token, request_id=request_id,
                            can_resubmit=False,
                            message="Avatar status or download was interrupted. Resume the saved task; no replacement was submitted.")
            message = str(exc)
            return dict(
                result,
                status=ERROR,
                task_id=None,
                can_resubmit=False,
                submission_uncertain=submission_attempted,
                block_reason=_avatar_block_reason(message),
                message=message,
            )
        except (RuntimeError, ValueError, TypeError, KeyError, OSError, AttributeError):
            if task_validated and token:
                return dict(result, status="PROCESSING", task_id=token, request_id=request_id,
                            can_resubmit=False,
                            message="Avatar status or download was interrupted. Resume the saved task; no replacement was submitted.")
            return dict(result, status=ERROR, task_id=None, can_resubmit=False,
                        submission_uncertain=submission_attempted,
                        message=("Avatar submission could not be confirmed. Check fal request history before starting another render."
                                 if submission_attempted else
                                 "Kling avatar input or saved task is invalid. No new request was submitted."))
