"""Dedicated Nova receptionist process for staging.

This app does not import the AMICOR platform, Health ISF, auth seed, or Nova
Today. It binds HTTP immediately. Until the database reconcile finishes, a
signed Twilio webhook receives fallback TwiML and does not reserve a test
attempt. Public calling, SMS, and Google Calendar stay off.
"""

from __future__ import annotations

import asyncio
import logging
import os
from contextlib import asynccontextmanager
from urllib.parse import parse_qs

from fastapi import FastAPI, Request, WebSocket
from fastapi.responses import JSONResponse, PlainTextResponse

from app.core.nova.growth_agent.voice.media_stream_session import clear_session_registry
from app.core.nova.growth_agent.voice.runtime_gate import (
    set_voice_runtime_ready,
    voice_runtime_ready,
)
from app.core.nova.growth_agent.voice.twilio_signature import (
    public_request_url,
    validate_twilio_signature,
)
from app.core.nova.growth_agent.errors import GrowthAgentError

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

def shutdown_voice_runtime() -> None:
    """Drop in-memory media sessions and stop admitting live calls."""
    set_voice_runtime_ready(False)
    clear_session_registry()


async def prepare_voice_runtime() -> None:
    """Reconcile the staging caller list. Failure leaves the fallback in place."""
    from app.core.nova.growth_agent.voice.live_controls import reconcile_staging_called_mapping
    from app.db.session import SessionLocal

    def _reconcile() -> None:
        db = SessionLocal()
        try:
            reconcile_staging_called_mapping(db)
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    try:
        await asyncio.to_thread(_reconcile)
    except Exception:
        logger.exception("receptionist reconcile failed; live voice stays on fallback")
        return
    set_voice_runtime_ready(True)
    logger.info("receptionist runtime ready")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    set_voice_runtime_ready(False)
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
        validate_twilio_signature(
            url=url,
            params=params,
            signature_header=request.headers.get("x-twilio-signature"),
            auth_token=str(os.getenv("TWILIO_AUTH_TOKEN") or "").strip() or None,
            simulator_mode=False,
        )
    except GrowthAgentError as exc:
        return PlainTextResponse(REJECT_TWIML, media_type="application/xml", status_code=int(exc.http_status or 403))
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


# Voice HTTP routes, including the live webhook used once the runtime is ready.
from app.core.nova.growth_agent.receptionist_router import router as receptionist_router  # noqa: E402

app.include_router(receptionist_router)
