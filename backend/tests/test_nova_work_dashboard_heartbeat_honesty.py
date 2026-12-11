"""Dashboard refresh must never fabricate Work & Revenue worker heartbeats."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.auth import SEED_PASSWORD, ensure_auth_schema, seed_default_users
from app.core.nova.work_revenue.models import NovaWorkSchedulerJob
from app.core.nova.work_revenue.scheduler_evidence import scheduler_evidence
from app.core.nova.work_revenue.schema_ensure import ensure_work_revenue_schema
from app.db.session import engine as app_engine
from app.main import app


def _job(**kwargs) -> NovaWorkSchedulerJob:
    defaults = dict(
        id="1",
        job_id="NWJ-1",
        organization_id="org",
        owner_user_id="owner",
        job_kind="AUTO_DISCOVERY",
        period_key="AUTO_DISCOVERY:2026-12-11T00Z",
        status="PREPARED",
        title="Discovery",
        notes=json.dumps({"version": 1, "source_status": "ok", "selected": 1}),
    )
    defaults.update(kwargs)
    return NovaWorkSchedulerJob(**defaults)


def test_empty_dashboard_evidence_has_no_heartbeat():
    engine = create_engine("sqlite://")
    NovaWorkSchedulerJob.__table__.create(engine)
    at = datetime(2026, 12, 11, 12, 0, tzinfo=timezone.utc)
    with Session(engine) as db:
        first = scheduler_evidence(db, organization_id="org", owner_user_id="owner", at=at)
        second = scheduler_evidence(db, organization_id="org", owner_user_id="owner", at=at)
        assert first["last_heartbeat_at"] is None
        assert first["heartbeat_source"] == "none"
        assert first["owner_refresh_is_not_worker_heartbeat"] is True
        assert first["worker_activity_verified"] is False
        assert first["last_execution"] is None
        assert first["next_execution"] is None
        assert first["failure_count"] == 0
        assert second == first
        assert db.query(NovaWorkSchedulerJob).count() == 0


def test_refresh_does_not_write_or_mutate_scheduler_rows():
    engine = create_engine("sqlite://")
    NovaWorkSchedulerJob.__table__.create(engine)
    at = datetime(2026, 12, 11, 12, 0, tzinfo=timezone.utc)
    stamped = at - timedelta(minutes=20)
    with Session(engine) as db:
        db.add(_job(created_at=stamped, updated_at=stamped))
        db.commit()
        before = db.query(NovaWorkSchedulerJob).one()
        before_updated = before.updated_at
        before_notes = before.notes
        evidence_a = scheduler_evidence(db, organization_id="org", owner_user_id="owner", at=at)
        evidence_b = scheduler_evidence(db, organization_id="org", owner_user_id="owner", at=at)
        after = db.query(NovaWorkSchedulerJob).one()
        assert evidence_a["last_heartbeat_at"] == stamped.isoformat()
        assert evidence_a["heartbeat_source"] in {"execution_ledger", "scheduler_job_ledger"}
        assert evidence_a["owner_refresh_is_not_worker_heartbeat"] is True
        assert evidence_b["last_heartbeat_at"] == evidence_a["last_heartbeat_at"]
        assert after.updated_at == before_updated
        assert after.notes == before_notes
        assert db.query(NovaWorkSchedulerJob).count() == 1


def test_failures_and_future_due_come_only_from_persisted_rows():
    engine = create_engine("sqlite://")
    NovaWorkSchedulerJob.__table__.create(engine)
    at = datetime(2026, 12, 11, 12, 0, tzinfo=timezone.utc)
    with Session(engine) as db:
        db.add(_job(
            id="1", job_id="NWJ-fail", period_key="AUTO_DISCOVERY:2026-12-11T08Z",
            status="FAILED", created_at=at - timedelta(hours=3), updated_at=at - timedelta(hours=3),
        ))
        db.add(_job(
            id="2", job_id="NWJ-next", period_key="AUTO_DISCOVERY:2026-12-11T14Z",
            status="PREPARED", created_at=at - timedelta(minutes=5), updated_at=at - timedelta(minutes=5),
            due_at=at + timedelta(hours=2),
        ))
        db.commit()
        evidence = scheduler_evidence(db, organization_id="org", owner_user_id="owner", at=at)
        assert evidence["failure_count"] == 1
        assert evidence["failures"][0]["run_id"] == "NWJ-fail"
        assert evidence["next_execution"]["run_id"] == "NWJ-next"
        assert evidence["next_run_source"] == "scheduler_job_ledger"
        assert evidence["dispatch_authorized"] is False


@pytest.fixture(scope="module")
def client() -> TestClient:
    ensure_auth_schema()
    seed_default_users()
    ensure_work_revenue_schema(app_engine)
    return TestClient(app)


def _headers(client: TestClient, email: str = "dispatcher@amicor.local") -> dict[str, str]:
    response = client.post("/api/auth/login", json={"email": email, "password": SEED_PASSWORD})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_dashboard_refresh_does_not_fabricate_worker_heartbeat(client: TestClient) -> None:
    headers = _headers(client)
    first = client.get("/api/nova/work/dashboard", headers=headers)
    assert first.status_code == 200, first.text
    body = first.json()
    scheduler = body["scheduler_evidence"]
    metrics = body["enterprise_metrics"]
    assert scheduler["owner_refresh_is_not_worker_heartbeat"] is True
    assert metrics["owner_refresh_is_not_worker_heartbeat"] is True
    assert metrics["production_verified"] is False
    # Without DB execution rows for this owner, heartbeat stays absent.
    # Do not invent one merely because the dashboard was refreshed.
    if scheduler.get("execution_records_observed", 0) == 0:
        assert scheduler["last_heartbeat_at"] is None
        assert scheduler["heartbeat_source"] == "none"
        assert metrics["scheduler_heartbeat_at"] is None
    heartbeat_before = scheduler.get("last_heartbeat_at")
    job_count_before = client.get("/api/nova/work/dashboard", headers=headers).json()["scheduler_evidence"].get(
        "execution_records_observed", 0
    )
    second = client.get("/api/nova/work/dashboard", headers=headers)
    assert second.status_code == 200, second.text
    again = second.json()["scheduler_evidence"]
    assert again.get("last_heartbeat_at") == heartbeat_before
    assert again.get("execution_records_observed", 0) == job_count_before
    assert again["owner_refresh_is_not_worker_heartbeat"] is True
    assert "estimated_pipeline" in body["enterprise_metrics"]
    assert "awarded_revenue" in body["enterprise_metrics"]
    assert "collected_revenue" in body["enterprise_metrics"]
    assert body["enterprise_metrics"]["estimated_pipeline"] != "fabricated"
    assert "Enterprise evidence" in (client.get("/nova/work").text)


def test_work_page_exposes_enterprise_evidence_surface(client: TestClient) -> None:
    html = client.get("/nova/work").text
    assert "Enterprise evidence (database only)" in html
    assert 'id="sched-heartbeat"' in html
    assert 'id="count-awarded"' in html
    assert 'id="count-collected"' in html
    assert "Owner refresh is not a worker heartbeat" in html
