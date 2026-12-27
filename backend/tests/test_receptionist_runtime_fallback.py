"""Fallback TwiML while the dedicated receptionist runtime is not ready."""

from __future__ import annotations

import asyncio
import os
from urllib.parse import urlencode

import pytest
from starlette.requests import Request

os.environ.setdefault("NOVA_GROWTH_AGENT_ENABLED", "true")

from app.core.nova.growth_agent.voice.media_stream_session import clear_session_registry
from app.core.nova.growth_agent.voice.runtime_gate import (
    set_voice_runtime_ready,
    voice_runtime_ready,
)
from app.core.nova.growth_agent.voice.twilio_signature import compute_twilio_signature
from app.receptionist_runtime import (
    FALLBACK_TWIML,
    fallback_webhook_response,
    shutdown_voice_runtime,
)

PUBLIC = "https://nova-receptionist-staging-h799.onrender.com"
WEBHOOK = PUBLIC + "/api/nova/growth-agent/voice/twilio/webhook"
TOKEN = "rose-garden-test-token"


def _request(body: bytes, signature: str) -> Request:
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "https",
        "path": "/api/nova/growth-agent/voice/twilio/webhook",
        "raw_path": b"/api/nova/growth-agent/voice/twilio/webhook",
        "query_string": b"",
        "headers": [
            (b"host", b"nova-receptionist-staging-h799.onrender.com"),
            (b"content-type", b"application/x-www-form-urlencoded"),
            (b"content-length", str(len(body)).encode()),
            (b"x-twilio-signature", signature.encode()),
        ],
        "client": ("54.158.78.238", 0),
        "server": ("nova-receptionist-staging-h799.onrender.com", 443),
    }

    async def receive():
        return {"type": "http.request", "body": body, "more_body": False}

    return Request(scope, receive)


def _params() -> dict[str, str]:
    return {
        "CallSid": "CAfallback",
        "From": "+16128070683",
        "To": "+17633437114",
        "CallStatus": "ringing",
    }


@pytest.fixture(autouse=True)
def _restore_ready():
    set_voice_runtime_ready(True)
    yield
    set_voice_runtime_ready(True)


def test_unsigned_fallback_is_rejected(monkeypatch):
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", TOKEN)
    monkeypatch.setenv("AMICOR_PUBLIC_URL", PUBLIC)
    set_voice_runtime_ready(False)
    response = asyncio.run(fallback_webhook_response(_request(urlencode(_params()).encode(), "")))
    assert response.status_code == 401
    assert "<Connect" not in response.body.decode()


def test_signed_fallback_does_not_open_a_stream_or_consume_ready(monkeypatch):
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", TOKEN)
    monkeypatch.setenv("AMICOR_PUBLIC_URL", PUBLIC)
    set_voice_runtime_ready(False)
    params = _params()
    signature = compute_twilio_signature(url=WEBHOOK, params=params, auth_token=TOKEN)
    response = asyncio.run(
        fallback_webhook_response(_request(urlencode(params).encode(), signature))
    )
    body = response.body.decode()
    assert response.status_code == 200
    assert body == FALLBACK_TWIML
    assert "<Hangup" in body
    assert "<Connect" not in body
    assert "both_tracks" not in body
    assert voice_runtime_ready() is False


def test_runtime_module_does_not_import_nova():
    import subprocess
    import sys

    completed = subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys,time; start=time.perf_counter(); import app.receptionist_runtime; "
            "elapsed=time.perf_counter()-start; "
            "assert 'app.core.nova' not in sys.modules; "
            "assert elapsed < 2.0, elapsed",
        ],
        cwd=os.path.dirname(os.path.dirname(__file__)),
        check=False,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert completed.returncode == 0, completed.stderr[-500:]


def test_shutdown_clears_sessions_and_closes_the_gate(monkeypatch):
    cleared = []
    monkeypatch.setattr(
        "app.receptionist_runtime.clear_session_registry",
        lambda: cleared.append("cleared"),
    )
    set_voice_runtime_ready(True)
    shutdown_voice_runtime()
    assert cleared == ["cleared"]
    assert voice_runtime_ready() is False
    clear_session_registry()
