"""Verified commercial past-performance records.

A record is stored only after owner verification and an evidence reference.
Simulated and TEST work cannot become past performance. Public claims stay off.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.core.nova.commercial_revenue.db_models import NovaCommercialPastPerformance
from app.core.nova.commercial_revenue.schema_ensure import ensure_nova_commercial_revenue_schema


class PastPerformanceError(Exception):
    def __init__(self, message: str, *, code: str, http_status: int = 400):
        super().__init__(message)
        self.message = message
        self.code = code
        self.http_status = http_status


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _id() -> str:
    return f"cpp_{uuid.uuid4().hex[:12]}"


def _row(record: NovaCommercialPastPerformance) -> dict[str, Any]:
    return {
        "id": record.id,
        "organization_id": record.organization_id,
        "customer_name": record.customer_name,
        "sector": record.sector,
        "title": record.title,
        "evidence_ref": record.evidence_ref,
        "source_lane": record.source_lane,
        "verification_status": record.verification_status,
        "verified_by": record.verified_by,
        "public_claim": False,
        "created_at": record.created_at,
        "verified_at": record.verified_at,
    }


def record_verified_past_performance(
    db: Session,
    organization_id: str,
    *,
    customer_name: str,
    title: str,
    evidence_ref: str,
    source_lane: str,
    verified_by: str,
    owner_verified: bool,
    sector: str = "private_sector",
) -> dict[str, Any]:
    ensure_nova_commercial_revenue_schema(db.get_bind())
    name = str(customer_name or "").strip()
    work_title = str(title or "").strip()
    evidence = str(evidence_ref or "").strip()
    lane = str(source_lane or "").strip().upper()
    sector_value = str(sector or "").strip().lower() or "private_sector"
    if not owner_verified:
        raise PastPerformanceError("Owner verification is required.", code="owner_verification_required")
    if not name or not work_title:
        raise PastPerformanceError("Customer name and work title are required.", code="incomplete_record")
    if len(evidence) < 8:
        raise PastPerformanceError("An evidence reference is required.", code="evidence_required")
    if sector_value != "private_sector":
        raise PastPerformanceError(
            "Commercial past performance records private-sector work only.",
            code="private_sector_required",
        )
    if lane != "ACTUAL":
        raise PastPerformanceError(
            "Simulated and TEST work cannot be recorded as verified commercial past performance.",
            code="non_actual_lane_rejected",
        )
    lowered_name = name.lower()
    lowered_evidence = evidence.lower()
    if "simulated-consent" in lowered_evidence or lowered_name.startswith("simulated "):
        raise PastPerformanceError(
            "Simulated identities cannot enter commercial past-performance records.",
            code="simulated_identity_rejected",
        )
    try:
        from app.core.nova.moneymaker.db_models import NovaMoneyMakerProspect

        simulated = (
            db.query(NovaMoneyMakerProspect)
            .filter(
                NovaMoneyMakerProspect.organization_id == organization_id,
                NovaMoneyMakerProspect.consent_kind == "simulated",
            )
            .all()
        )
        simulated_names = {
            str(row.company or "").strip().lower()
            for row in simulated
        } | {
            str(row.name or "").strip().lower()
            for row in simulated
        }
        try:
            from app.core.nova.commercial_revenue.db_models import NovaCommercialOpportunity

            simulated_ops = (
                db.query(NovaCommercialOpportunity)
                .filter(
                    NovaCommercialOpportunity.organization_id == organization_id,
                    NovaCommercialOpportunity.consent_kind == "simulated",
                )
                .all()
            )
            simulated_names |= {
                str(row.company_name or "").strip().lower()
                for row in simulated_ops
            } | {
                str(row.buyer_name or "").strip().lower()
                for row in simulated_ops
            }
        except Exception:
            pass
        if lowered_name in simulated_names:
            raise PastPerformanceError(
                "Simulated identities cannot enter commercial past-performance records.",
                code="simulated_identity_rejected",
            )
    except PastPerformanceError:
        raise
    except Exception:
        pass
    now = _now()
    record = NovaCommercialPastPerformance(
        id=_id(),
        organization_id=organization_id,
        customer_name=name[:240],
        sector="private_sector",
        title=work_title[:240],
        evidence_ref=evidence[:500],
        source_lane="ACTUAL",
        verification_status="verified",
        verified_by=str(verified_by or "")[:120],
        public_claim=False,
        created_at=now,
        verified_at=now,
    )
    db.add(record)
    db.commit()
    return _row(record)


def list_past_performance(db: Session, organization_id: str) -> dict[str, Any]:
    ensure_nova_commercial_revenue_schema(db.get_bind())
    rows = (
        db.query(NovaCommercialPastPerformance)
        .filter(NovaCommercialPastPerformance.organization_id == organization_id)
        .order_by(NovaCommercialPastPerformance.verified_at.desc())
        .all()
    )
    verified = [_row(row) for row in rows if row.verification_status == "verified"]
    return {
        "verified_count": len(verified),
        "records": verified,
        "public_past_performance_claimed": False,
        "fabricated": False,
        "note": (
            "Only owner-verified private-sector records with evidence are stored. "
            "Public past-performance claims remain off until separately authorized."
        ),
    }
