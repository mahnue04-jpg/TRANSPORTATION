"""Grok realtime speech-to-speech session helpers + ephemeral client secrets.

Docs:
- https://docs.x.ai/developers/model-capabilities/audio/speech-to-speech
- https://docs.x.ai/developers/model-capabilities/audio/ephemeral-tokens

Browser clients must use short-lived secrets. Long-lived XAI_API_KEY stays server-side.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Any

from app.core.nova.voice.flags import grok_voice_live_enabled, require_mic_consent_copy
from app.core.nova.voice.pricing import estimate_cost_usd
from app.core.nova.voice.provider_base import STSSessionFactory

REALTIME_WS = "wss://api.x.ai/v1/realtime?model=grok-voice-latest"
CLIENT_SECRETS_URL = "https://api.x.ai/v1/realtime/client_secrets"


class GrokRealtimeSessionFactory(STSSessionFactory):
    provider_id = "grok_sts"

    def status(self) -> dict[str, Any]:
        key = bool(str(os.getenv("XAI_API_KEY") or "").strip())
        live = grok_voice_live_enabled()
        return {
            "provider": self.provider_id,
            "configured": key,
            "live_enabled": live,
            "can_open_session": live,
            "websocket_url": REALTIME_WS,
            "supports": {
                "server_vad": True,
                "push_to_talk": True,
                "interruption_barge_in": True,
                "session_recovery": "reconnect_with_new_ephemeral_token",
                "multilingual": True,
            },
            "privacy": require_mic_consent_copy(),
            "message": (
                "Grok STS ready for ephemeral client sessions."
                if live
                else "Grok STS catalogued only — no realtime sessions without owner spend approval."
            ),
        }

    def session_update_template(
        self,
        *,
        voice: str = "eve",
        instructions: str = "You are AMICOR Nova's helpful voice agent.",
        push_to_talk: bool = False,
    ) -> dict[str, Any]:
        turn = None if push_to_talk else {"type": "server_vad"}
        return {
            "type": "session.update",
            "session": {
                "voice": voice,
                "instructions": instructions,
                "turn_detection": turn,
                "audio": {
                    "input": {
                        "transcription": {"model": "grok-transcribe"},
                    }
                },
            },
        }

    def create_ephemeral_client_secret(self) -> dict[str, Any]:
        st = self.status()
        estimate = estimate_cost_usd(mode="sts", duration_seconds=60.0, text_input_items=1)
        if not st["can_open_session"]:
            return {
                "status": "BLOCKED",
                "submitted": False,
                "cost_estimate_per_minute_session": estimate,
                "message": st["message"],
                "privacy": require_mic_consent_copy(),
            }
        key = str(os.getenv("XAI_API_KEY") or "").strip()
        req = urllib.request.Request(
            CLIENT_SECRETS_URL,
            method="POST",
            data=b"{}",
            headers={
                "Authorization": f"Bearer {key}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                payload = json.loads(resp.read().decode())
        except urllib.error.HTTPError as exc:
            return {
                "status": "ERROR",
                "http_status": exc.code,
                "message": f"Ephemeral secret HTTP {exc.code}",
            }
        # Never log the secret value in diagnostics.
        secret = payload.get("client_secret") or payload.get("value") or payload.get("secret")
        return {
            "status": "OK",
            "submitted": True,
            "websocket_url": REALTIME_WS,
            "client_secret_present": bool(secret),
            "expires_at": payload.get("expires_at"),
            "browser_protocol_hint": "sec-websocket-protocol: xai-client-secret.<token>",
            "session_update": self.session_update_template(),
            "privacy": require_mic_consent_copy(),
            "cost_estimate_per_minute_session": estimate,
            # Return secret only to the calling server route — do not embed in static assets.
            "client_secret": secret,
        }
