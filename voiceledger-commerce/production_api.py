"""Dedicated production entry point. The staging service continues to use api:app."""
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from customer_pages import customer_page
from flow import CheckoutError
from production_fulfillment import ProductionFulfillment, PurchaseUnavailable
from production_payment import verify_release
from production_runtime import ProductionSettings
from sandbox_policy import PolicyError


app = FastAPI(title="VoiceLedger Pro", docs_url=None, redoc_url=None, openapi_url=None)
PRIVATE_HEADERS = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer",
                   "X-Content-Type-Options": "nosniff"}


class AccessInput(BaseModel):
    recovery_code: str = Field(pattern=r"^[a-f0-9]{64}$")


class CheckoutInput(AccessInput):
    email: str = Field(min_length=3, max_length=254)
    customer_use: str = Field(pattern=r"^(personal|business)$")


@app.exception_handler(RequestValidationError)
async def invalid_input(_request, _error):
    return JSONResponse({"detail": "Invalid request."}, status_code=422, headers=PRIVATE_HEADERS)


def error(code, message):
    return HTTPException(code, message, headers=PRIVATE_HEADERS)


def service():
    try:
        return ProductionFulfillment(ProductionSettings.from_env())
    except CheckoutError:
        raise error(503, "VoiceLedger checkout is unavailable.") from None


def require_origin(request, store):
    if request.headers.get("origin") != store.settings.origin:
        raise error(403, "Invalid request origin.")


def checkout_open():
    try:
        store = service()
        verify_release(**store._launch())
        return True
    except (CheckoutError, HTTPException, PolicyError):
        return False


@app.get("/health")
def health():
    return JSONResponse({"mode": "production", "checkout_enabled": checkout_open()}, headers=PRIVATE_HEADERS)


@app.get("/")
@app.get("/checkout")
def checkout_page():
    return customer_page("checkout", checkout_enabled=checkout_open(), production=True)


@app.get("/complete")
def complete_page():
    return customer_page("complete", production=True)


@app.get("/cancel")
def cancel_page():
    return customer_page("cancel", production=True)


@app.get("/recover")
def recover_page():
    return customer_page("recover", production=True)


@app.post("/api/voiceledger/customer/checkout")
def checkout(body: CheckoutInput, request: Request):
    store = service()
    require_origin(request, store)
    try:
        url = store.begin(code=body.recovery_code, email=body.email, use=body.customer_use)
    except (PolicyError, CheckoutError):
        raise error(503, "Checkout is currently unavailable.") from None
    return JSONResponse({"url": url}, headers=PRIVATE_HEADERS)


@app.post("/api/voiceledger/customer/purchase")
def purchase(body: AccessInput, request: Request):
    store = service()
    require_origin(request, store)
    try:
        data = store.purchase(body.recovery_code)
    except (PolicyError, PurchaseUnavailable):
        raise error(404, "Purchase unavailable.") from None
    except CheckoutError:
        raise error(503, "Purchase verification is temporarily unavailable.") from None
    return JSONResponse(data, headers=PRIVATE_HEADERS)


@app.post("/api/voiceledger/customer/download")
def download(body: AccessInput, request: Request):
    store = service()
    require_origin(request, store)
    try:
        body_bytes = store.download(body.recovery_code)
    except (PolicyError, PurchaseUnavailable):
        raise error(404, "Download unavailable.") from None
    except CheckoutError:
        raise error(503, "Download is temporarily unavailable.") from None
    return Response(body_bytes, media_type="application/zip", headers={
        **PRIVATE_HEADERS, "Content-Disposition": 'attachment; filename="VoiceLedger-Pro.zip"',
    })


@app.post("/api/voiceledger/stripe/webhook")
async def webhook(request: Request, stripe_signature: str | None = Header(default=None)):
    if not stripe_signature:
        raise error(400, "Missing Stripe signature.")
    payload = bytearray()
    async for chunk in request.stream():
        if len(payload) + len(chunk) > 1024 * 1024:
            raise error(413, "Webhook payload too large.")
        payload.extend(chunk)
    try:
        status = await run_in_threadpool(lambda: service().receive(bytes(payload), stripe_signature))
    except (PolicyError, PurchaseUnavailable):
        raise error(409, "Stripe event could not be fulfilled.") from None
    except CheckoutError:
        raise error(503, "Stripe event could not be processed.") from None
    return JSONResponse({"status": status}, headers=PRIVATE_HEADERS)
