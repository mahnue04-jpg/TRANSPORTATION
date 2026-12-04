"""Dedicated Nova receptionist process for staging.

This module does not import the AMICOR platform or the Nova package. Uvicorn
can bind the port before those imports. Until the voice routes and database
reconcile finish, a signed Twilio webhook receives fallback TwiML and does
not reserve a test attempt. Public calling, SMS, and Google Calendar stay off.
"""

from __future__ import annotations

import asyncio
import logging
import os
import threading
import time
from contextlib import asynccontextmanager
from urllib.parse import parse_qs

from fastapi import FastAPI, Request, WebSocket
from fastapi.responses import JSONResponse, PlainTextResponse

from app.receptionist_gate import set_voice_runtime_ready, voice_runtime_ready
from app.receptionist_signature import (
    ReceptionistSignatureError,
    public_request_url,
    validate_receptionist_signature,
)

logger = logging.getLogger("amicor.receptionist.runtime")

FALLBACK_TWIML = (
    '<?xml version="1.0" encoding="UTF-8"?>'
    "<Response>"
    "<Say>Thank you for calling Rose Garden. The receptionist is unavailable right now. "
    "Please call back in a moment.</Say>"
    "<Hangup/>"
    "</Response>"
)
REJECT_TWIML = (
    '<?xml version="1.0" encoding="UTF-8"?><Response><Reject/></Response>'
)

_routes_mounted = False
_preloaded_router = None
_preload_lock = threading.Lock()


def clear_session_registry() -> None:
    """Drop in-memory media sessions. The voice package loads only here."""
    from app.core.nova.growth_agent.voice.media_stream_session import (
        clear_session_registry as _clear,
    )

    _clear()


def shutdown_voice_runtime() -> None:
    """Drop in-memory media sessions and stop admitting live calls."""
    set_voice_runtime_ready(False)
    clear_session_registry()


def _load_receptionist_router():
    from app.core.nova.growth_agent.receptionist_router import router as receptionist_router

    return receptionist_router


def preload_voice_routes():
    """Import the voice routes once. Safe to call from a background thread."""
    global _preloaded_router
    with _preload_lock:
        if _preloaded_router is not None:
            return _preloaded_router
        started = time.perf_counter()
        _preloaded_router = _load_receptionist_router()
        print(
            f"[receptionist-runtime] voice routes imported in {time.perf_counter() - started:.2f}s",
            flush=True,
        )
        return _preloaded_router


def _reconcile_called_mapping() -> None:
    from app.core.nova.growth_agent.voice.live_controls import reconcile_staging_called_mapping
    from app.db.session import SessionLocal

    db = SessionLocal()
    try:
        reconcile_staging_called_mapping(db)
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


async def prepare_voice_runtime() -> None:
    """Mount preloaded voice routes, then reconcile. Failure leaves the fallback in place."""
    global _routes_mounted
    try:
        receptionist_router = await asyncio.to_thread(preload_voice_routes)
        if not _routes_mounted:
            app.include_router(receptionist_router)
            _routes_mounted = True
        started = time.perf_counter()
        await asyncio.to_thread(_reconcile_called_mapping)
        print(
            f"[receptionist-runtime] caller reconcile finished in {time.perf_counter() - started:.2f}s",
            flush=True,
        )
    except Exception:
        logger.exception("receptionist reconcile failed; live voice stays on fallback")
        print("[receptionist-runtime] voice routes unavailable; fallback remains", flush=True)
        return
    set_voice_runtime_ready(True)
    logger.info("receptionist runtime ready")
    print("[receptionist-runtime] receptionist runtime ready", flush=True)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    set_voice_runtime_ready(False)
    print("[receptionist-runtime] http listening; voice routes loading", flush=True)
    task = asyncio.create_task(prepare_voice_runtime())
    try:
        yield
    finally:
        task.cancel()
        shutdown_voice_runtime()


app = FastAPI(title="AMICOR Nova Receptionist", lifespan=lifespan)


@app.get("/api/health/live")
@app.get("/api/health/readiness")
def health_live() -> JSONResponse:
    commit = os.getenv("RENDER_GIT_COMMIT") or os.getenv("NOVA_GA_EXPECTED_GIT_COMMIT") or ""
    return JSONResponse(
        {
            "status": "ok",
            "runtime": "receptionist",
            "commit": commit[:12],
            "voice_ready": voice_runtime_ready(),
        }
    )


def _form_params(raw: bytes) -> dict[str, str]:
    parsed = parse_qs(raw.decode("utf-8", errors="replace"), keep_blank_values=True)
    return {key: values[-1] if values else "" for key, values in parsed.items()}


async def fallback_webhook_response(request: Request) -> PlainTextResponse:
    """Signed fallback. Does not reserve an attempt or open a media stream."""
    params = _form_params(await request.body())
    url = public_request_url(
        request_url=str(request.url),
        headers={key: value for key, value in request.headers.items()},
    )
    try:
        validate_receptionist_signature(
            url=url,
            params=params,
            signature_header=request.headers.get("x-twilio-signature"),
            auth_token=str(os.getenv("TWILIO_AUTH_TOKEN") or "").strip() or None,
        )
    except ReceptionistSignatureError as exc:
        return PlainTextResponse(REJECT_TWIML, media_type="application/xml", status_code=exc.http_status)
    return PlainTextResponse(FALLBACK_TWIML, media_type="application/xml", status_code=200)


@app.middleware("http")
async def serve_fallback_until_ready(request: Request, call_next):
    path = request.url.path
    if path.endswith("/voice/twilio/webhook") and request.method == "POST" and not voice_runtime_ready():
        return await fallback_webhook_response(request)
    return await call_next(request)


@app.websocket("/api/nova/growth-agent/voice/twilio/media-stream")
async def media_stream_gate(websocket: WebSocket) -> None:
    """Refuse the socket until the runtime is ready, then use the voice handler."""
    if not voice_runtime_ready():
        await websocket.close(code=1013, reason="VOICE_RUNTIME_STARTING")
        return
    from app.core.nova.growth_agent.receptionist_router import twilio_media_stream_ws

    await twilio_media_stream_ws(websocket)
