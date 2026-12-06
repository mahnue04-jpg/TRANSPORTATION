"""Synthetic supervised Operations journey gates and catalog reconciliation.

Covers auth, duplicate intake, revoke, and restart fences without live Stripe,
hosted S3, or production data. Reuses durable CSV mechanics from #541/#559.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.core.nova.billing.operations_catalog import (
    LIVE_OPERATIONS_AMOUNTS,
    LIVE_OPERATIONS_PACKAGES,
    LIVE_OPERATIONS_PRICES,
    catalog_is_reconciled,
)
from app.core.nova.router import require_nova_access
from app.core.nova.work_revenue import operations_customer_csv_jobs as jobs
from app.core.nova.work_revenue import operations_owner_csv_api as api
from app.core.nova.work_revenue import operations_starter_payment_binding as payment_binding
from app.core.nova.work_revenue.operations_authenticated_checkout import (
    AUTHENTICATED_PACKAGES,
)
from app.core.nova.work_revenue.operations_package_allowances import LIMITS
from app.core.nova.work_revenue.operations_subscription_entitlement import PRICES
from app.core.nova.work_revenue.operations_supervised_journey import (
    SCOPE_CONFIRMATION,
    journey_status_snapshot,
    require_confirmed_scope,
    require_owner_identity,
    require_payment_entitlement,
)
from app.core.nova.work_revenue.owner_auth import require_work_revenue_owner
from app.db.session import get_db
from app.modules.marketing.operations_billing import AGENT_PLANS


class MemoryStore:
    def __init__(self):
        self.objects = {}

    def store(self, *, organization_id, application_id, category, filename,
              content_type, stream):
        key = f"{organization_id}/{application_id}/{filename}"
        content = stream.read()
        self.objects[key] = content
        return "synthetic", key, len(content)

    def retrieve(self, *, storage_ref):
        return self.objects[storage_ref], "text/csv"

    def delete(self, *, storage_ref):
        del self.objects[storage_ref]


@pytest.fixture
def harness(monkeypatch):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=__import__("sqlalchemy").pool.StaticPool,
    )
    jobs.metadata.create_all(engine)
    store = MemoryStore()
    monkeypatch.setattr(jobs, "require_runtime", lambda db: None)
    monkeypatch.setattr(jobs, "_store", lambda: store)
    monkeypatch.setattr(payment_binding, "require_paid_starter", lambda *args, **kwargs: None)
    eng = {
        "engagement_id": "eng-a",
        "organization_id": "org-a",
        "owner_user_id": "owner-a",
        "status": "ACTIVE",
        "blockers": None,
        "tasks": [{
            "task_id": "task-a",
            "title": "CSV cleanup",
            "status": "READY",
            "classification": "NOVA",
            "responsible_party": "NOVA",
            "review_required": True,
            "required_owner_input": None,
            "blocked_reason": None,
            "depends_on_task_id": None,
        }],
    }
    monkeypatch.setattr(api.service, "get_engagement", lambda *a, **kw: eng)
    owner = SimpleNamespace(user_id="owner-a", organization_id="org-a", role="admin")
    app = FastAPI()
    app.include_router(api.router, prefix="/api/nova/work")
    app.dependency_overrides[require_nova_access] = lambda: owner
    app.dependency_overrides[require_work_revenue_owner] = lambda: owner

    def db_session():
        with Session(engine) as db:
            yield db

    app.dependency_overrides[get_db] = db_session
    with TestClient(app) as client:
        yield client, eng, store, owner, engine
    engine.dispose()


def create(client, *, key="req-a", body=b"Name\nAda\nAda\n", headers=None):
    sent = {
        "Content-Type": "text/csv",
        "X-Nova-File-Name": "test.csv",
        "Idempotency-Key": key,
        "X-Nova-Scope-Confirmed": SCOPE_CONFIRMATION,
    }
    if headers:
        sent.update(headers)
    return client.post(
        "/api/nova/work/operations/durable/engagements/eng-a/tasks/task-a/jobs",
        headers=sent,
        content=body,
    )


def test_live_catalog_reconciles_four_paid_packages():
    assert catalog_is_reconciled() is True
    assert LIVE_OPERATIONS_AMOUNTS == {
        "starter": 999,
        "starter_49": 4900,
        "launch_99": 9900,
        "business_299": 29900,
    }
    assert set(LIVE_OPERATIONS_PRICES) == set(LIVE_OPERATIONS_AMOUNTS)
    assert AUTHENTICATED_PACKAGES["starter"]["amount_cents"] == 999
    assert AUTHENTICATED_PACKAGES["starter_49"]["amount_cents"] == 4900
    assert AGENT_PLANS["starter_49"]["amount_cents"] == 4900
    assert AGENT_PLANS["launch_99"]["amount_cents"] == 9900
    assert AGENT_PLANS["business_299"]["amount_cents"] == 29900
    assert PRICES == {"launch_99": 9900, "business_299": 29900}
    assert LIMITS == {"starter_49": 1, "launch_99": 3, "business_299": 10}
    assert LIVE_OPERATIONS_PACKAGES["starter"]["managed_task_allowance"] == 0


def test_payment_entitlement_and_scope_gates():
    assert require_payment_entitlement(
        package="starter_49",
        paid=True,
        entitlement_active=True,
        amount_cents=4900,
    ).allowed is True
    assert require_payment_entitlement(
        package="starter_49",
        paid=True,
        entitlement_active=True,
        amount_cents=4999,
    ).reason == "amount_mismatch"
    assert require_payment_entitlement(
        package="starter",
        paid=True,
        entitlement_active=True,
        amount_cents=999,
    ).reason == "package_not_managed_task"
    assert require_confirmed_scope(SCOPE_CONFIRMATION).allowed is True
    assert require_confirmed_scope("no").allowed is False
    assert require_owner_identity(
        owner_user_id="owner-a", organization_id="org-a", role="admin",
    ).allowed is True
    assert require_owner_identity(
        owner_user_id="owner-a", organization_id="global", role="admin",
    ).allowed is False


def test_auth_scope_and_duplicate_intake(harness):
    client, eng, store, _, _ = harness
    assert create(client, headers={"X-Nova-Scope-Confirmed": "no"}).status_code == 403
    created = create(client)
    assert created.status_code == 202, created.text
    job_id = created.json()["job_id"]
    replay = create(client)
    assert replay.status_code == 202
    assert replay.json()["job_id"] == job_id
    assert replay.json()["replayed"] is True
    assert len(store.objects) == 1
    assert create(client, body=b"Name\nOther\n").status_code == 409
    eng["tasks"][0]["title"] = "Research market"
    assert create(client, key="req-wrong-type").status_code == 409


def test_owner_review_status_download_and_revoke_engagement(harness):
    client, eng, _, _, _ = harness
    job_id = create(client).json()["job_id"]
    status = client.get(f"/api/nova/work/operations/durable/jobs/{job_id}")
    assert status.status_code == 200
    assert status.json()["status"] == "AWAITING_REVIEW"
    download = client.get(f"/api/nova/work/operations/durable/jobs/{job_id}/download")
    assert download.status_code == 200
    assert download.content == b"Name\nAda\n"
    assert download.headers["X-Nova-Delivery-Status"] == "not-delivered"
    approved = client.post(
        f"/api/nova/work/operations/durable/jobs/{job_id}/review",
        json={"approve": True},
    )
    assert approved.status_code == 200
    assert approved.json()["status"] == "APPROVED_FOR_DOWNLOAD"
    assert approved.json()["delivered"] is False
    readiness = client.get(
        f"/api/nova/work/operations/durable/jobs/{job_id}/delivery-readiness"
    )
    assert readiness.status_code == 200
    assert readiness.json()["customer_delivery_ready"] is False
    eng["status"] = "BLOCKED"
    for path, method in [
        (f"/api/nova/work/operations/durable/jobs/{job_id}", "get"),
        (f"/api/nova/work/operations/durable/jobs/{job_id}/download", "get"),
        (f"/api/nova/work/operations/durable/jobs/{job_id}/review", "post"),
    ]:
        result = getattr(client, method)(
            path, **({"json": {"approve": True}} if method == "post" else {})
        )
        assert result.status_code == 409


def test_payment_binding_gate_blocks_intake(harness, monkeypatch):
    client, _, store, _, _ = harness

    def deny_payment(*args, **kwargs):
        raise api.HTTPException(503, "Starter payment binding not enabled")

    monkeypatch.setattr(payment_binding, "require_paid_starter", deny_payment)
    result = create(client)
    assert result.status_code == 503
    assert store.objects == {}


def test_revoked_payment_blocks_delivery_readiness(harness, monkeypatch):
    client, _, store, _, _ = harness
    job_id = create(client).json()["job_id"]
    assert client.post(
        f"/api/nova/work/operations/durable/jobs/{job_id}/review",
        json={"approve": True},
    ).status_code == 200
    url = f"/api/nova/work/operations/durable/jobs/{job_id}/delivery-readiness"
    monkeypatch.setattr(
        payment_binding,
        "require_paid_starter",
        lambda *args, **kwargs: (_ for _ in ()).throw(
            api.HTTPException(409, "Payment binding revoked")
        ),
    )
    assert client.get(url).status_code == 409
    monkeypatch.setattr(payment_binding, "require_paid_starter", lambda *args, **kwargs: None)
    key = next(iter(store.objects))
    store.objects[key] = b"tampered"
    assert client.get(url).status_code == 503


def test_restart_recover_requires_owner_action_and_stale_window(harness):
    client, _, _, owner, engine = harness
    job_id = create(client).json()["job_id"]
    # Force PROCESSING + stale timestamp, then restart through the owner fence.
    with Session(engine) as db:
        stale = datetime.now(timezone.utc) - timedelta(minutes=20)
        db.execute(
            jobs.jobs.update().where(jobs.jobs.c.id == job_id).values(
                status="PROCESSING",
                updated_at=stale,
                output_ref=None,
                output_sha256=None,
            )
        )
        db.commit()
    denied = client.post(f"/api/nova/work/operations/durable/jobs/{job_id}/recover")
    assert denied.status_code == 403
    recovered = client.post(
        f"/api/nova/work/operations/durable/jobs/{job_id}/recover",
        headers={"X-Nova-Owner-Action": "recover-stale-csv-job"},
    )
    assert recovered.status_code == 200, recovered.text
    assert recovered.json()["status"] == "FAILED"
    assert recovered.json()["requires_new_request_key"] is True
    # Restart uses a new request key; the old key remains bound to FAILED work.
    restarted = create(client, key="req-restart")
    assert restarted.status_code == 202
    assert restarted.json()["job_id"] != job_id
    assert restarted.json()["status"] == "AWAITING_REVIEW"
    snapshot = journey_status_snapshot(
        package="starter_49",
        paid=True,
        entitlement_active=True,
        amount_cents=4900,
        scope_confirmed=SCOPE_CONFIRMATION,
        job_status="APPROVED_FOR_DOWNLOAD",
        delivery_granted=True,
        delivery_revoked=False,
    )
    assert snapshot["catalog_reconciled"] is True
    assert snapshot["live_stripe_charge"] is False
    assert snapshot["ready_for_customer_download"] is True
    revoked = journey_status_snapshot(
        package="starter_49",
        paid=True,
        entitlement_active=True,
        amount_cents=4900,
        scope_confirmed=SCOPE_CONFIRMATION,
        job_status="APPROVED_FOR_DOWNLOAD",
        delivery_granted=True,
        delivery_revoked=True,
    )
    assert revoked["ready_for_customer_download"] is False
    assert revoked["steps"]["approved_download_or_status"]["reason"] == "revoked"


def test_queued_path_fail_closed_on_commercial_candidate(harness):
    client, _, store, _, _ = harness
    result = client.post(
        "/api/nova/work/operations/queued/engagements/eng-a/tasks/task-a/jobs",
        headers={
            "Content-Type": "text/csv",
            "X-Nova-File-Name": "synthetic.csv",
            "X-Nova-Scope-Confirmed": SCOPE_CONFIRMATION,
            "X-Nova-Owner-Action": "queue-csv-for-owner-review",
            "Idempotency-Key": "synthetic-queued-1",
        },
        content=b"name\nSample\n",
    )
    assert result.status_code == 503
    assert store.objects == {}


def test_payment_revoked_during_storage_blocks_artifact(harness, monkeypatch):
    client, _, store, _, engine = harness
    original_store = store.store
    active = True

    def verify(*args, **kwargs):
        if not active:
            raise api.HTTPException(409, "Payment binding revoked")

    def store_then_revoke(**kwargs):
        nonlocal active
        saved = original_store(**kwargs)
        active = False
        return saved

    monkeypatch.setattr(payment_binding, "require_paid_starter", verify)
    monkeypatch.setattr(store, "store", store_then_revoke)
    response = create(client, key="revoked-during-storage")
    assert response.status_code == 409
    assert store.objects == {}
    with Session(engine) as db:
        row = db.execute(jobs.jobs.select().where(
            jobs.jobs.c.request_key == "revoked-during-storage"
        )).mappings().one()
        assert row["status"] == "FAILED"
        assert row["output_ref"] is None
        assert row["output_sha256"] is None


def test_revoked_payment_blocks_owner_approval(harness, monkeypatch):
    client, _, _, _, _ = harness
    job_id = create(client).json()["job_id"]
    def deny(*args, **kwargs):
        raise api.HTTPException(409, "Payment binding revoked")
    monkeypatch.setattr(payment_binding, "require_paid_starter", deny)
    result = client.post(
        f"/api/nova/work/operations/durable/jobs/{job_id}/review",
        json={"approve": True},
    )
    assert result.status_code == 409
    status = client.get(f"/api/nova/work/operations/durable/jobs/{job_id}")
    assert status.json()["status"] == "AWAITING_REVIEW"


def test_scope_change_during_storage_blocks_artifact(harness, monkeypatch):
    client, engagement, store, _, engine = harness
    original_store = store.store
    def store_then_block(**kwargs):
        saved = original_store(**kwargs)
        engagement["status"] = "BLOCKED"
        return saved
    monkeypatch.setattr(store, "store", store_then_block)
    response = create(client, key="scope-blocked-during-storage")
    assert response.status_code == 409
    assert store.objects == {}
    with Session(engine) as db:
        row = db.execute(jobs.jobs.select().where(
            jobs.jobs.c.request_key == "scope-blocked-during-storage"
        )).mappings().one()
        assert row["status"] == "FAILED"
        assert row["output_ref"] is None
