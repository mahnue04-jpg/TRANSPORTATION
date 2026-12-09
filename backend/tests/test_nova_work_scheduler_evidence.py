from datetime import datetime, timedelta, timezone
import json

from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from app.core.nova.work_revenue.models import NovaWorkSchedulerJob
from app.core.nova.work_revenue.scheduler_evidence import scheduler_evidence


def test_history_is_owner_scoped_and_does_not_claim_production():
    engine = create_engine("sqlite://")
    NovaWorkSchedulerJob.__table__.create(engine)
    at = datetime.now(timezone.utc)
    with Session(engine) as db:
        for i, (org, owner, age) in enumerate([("org", "owner", 1), ("org", "other", 0), ("other", "owner", 0)]):
            db.add(NovaWorkSchedulerJob(id=str(i), job_id=str(i), organization_id=org,
                owner_user_id=owner, job_kind="AUTO_DISCOVERY", period_key="AUTO_DISCOVERY:2026-12-09T20Z",
                status="PREPARED", title="Discovery", created_at=at-timedelta(hours=age),
                updated_at=at-timedelta(hours=age), notes=json.dumps({"version":1,"source_status":"partial","selected":2})))
        db.commit()
        data = scheduler_evidence(db, organization_id="org", owner_user_id="owner", at=at)
        assert data["status"] == "RECENT_RECORD"
        assert len(data["history"]) == 1
        assert data["history"][0]["source_status"] == "partial"
        assert not data["production_verified"]
        assert not data["scheduled_host_verified"]
        stale = scheduler_evidence(db, organization_id="org", owner_user_id="owner", at=at+timedelta(hours=3))
        assert stale["status"] == "STALE_RECORD"
        assert scheduler_evidence(db, organization_id="absent", owner_user_id="owner", at=at)["status"] == "NO_RECORDS"
