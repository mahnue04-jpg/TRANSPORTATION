"""Read-only owner inbox interface for website-originated inquiries.

No Cloudflare credentials or live source are configured here. A reviewed
server-side adapter must be supplied before this endpoint can show real data.
Never source credentials or a role from the browser request.
"""
from __future__ import annotations

from typing import Any

from uuid import uuid4

from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from app.db.session import get_db
from app.core.nova.growth_agent.flags import customer_inquiry_handoff_enabled, synthetic_inquiry_handoff_enabled
from app.core.nova.growth_agent.models import GaWebsiteInquiry
from app.core.nova.growth_agent.schema_ensure import ensure_growth_agent_schema
from app.core.nova.growth_agent.service import GrowthAgentService

from fastapi import APIRouter, Depends, HTTPException

from app.auth import UserContext
from app.core.nova.growth_agent.errors import GrowthAgentError
from app.core.nova.growth_agent.tenant import require_growth_owner, resolve_org

router = APIRouter(tags=["nova-growth-agent"])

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
            "source_system": "authenticated_website_inquiry",
            "source_key": row.source_key,
            "reference_id": None,
            "received_at": row.created_at.isoformat() + "Z" if row.created_at else "",
            "name": row.name,
            "company": "",
            "email": "",
            "product": "supervised_intake",
            "message": "",
            "consent": row.consent is True,
            "is_synthetic": row.is_synthetic is True,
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
        output.append({
            "source_system": "cloudflare_amicor_leads",
            "source_key": source_key,
            "reference_id": row.get("reference_id") if isinstance(row.get("reference_id"), str) else None,
            "received_at": str(row.get("received_at", ""))[:40],
            "name": str(row.get("name", ""))[:120],
            "company": str(row.get("company", ""))[:160],
            "email": str(row.get("email", ""))[:254],
            "product": str(row.get("product", ""))[:80],
            "message": str(row.get("message", ""))[:2000],
            "consent": row.get("consent") is True,
            "is_synthetic": row.get("is_synthetic") is True,
            "status": "needs_review",
        })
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
