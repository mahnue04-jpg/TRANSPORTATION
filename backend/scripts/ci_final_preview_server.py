"""Local authenticated CI Master Workspace preview (no deploy, no mail, no charge)."""

from __future__ import annotations

import os
from datetime import datetime, timezone

os.environ.setdefault("TESTING", "true")
os.environ["NOVA_CENTRAL_INTELLIGENCE_ENABLED"] = "true"
os.environ["NOVA_CI_SYNTHETIC_FULFILLMENT_ENABLED"] = "true"
os.environ["NOVA_CI_EXECUTIVE_OWNER_EMAILS"] = "admin@amicor.local"
os.environ["NOVA_GROWTH_AGENT_ENABLED"] = "true"
os.environ.setdefault("OPENAI_API_KEY", "sk-preview-not-used")

import uvicorn
from fastapi import APIRouter
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.auth import UserContext, create_access_token
from app.core.nova.central_intelligence.router import require_ci_owner
from app.core.nova.growth_agent.engine import GrowthEngine
from app.core.nova.growth_agent.engine_sources import PermittedResearch, ReplyMailbox
from app.core.nova.growth_agent.models import GaEngineProposal, GaEngineProspect
from app.core.nova.growth_agent.schema_ensure import ensure_growth_agent_schema
from app.core.nova.growth_agent.service import GrowthAgentService, _id
from app.db import models as db_models
from app.db.session import Base, get_db
from app.main import app
from tests.test_nova_growth_engine import Directory, _activate

ORG = "org-ci-final-preview"
EXEC = UserContext(
    user_id="exec-owner-1",
    email="admin@amicor.local",
    role="admin",
    organization_id=ORG,
)
DAY = datetime(2026, 11, 30, 20, 0, tzinfo=timezone.utc)


def _seed(db):
    _activate(db, ORG)
    jobs = [
        {
            "title": "CRM support solicitation",
            "company_name": "Harbor Clinics",
            "description": (
                "Request for proposal for CRM support and customer-support operations "
                "including email drafts, reporting, and website updates across clinic sites."
            ),
            "url": "https://osp.admin.mn.gov/notice/harbor-clinics-ci-final-preview",
            "provider_id": "mn_osp",
            "candidate_required_location": "USA",
            "email": "ops@harborclinics.example",
            "job_type": "contract",
            "response_deadline": "2027-06-01",
        }
    ]
    engine = GrowthEngine(
        db,
        Directory(),
        source=PermittedResearch(fetch=lambda q, limit: list(jobs)),
        mailbox=ReplyMailbox(),
    )
    engine.save_settings(
        ORG,
        {
            "preset": "amicor",
            "approved_channels": ["email"],
            "controls": {
                "research": True,
                "qualification": True,
                "outreach": False,
                "monitoring": True,
                "scheduling": True,
                "proposals": True,
                "operations_handoff": True,
                "daily_report": True,
            },
        },
    )
    engine.run(ORG, now=DAY, records=None, replies=[], actor_user_id="owner-1")
    prospect = db.query(GaEngineProspect).filter_by(organization_id=ORG, company_name="Harbor Clinics").one()
    GrowthAgentService(db).record_consent(
        ORG,
        contact_id=prospect.contact_id,
        channel="email",
        purpose="marketing",
        status="opted_in",
        collection_source="owner_recorded_test_consent",
        actor_user_id="owner-1",
    )
    db.add(
        GaEngineProposal(
            id=_id(),
            organization_id=ORG,
            prospect_id=prospect.id,
            summary="Synthetic draft",
            status="owner_approval_required",
            price_approved=False,
            charge=False,
        )
    )
    db.commit()
    return prospect


def main() -> None:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    ensure_growth_agent_schema(bind=engine)
    Base.metadata.create_all(
        bind=engine,
        tables=[
            db_models.OperationsTask.__table__,
            db_models.OperationsAssignmentEvent.__table__,
            db_models.OperationsAcknowledgementEvent.__table__,
            db_models.OperationsHandoffEvent.__table__,
            db_models.OperationsNotificationEvent.__table__,
            db_models.OperationsResolutionEvent.__table__,
            db_models.OperationsClosureApprovalEvent.__table__,
        ],
    )
    db = sessionmaker(bind=engine)()
    prospect = _seed(db)
    print(f"seeded prospect={prospect.id}", flush=True)

    def _override_db():
        yield db

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[require_ci_owner] = lambda: EXEC

    preview = APIRouter()

    @preview.get("/api/nova/central-intelligence/_preview_token")
    def preview_token():
        return {
            "access_token": create_access_token(
                {
                    "sub": EXEC.user_id,
                    "email": EXEC.email,
                    "role": EXEC.role,
                    "organization_id": EXEC.organization_id,
                }
            )
        }

    app.include_router(preview)
    uvicorn.run(app, host="127.0.0.1", port=8788, log_level="warning")


if __name__ == "__main__":
    main()
