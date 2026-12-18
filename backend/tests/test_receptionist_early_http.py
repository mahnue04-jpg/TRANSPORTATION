"""The port answers before Uvicorn imports the Nova package."""

from __future__ import annotations

import os
import socket
import subprocess
import sys
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from app.receptionist_early_http import (
    FALLBACK_TWIML,
    open_listening_socket,
    start_fallback_acceptor,
    stop_fallback_acceptor,
)
from app.receptionist_runtime import FALLBACK_TWIML as RUNTIME_FALLBACK
from app.receptionist_signature import compute_twilio_signature

TOKEN = "rose-garden-test-token"
PUBLIC = "https://nova-receptionist-staging-h799.onrender.com"


def _cycle(monkeypatch):
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", TOKEN)
    monkeypatch.setenv("AMICOR_PUBLIC_URL", PUBLIC)
    sock = open_listening_socket("127.0.0.1", 0)
    port = sock.getsockname()[1]
    thread, stop = start_fallback_acceptor(sock)
    try:
        with urlopen(f"http://127.0.0.1:{port}/api/health/live", timeout=3) as response:
            body = response.read().decode()
            assert response.status == 200
            assert '"voice_ready":false' in body
        webhook = PUBLIC + "/api/nova/growth-agent/voice/twilio/webhook"
        params = {"CallSid": "CAearly", "From": "+16128070683", "To": "+17633437114"}
        signature = compute_twilio_signature(url=webhook, params=params, auth_token=TOKEN)
        form = urlencode(params).encode()
        request = Request(
            f"http://127.0.0.1:{port}/api/nova/growth-agent/voice/twilio/webhook",
            data=form,
            method="POST",
            headers={
                "Content-Type": "application/x-www-form-urlencoded",
                "X-Twilio-Signature": signature,
                "Host": "nova-receptionist-staging-h799.onrender.com",
            },
        )
        with urlopen(request, timeout=3) as response:
            payload = response.read().decode()
            assert response.status == 200
            assert payload == FALLBACK_TWIML
            assert "<Connect" not in payload
        unsigned = Request(
            f"http://127.0.0.1:{port}/api/nova/growth-agent/voice/twilio/webhook",
            data=form,
            method="POST",
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        try:
            urlopen(unsigned, timeout=3)
            raise AssertionError("unsigned webhook was accepted")
        except HTTPError as exc:
            assert exc.code == 401
            assert b"<Reject" in exc.read()
    finally:
        stop_fallback_acceptor(thread, stop)
        sock.close()


def test_early_listener_answers_three_cold_starts(monkeypatch):
    assert FALLBACK_TWIML == RUNTIME_FALLBACK
    for _ in range(3):
        _cycle(monkeypatch)


def test_voice_import_does_not_load_the_nova_platform():
    completed = subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys,time; start=time.perf_counter(); "
            "import app.core.nova.growth_agent.voice.live_controls; "
            "elapsed=time.perf_counter()-start; "
            "assert 'app.core.nova.router' not in sys.modules, 'platform loaded'; "
            "assert elapsed < 3.0, elapsed",
        ],
        cwd=os.path.dirname(os.path.dirname(__file__)),
        check=False,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert completed.returncode == 0, completed.stderr[-800:]


def test_prepared_twiml_bin_is_the_approved_unavailable_message():
    bin_path = os.path.join(
        os.path.dirname(os.path.dirname(__file__)),
        "app",
        "rose_garden_unavailable_twiml.xml",
    )
    prepared = open(bin_path, encoding="utf-8").read()
    assert prepared == FALLBACK_TWIML
    assert "<Hangup" in prepared
    assert "<Connect" not in prepared
    assert "<Stream" not in prepared
    early_source = open(
        os.path.join(os.path.dirname(os.path.dirname(__file__)), "app", "receptionist_early_http.py"),
        encoding="utf-8",
    ).read()
    assert "openai" not in early_source.lower()
    assert "reserve_attempt" not in early_source


def test_shutdown_closes_the_early_port(monkeypatch):
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", TOKEN)
    sock = open_listening_socket("127.0.0.1", 0)
    port = sock.getsockname()[1]
    thread, stop = start_fallback_acceptor(sock)
    stop_fallback_acceptor(thread, stop)
    sock.close()
    probe = socket.socket()
    probe.settimeout(1)
    try:
        refused = False
        try:
            probe.connect(("127.0.0.1", port))
        except OSError:
            refused = True
        assert refused
    finally:
        probe.close()
