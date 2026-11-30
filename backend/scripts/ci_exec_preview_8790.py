"""Local executive-experience preview on port 8790 (no deploy)."""

from __future__ import annotations

import os

os.environ.setdefault("TESTING", "true")
os.environ["NOVA_CENTRAL_INTELLIGENCE_ENABLED"] = "true"
os.environ["NOVA_CI_SYNTHETIC_FULFILLMENT_ENABLED"] = "false"
os.environ["NOVA_CI_EXECUTIVE_OWNER_EMAILS"] = "admin@amicor.local"
os.environ["NOVA_GROWTH_AGENT_ENABLED"] = "true"
os.environ.setdefault("OPENAI_API_KEY", "sk-preview-not-used")

import scripts.ci_final_preview_server as preview

# Preview helper historically enables synthetic for local rehearsal; production stays off.
os.environ["NOVA_CI_SYNTHETIC_FULFILLMENT_ENABLED"] = "false"

# Reuse the same seed/app wiring, bind a free local port.
if __name__ == "__main__":
    import uvicorn
    from scripts import ci_final_preview_server as mod

    # Call setup by running main() body with patched port via editing uvicorn call.
    # Prefer invoking the module helpers directly.
    from datetime import datetime, timezone
    from fastapi import APIRouter
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool
    from app.auth import UserContext, create_access_token
    from app.core.nova.central_intelligence.router import require_ci_owner
    from app.core.nova.growth_agent.schema_ensure import ensure_growth_agent_schema
    from app.db import models as db_models
    from app.db.session import Base, get_db
    from app.main import app

    ORG = "org-ci-final-preview"
    EXEC = UserContext(
        user_id="exec-owner-1",
        email="admin@amicor.local",
        role="admin",
        organization_id=ORG,
    )
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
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
    prospect = mod._seed(db)
    print(f"seeded prospect={prospect.id}", flush=True)

    def _override_db():
        yield db

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[require_ci_owner] = lambda: EXEC
    preview_router = APIRouter()

    @preview_router.get("/api/nova/central-intelligence/_preview_token")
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

    app.include_router(preview_router)
    uvicorn.run(app, host="127.0.0.1", port=8790, log_level="warning")
