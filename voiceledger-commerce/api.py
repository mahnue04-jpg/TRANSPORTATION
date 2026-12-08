"""Standalone test-only API; not mounted in production AMICOR services."""
from __future__ import annotations

import hmac
import os
from pathlib import Path
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import Response, HTMLResponse
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool
from d1_commerce import D1Commerce, PaymentReversed
from customer_pages import customer_page
from flow import CheckoutError, Commerce, Settings
from credential_safety import assert_safe_payload, credential_inventory, verify_binding
from staging_runtime import cloud_delivery_status

app = FastAPI(
    title="VoiceLedger Pro digital delivery (TEST ONLY)",
    docs_url=None, redoc_url=None, openapi_url=None,
)
_service = None


class CheckoutInput(BaseModel):
    email: str
    customer_use: str


def service() -> Commerce:
    global _service
    if os.getenv("VL_CHECKOUT_MODE") != "test":
        raise HTTPException(503, "Digital checkout is disabled.")
    if _service is None:
        if cloud_delivery_status() == "incomplete":
            raise HTTPException(503, "Software delivery credentials are incomplete.")
        try:
            settings = Settings.from_env()
            if os.getenv("VL_STORAGE_BACKEND") == "d1":
                _service = D1Commerce(settings)
            else:
                _service = Commerce(settings)
        except CheckoutError:
            raise HTTPException(503, "TEST checkout configuration is incomplete.") from None
    return _service


@app.get("/health")
def health():
    inventory = credential_inventory()
    binding = verify_binding(probe_network=False)
    # Render injects non-secret deploy identity; expose for pin verification only.
    deploy_commit = (os.getenv("RENDER_GIT_COMMIT") or "").strip()[:40] or None
    render_service = (os.getenv("RENDER_SERVICE_ID") or "").strip() or None
    payload = {
        "mode": "test_only",
        "checkout_enabled": (
            customer_checkout_enabled() if os.getenv("VL_STORAGE_BACKEND") == "d1"
            else os.getenv("VL_CHECKOUT_MODE") == "test"
        ),
        "production_checkout": False,
        "commercial_sale": "BLOCKED",
        "cloud_delivery": inventory["cloud_delivery"],
        "cloud_delivery_binding_ok": binding["ok"],
        "cloud_delivery_variables_present": sum(1 for item in inventory["variables"] if item["present"]),
        "cloud_delivery_variables_required": len(inventory["variables"]),
        "values_exposed": False,
        "email_delivery": "unconfigured",
        "customer_checkout_enabled": customer_checkout_enabled(),
        "customer_delivery": "verified_purchase_portal",
        "deploy_commit": deploy_commit,
        "render_service_id": render_service,
        "storage_backend": (os.getenv("VL_STORAGE_BACKEND") or "sqlite").strip().lower() or "sqlite",
        "customer_gate_configured": len(os.getenv("VL_CUSTOMER_TEST_GATE", "")) >= 32,
    }
    assert_safe_payload(payload)
    return payload


@app.post("/api/voiceledger/checkout")
def checkout(body: CheckoutInput):
    try:
        store = service()
        if isinstance(store, D1Commerce):
            raise HTTPException(503, "Use the VoiceLedger TEST checkout page.")
        return store.start_checkout(body.email, body.customer_use)
    except CheckoutError as exc:
        raise HTTPException(400, str(exc)) from None


@app.post("/api/voiceledger/stripe/webhook")
async def webhook(request: Request, stripe_signature: str | None = Header(None, alias="Stripe-Signature")):
    if not stripe_signature:
        raise HTTPException(400, "Missing Stripe signature.")
    raw = await request.body()
    if len(raw) > 1024 * 1024:
        raise HTTPException(413, "Payload too large.")
    try:
        if os.getenv("VL_CHECKOUT_MODE") == "disabled" and os.getenv("VL_REFUNDED_EVENT_RECOVERY"):
            from refunded_event_recovery import reconcile
            try:
                result = reconcile(raw, stripe_signature)
            except CheckoutError:
                if not os.getenv("VL_REHEARSAL_RUN"): raise
                from private_rehearsal import receive
                result = receive(raw, stripe_signature)
        elif os.getenv("VL_CHECKOUT_MODE") == "disabled" and os.getenv("VL_REHEARSAL_RUN"):
            from private_rehearsal import receive
            result = receive(raw, stripe_signature)
        else:
            result = await run_in_threadpool(lambda: service().receive_webhook(raw, stripe_signature))
        return {"processed": result}
    except PaymentReversed:
        # A paid completion can arrive on either side of its reversal event.
        return {"processed": "payment_reversed"}
    except CheckoutError:
        # Keep sensitive internal state out of public error responses.
        raise HTTPException(400, "Webhook was not accepted.") from None


@app.get("/api/voiceledger/orders/{session_id}")
def order_status(session_id: str):
    # Do not reveal customer email, purchase tokens, or private order details.
    try:
        return service().status(session_id)
    except CheckoutError:
        raise HTTPException(404, "Unknown test order.") from None



class PurchaseAccess(BaseModel):
    recovery_code: str = Field(pattern=r"^[0-9a-f]{64}$")


class CustomerCheckout(PurchaseAccess):
    gate: str = Field(min_length=1, max_length=128)
    email: str = Field(max_length=254)
    customer_use: str = Field(pattern=r"^(personal|business)$")


PRIVATE_HEADERS = {
    "Cache-Control": "no-store",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
}


def customer_checkout_enabled():
    return (
        os.getenv("VL_CHECKOUT_MODE") == "test"
        and os.getenv("VL_STORAGE_BACKEND") == "d1"
        and len(os.getenv("VL_CUSTOMER_TEST_GATE", "")) >= 32
    )


def customer_store():
    if os.getenv("VL_STORAGE_BACKEND") != "d1":
        raise HTTPException(503, "Customer delivery is unavailable.")
    return service()


@app.post("/api/voiceledger/customer/checkout")
def customer_checkout(body: CustomerCheckout, response: Response):
    response.headers.update(PRIVATE_HEADERS)
    if not customer_checkout_enabled():
        raise HTTPException(503, "TEST checkout is closed.")
    gate = os.environ["VL_CUSTOMER_TEST_GATE"]
    if not hmac.compare_digest(body.gate.encode(), gate.encode()):
        raise HTTPException(403, "Invalid staging access code.")
    if not body.email.strip().lower().endswith("@example.com"):
        raise HTTPException(400, "Use a synthetic @example.com email address.")
    store = customer_store()
    try:
        result = store.start_checkout(body.email, body.customer_use, order_id=store.customer_order_id(body.recovery_code))
        return {"url": result["url"]}
    except CheckoutError:
        raise HTTPException(409, "Unable to start this TEST order.") from None


@app.post("/api/voiceledger/customer/purchase")
def customer_purchase(body: PurchaseAccess, response: Response):
    response.headers.update(PRIVATE_HEADERS)
    store = customer_store()
    try:
        row = store.customer_purchase(body.recovery_code)
        if row["state"] != "paid":
            return {"status": row["state"]}
        return {
            "status": "paid",
            "license": store.customer_license(row),
            "downloads_remaining": max(0, store.settings.max_downloads - row["download_count"]),
        }
    except CheckoutError:
        raise HTTPException(404, "Purchase access unavailable.") from None


@app.post("/api/voiceledger/customer/download")
def customer_download(body: PurchaseAccess):
    store = customer_store()
    try:
        payload = store.customer_download(store.customer_purchase(body.recovery_code))
    except CheckoutError:
        raise HTTPException(404, "Delivery unavailable.") from None
    return Response(payload, media_type="application/zip", headers={
        **PRIVATE_HEADERS,
        "Content-Disposition": 'attachment; filename="VoiceLedger-Pro-TEST.zip"',
    })


@app.get("/", response_class=HTMLResponse)
@app.get("/checkout", response_class=HTMLResponse)
def checkout_page():
    return customer_page("checkout", checkout_enabled=customer_checkout_enabled())


@app.get("/complete", response_class=HTMLResponse)
def complete_page():
    return customer_page("complete")


@app.get("/recover", response_class=HTMLResponse)
def recover_page():
    return customer_page("recover")


@app.get("/cancel", response_class=HTMLResponse)
def cancel_page():
    return customer_page("cancel")


@app.get("/api/voiceledger/download/{token}")
def download(token: str):
    try:
        payload = service().download(token)
    except CheckoutError:
        raise HTTPException(404, "Delivery unavailable.") from None
    return Response(
        content=payload, media_type="application/zip",
        headers={
            "Content-Disposition": 'attachment; filename="VoiceLedger-Pro-TEST-delivery.zip"',
            "Cache-Control": "no-store",
            "Pragma": "no-cache",
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
        },
    )

