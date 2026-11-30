"""Read-only owner inbox interface for website-originated inquiries.

No Cloudflare credentials are stored here. Genuine getamicor.com posts arrive
only when the owner configures the intake token and organization. The endpoint
does not send email or SMS.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import re
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from app.db.session import get_db
from app.core.nova.growth_agent.flags import customer_inquiry_handoff_enabled, synthetic_inquiry_handoff_enabled
from app.core.nova.growth_agent.models import GaWebsiteInquiry
from app.core.nova.growth_agent.schema_ensure import ensure_growth_agent_schema
from app.core.nova.growth_agent.service import GrowthAgentService

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, Response

from app.auth import UserContext, check_rate_limit
from app.core.nova.growth_agent.errors import GrowthAgentError
from app.core.nova.growth_agent.tenant import require_growth_owner, resolve_org

router = APIRouter(tags=["nova-growth-agent"])

# Reserved domains used by launch checks. A normal customer address is not in this set.
_VERIFICATION_EMAIL_DOMAINS = frozenset({"example.com", "example.invalid", "example.org"})


def inquiry_kind(*, email: str, is_synthetic: bool) -> str:
    """Separate launch-verification inquiries from consented customer inquiries."""
    if is_synthetic:
        return "verification"
    domain = ""
    if isinstance(email, str) and "@" in email:
        domain = email.rsplit("@", 1)[-1].strip().lower()
    if domain in _VERIFICATION_EMAIL_DOMAINS:
        return "verification"
    return "customer"

# Deliberately disconnected until a tenant-scoped, server-side KV adapter
# has passed isolated staging acceptance. The dependency is replaceable in
# tests; no public input can select a data source.
def get_website_inquiry_source() -> Any:
    from app.core.nova.growth_agent.website_kv_source import configured_website_source

    # Explicit environment gate; unconfigured instances return None.
    return configured_website_source()


def _local_inquiries(db: Session | None, organization_id: str) -> list[dict[str, Any]]:
    if db is None:
        return []
    try:
        ensure_growth_agent_schema(bind=db.get_bind())
        rows = (
            db.query(GaWebsiteInquiry)
            .filter_by(organization_id=organization_id, status="needs_review")
            .order_by(GaWebsiteInquiry.created_at.asc())
            .all()
        )
    except Exception:
        return []
    return [
        {
            "source_system": "getamicor_website" if row.source == "getamicor.com" else "authenticated_website_inquiry",
            "source_key": row.source_key,
            "reference_id": None,
            "received_at": row.created_at.isoformat() + "Z" if row.created_at else "",
            "name": row.name,
            "company": row.company or "",
            "email": row.email or "",
            "product": row.product or "supervised_intake",
            "message": row.message or "",
            "consent": row.consent is True,
            "is_synthetic": row.is_synthetic is True,
            "inquiry_kind": inquiry_kind(email=row.email or "", is_synthetic=row.is_synthetic is True),
            "status": row.status,
        }
        for row in rows
    ]


def website_inquiries(
    organization_id: str | None = None,
    user: UserContext = Depends(require_growth_owner),
    source: Any = Depends(get_website_inquiry_source),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        organization = resolve_org(user, organization_id)
    except GrowthAgentError as exc:
        raise HTTPException(status_code=exc.http_status, detail=exc.message) from exc

    if source is None:
        local = _local_inquiries(db, organization)
        if local:
            return {
                "synthetic_handoff_enabled": synthetic_inquiry_handoff_enabled(),
                "customer_handoff_enabled": customer_inquiry_handoff_enabled(),
                "state": "available",
                "source_system": "authenticated_website_inquiry",
                "inquiries": local,
                "complete": True,
            }
        return {"state": "unavailable", "source_system": "cloudflare_amicor_leads",
                "inquiries": [], "complete": False}
    try:
        result = source.read(organization)
    except Exception:
        # No third-party exception, tokens, or customer fields in responses.
        return {"state": "unavailable", "source_system": "cloudflare_amicor_leads",
                "inquiries": [], "complete": False}
    if not isinstance(result, dict) or result.get("state") != "available" or result.get("complete") is not True:
        return {"state": "stale", "source_system": "cloudflare_amicor_leads",
                "inquiries": [], "complete": False}
    rows = result.get("inquiries")
    if not isinstance(rows, list) or len(rows) > 100:
        return {"state": "stale", "source_system": "cloudflare_amicor_leads",
                "inquiries": [], "complete": False}
    output = []
    seen = set()
    for row in rows:
        if not isinstance(row, dict) or row.get("source_system") != "cloudflare_amicor_leads":
            return {"state": "stale", "source_system": "cloudflare_amicor_leads",
                    "inquiries": [], "complete": False}
        source_key = row.get("source_key")
        if not isinstance(source_key, str) or not source_key.startswith("lead:") or source_key in seen:
            if isinstance(source_key, str) and source_key in seen:
                continue
            return {"state": "stale", "source_system": "cloudflare_amicor_leads",
                    "inquiries": [], "complete": False}
        seen.add(source_key)
        # Explicit projection: never return adapter secrets, raw response,
        # webhook metadata, or arbitrary user-supplied fields.
        email = str(row.get("email", ""))[:254]
        synthetic = row.get("is_synthetic") is True
        output.append({
            "source_system": "cloudflare_amicor_leads",
            "source_key": source_key,
            "reference_id": row.get("reference_id") if isinstance(row.get("reference_id"), str) else None,
            "received_at": str(row.get("received_at", ""))[:40],
            "name": str(row.get("name", ""))[:120],
            "company": str(row.get("company", ""))[:160],
            "email": email,
            "product": str(row.get("product", ""))[:80],
            "message": str(row.get("message", ""))[:2000],
            "consent": row.get("consent") is True,
            "is_synthetic": synthetic,
            "inquiry_kind": inquiry_kind(email=email, is_synthetic=synthetic),
            "status": "needs_review",
        })
    for local in _local_inquiries(db, organization):
        if local["source_key"] not in seen:
            output.append(local)
    return {"synthetic_handoff_enabled": synthetic_inquiry_handoff_enabled(),
            "customer_handoff_enabled": customer_inquiry_handoff_enabled(),
            "state": "available", "source_system": "cloudflare_amicor_leads",
            "inquiries": output, "complete": True}


router.add_api_route("/website-inquiries", website_inquiries, methods=["GET"])


class InquiryHandoff(BaseModel):
    source_key: str = Field(min_length=6, max_length=512)


@router.post("/website-inquiries/handoff")
def approve_inquiry_handoff(
    body: InquiryHandoff,
    user: UserContext = Depends(require_growth_owner),
    source: Any = Depends(get_website_inquiry_source),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    synthetic_enabled = synthetic_inquiry_handoff_enabled()
    customer_enabled = customer_inquiry_handoff_enabled()
    if not (synthetic_enabled or customer_enabled):
        raise HTTPException(404, "Website inquiry handoff is disabled")
    snapshot = website_inquiries(None, user, source, db)
    if not snapshot["complete"]:
        raise HTTPException(503, "Inquiry source unavailable")
    row = next((r for r in snapshot["inquiries"] if r["source_key"] == body.source_key), None)
    if row is None:
        raise HTTPException(404, "Inquiry not found")
    from app.core.nova.growth_agent.customer_access import inquiry_handoff_allowed

    if not inquiry_handoff_allowed(
        consent=row["consent"] is True,
        is_synthetic=row["is_synthetic"] is True,
        synthetic_enabled=synthetic_enabled,
        customer_enabled=customer_enabled,
    ):
        raise HTTPException(409, "Handoff requires an enabled inquiry type and recorded consent")
    return GrowthAgentService(db).handoff_website_inquiry(resolve_org(user), row, user.user_id)


class InquiryReview(BaseModel):
    source_key: str = Field(min_length=6, max_length=300)
    name: str = Field(min_length=1, max_length=120)
    consent: bool
    is_synthetic: bool = True


def _review_key(source_key: str) -> str:
    key = source_key.strip()
    if not key.startswith("lead:") or any(char.isspace() for char in key):
        raise HTTPException(422, "Inquiry key must be a website lead key")
    return key


@router.post("/website-inquiries/review")
def review_website_inquiry(
    body: InquiryReview,
    user: UserContext = Depends(require_growth_owner),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Record an inquiry for this owner organization. Does not send a message."""
    try:
        organization = resolve_org(user, None)
    except GrowthAgentError as exc:
        raise HTTPException(status_code=exc.http_status, detail=exc.message) from exc
    key = _review_key(body.source_key)
    ensure_growth_agent_schema(bind=db.get_bind())
    existing = (
        db.query(GaWebsiteInquiry)
        .filter_by(organization_id=organization, source_key=key)
        .one_or_none()
    )
    if existing is not None:
        return {"source_key": existing.source_key, "consent": existing.consent is True, "duplicate": True, "status": existing.status}
    row = GaWebsiteInquiry(
        id=uuid4().hex,
        organization_id=organization,
        source_key=key,
        name=body.name.strip()[:120],
        consent=body.consent is True,
        is_synthetic=body.is_synthetic is True,
        status="needs_review",
    )
    db.add(row)
    db.commit()
    return {"source_key": row.source_key, "consent": row.consent, "duplicate": False, "status": row.status}


@router.post("/website-inquiries/dismiss")
def dismiss_website_inquiry(
    body: InquiryHandoff,
    user: UserContext = Depends(require_growth_owner),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        organization = resolve_org(user, None)
    except GrowthAgentError as exc:
        raise HTTPException(status_code=exc.http_status, detail=exc.message) from exc
    key = _review_key(body.source_key)
    ensure_growth_agent_schema(bind=db.get_bind())
    row = (
        db.query(GaWebsiteInquiry)
        .filter_by(organization_id=organization, source_key=key, status="needs_review")
        .one_or_none()
    )
    if row is None:
        raise HTTPException(404, "Inquiry not found")
    row.status = "dismissed"
    db.commit()
    return {"source_key": key, "status": "dismissed"}


_EMAIL = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
_PRODUCTS = frozenset({
    "Business Services", "Ask Nova", "Nova Operations Agent", "Nova Creative Studio",
    "Nova Casting & Auditions", "Nova Snap", "Work & Revenue", "Nova Today",
    "AMICOR Health", "AMICOR Delivery",
    "Lifesaver AI Care Cloud", "Home Hub", "AMICOR Farm App", "Partnership", "Other",
    "VoiceLedger Pro", "CFSS Budget Co-Pilot", "Nova Growth Agent",
    "Autonomous Operations Agent", "AMICOR Nova Work & Revenue", "AMICOR Nova Today",
    "AMICOR Nova Create", "AMICOR Deliver",
})


class WebsiteIntakeIn(BaseModel):
    receivedAt: str = Field(min_length=10, max_length=40)
    name: str = Field(min_length=1, max_length=120)
    company: str = ""
    email: str = Field(min_length=3, max_length=254)
    phone: str = ""
    industry: str = ""
    companySize: str = ""
    product: str = Field(min_length=1, max_length=80)
    message: str = Field(min_length=1, max_length=2000)
    consent: bool | str = False
    source: str = ""
    marketingSource: str = ""
    middle_name_confirm: str = ""


def _plain(value: str, limit: int) -> str:
    text = re.sub(r"<[^>]*>", "", value or "")
    text = re.sub(r"[\u0000-\u001f\u007f]", " ", text)
    return " ".join(text.split())[:limit]


def _intake_key(email: str, product: str, message: str) -> str:
    digest = hashlib.sha256(f"{email}|{product}|{message}".encode("utf-8")).hexdigest()[:32]
    return f"lead:web:{digest}"


def _intake_ready() -> tuple[str, str] | None:
    token = (os.getenv("NOVA_GROWTH_WEBSITE_INTAKE_TOKEN") or "").strip()
    organization = (os.getenv("NOVA_GA_WEBSITE_INTAKE_ORG_ID") or "").strip()
    if len(token) < 16 or not organization or organization == "global":
        return None
    return token, organization


@router.post("/website-inquiries/intake")
def intake_website_inquiry(
    body: WebsiteIntakeIn,
    request: Request,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Store one getamicor.com inquiry for the configured organization."""
    ready = _intake_ready()
    if ready is None:
        raise HTTPException(status_code=503, detail={"ok": False, "error": "lead_delivery_disabled"})
    expected, organization = ready
    supplied = (request.headers.get("authorization") or "").removeprefix("Bearer ").strip()
    if not hmac.compare_digest(supplied, expected):
        raise HTTPException(status_code=401, detail={"ok": False, "error": "unauthorized"})
    if body.middle_name_confirm.strip():
        return Response(status_code=204)
    host = request.client.host if request.client else "unknown"
    check_rate_limit(f"growth-website-intake:{host}", limit=5, window_s=3600)
    name = _plain(body.name, 120)
    email = _plain(body.email, 254).lower()
    product = _plain(body.product, 80)
    message = _plain(body.message, 2000)
    consent = body.consent is True or body.consent == "yes"
    received = body.receivedAt.strip()
    try:
        when = datetime.fromisoformat(received.replace("Z", "+00:00"))
        if when.tzinfo is None:
            raise ValueError
        when = when.astimezone(timezone.utc)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail={"ok": False, "error": "invalid_received_at"}) from exc
    if not name or not message:
        raise HTTPException(status_code=400, detail={"ok": False, "error": "missing_fields"})
    if not _EMAIL.fullmatch(email):
        raise HTTPException(status_code=400, detail={"ok": False, "error": "invalid_email"})
    if product not in _PRODUCTS:
        raise HTTPException(status_code=400, detail={"ok": False, "error": "invalid_product"})
    if not consent:
        raise HTTPException(status_code=400, detail={"ok": False, "error": "consent_required"})
    key = _intake_key(email, product, message)
    ensure_growth_agent_schema(bind=db.get_bind())
    existing = (
        db.query(GaWebsiteInquiry)
        .filter_by(organization_id=organization, source_key=key)
        .one_or_none()
    )
    if existing is not None:
        return JSONResponse(
            status_code=202,
            content={"ok": True, "stored": True, "duplicate": True, "notified": False},
        )
    row = GaWebsiteInquiry(
        id=uuid4().hex,
        organization_id=organization,
        source_key=key,
        name=name,
        email=email,
        company=_plain(body.company, 160),
        product=product,
        message=message,
        source="getamicor.com",
        consent=True,
        is_synthetic=False,
        status="needs_review",
        created_at=when.replace(tzinfo=None),
    )
    db.add(row)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return JSONResponse(
            status_code=202,
            content={"ok": True, "stored": True, "duplicate": True, "notified": False},
        )
    return JSONResponse(
        status_code=202,
        content={"ok": True, "stored": True, "duplicate": False, "notified": False},
    )
