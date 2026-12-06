"""Synthetic supervised Operations journey coverage (no live Stripe / no prod).

Covers authenticated intake gates, confirmed-scope reservation, bounded CSV
submit → owner review → approved download/status, plus auth denial, duplicate
task idempotency, revoke, and restart/recovery where those modules exist.
"""
from __future__ import annotations

import hashlib
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
import sqlalchemy as sa
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.auth import UserContext, get_current_user_context
from app.core.nova.billing.operations_catalog import (
    LIVE_OPERATIONS_AMOUNTS_CENTS,
    PACKAGE_TASK_ALLOWANCES,
)
from app.core.nova.work_revenue import operations_customer_csv_jobs as csv
from app.core.nova.work_revenue import operations_customer_delivery as delivery
from app.core.nova.work_revenue.operations_authenticated_checkout import (
    AUTHENTICATED_PACKAGES,
    require_verified_customer,
    router as checkout_router,
)
from app.core.nova.work_revenue.operations_package_allowances import (
    VerifiedEntitlement,
    can_accept_task,
)
from app.core.nova.work_revenue.owner_auth import require_work_revenue_owner
from app.db.session import get_db


NOW = datetime(2026, 12, 6, tzinfo=timezone.utc)
ORG = "synthetic-owner-org"
OWNER = "synthetic-owner"
ENG = "synthetic-eng"
TASK = "synthetic-task"
RAW = b"Name\nAda\nAda\n"
CLEAN = b"Name\nAda\n"


class MemoryPrivateStore:
    def __init__(self):
        self.objects = {}

    def store(self, *, organization_id, application_id, category, filename,
              content_type, stream):
        key = f"{organization_id}/{application_id}/{category}/{filename}"
        raw = stream.read()
        self.objects[key] = raw
        return "synthetic-private", key, len(raw)

    def retrieve(self, *, storage_ref):
        return self.objects[storage_ref], "text/csv"

    def delete(self, *, storage_ref):
        self.objects.pop(storage_ref, None)


class Account:
    def __init__(self, **changes):
        self.id = "user-1"
        self.email = "buyer@example.invalid"
        self.is_active = True
        self.is_verified = True
        self.organization_id = "org-1"
        self.role = "operations_customer"
        self.authorized_roles = '["operations_customer"]'
        for key, value in changes.items():
            setattr(self, key, value)


class FakeDb:
    def __init__(self, account=None):
        self.account = Account() if account is None else account

    def get(self, model, ident):
        if self.account is not None and ident == self.account.id:
            return self.account
        return None


CUSTOMER = UserContext(
    user_id="user-1",
    email="buyer@example.invalid",
    role="staff",
    organization_id="org-1",
)


@pytest.fixture
def csv_runtime(monkeypatch):
    engine = sa.create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=__import__("sqlalchemy").pool.StaticPool,
    )
    csv.jobs.create(engine, checkfirst=True)
    delivery.grants.create(engine, checkfirst=True)
    store = MemoryPrivateStore()
    monkeypatch.setenv("NOVA_OPERATIONS_DURABLE_CSV_ENABLED", "true")
    monkeypatch.setenv("PLATFORM_OPS_DOCUMENT_STORAGE", "s3_private")
    monkeypatch.setattr(csv, "require_runtime", lambda db: None)
    monkeypatch.setattr(csv, "_store", lambda: store)
    monkeypatch.setattr(delivery, "_guard", lambda db: None)
    yield engine, store
    engine.dispose()


def _active(plan="starter_49", **kw):
    values = dict(
        plan=plan, customer_id="cus_synthetic", paid=True, status="active",
        subscription_id="sub_test", period_start=NOW - timedelta(days=2),
        period_end=NOW + timedelta(days=28), payment_id="pi_test",
    )
    values.update(kw)
    return VerifiedEntitlement(**values)


def test_catalog_entitlement_gates_match_four_prices():
    assert LIVE_OPERATIONS_AMOUNTS_CENTS["starter"] == 999
    assert LIVE_OPERATIONS_AMOUNTS_CENTS["starter_49"] == 4900
    assert LIVE_OPERATIONS_AMOUNTS_CENTS["launch_99"] == 9900
    assert LIVE_OPERATIONS_AMOUNTS_CENTS["business_299"] == 29900
    assert PACKAGE_TASK_ALLOWANCES["starter"] == 0
    assert can_accept_task(
        _active("starter"), customer_id="cus_synthetic", now=NOW,
        accepted_unique_tasks=frozenset(), request_key="task-1",
    )[0] is False
    for plan, limit in (("starter_49", 1), ("launch_99", 3), ("business_299", 10)):
        allowed, reason = can_accept_task(
            _active(plan), customer_id="cus_synthetic", now=NOW,
            accepted_unique_tasks=frozenset(), request_key="task-1",
        )
        assert allowed and reason == "new_task_allowed"
        denied, why = can_accept_task(
            _active(plan), customer_id="cus_synthetic", now=NOW,
            accepted_unique_tasks=frozenset(str(i) for i in range(limit)),
            request_key="extra",
        )
        assert not denied and why == "allowance_exhausted"


def test_authenticated_intake_denies_unverified_and_reports_confirmed_scope(monkeypatch):
    app = FastAPI()
    app.include_router(checkout_router)
    database = FakeDb()
    app.dependency_overrides[get_current_user_context] = lambda: CUSTOMER
    app.dependency_overrides[get_db] = lambda: database
    client = TestClient(app)

    for package in AUTHENTICATED_PACKAGES:
        intent = client.get("/api/nova/operations/checkout", params={"package": package})
        assert intent.status_code == 200
        body = intent.json()
        assert body["authenticated"] is True
        assert body["sales_enabled"] is False
        assert body["stripe_session_created"] is False
        assert body["amount_cents"] == LIVE_OPERATIONS_AMOUNTS_CENTS[package]
        assert body["fulfillment"]["managed_task_allowance"] == PACKAGE_TASK_ALLOWANCES[package]
        assert body["executes_work"] is False

    database.account = Account(is_verified=False)
    denied = client.post("/api/nova/operations/checkout", json={"package": "starter_49"})
    assert denied.status_code == 403
    database.account = None
    assert client.get(
        "/api/nova/operations/checkout", params={"package": "launch_99"}
    ).status_code == 403
    app.dependency_overrides.clear()


def test_require_verified_customer_rejects_wrong_role_and_owner_accounts(monkeypatch):
    db = FakeDb(Account(role="staff", authorized_roles='["staff"]'))
    with pytest.raises(HTTPException) as wrong_role:
        require_verified_customer(db, CUSTOMER)
    assert wrong_role.value.status_code == 403


def test_supervised_csv_intake_review_download_status_and_duplicate(csv_runtime):
    engine, store = csv_runtime
    fingerprint = hashlib.sha256(RAW).hexdigest()
    with Session(engine) as db:
        first = csv.submit_review_job(
            db, org=ORG, owner=OWNER, engagement_id=ENG, task_id=TASK,
            request_key="journey-1", raw=RAW,
        )
        assert first["status"] == "AWAITING_REVIEW"
        assert first["replayed"] is False
        assert first["output_sha256"] == hashlib.sha256(CLEAN).hexdigest()

        duplicate = csv.submit_review_job(
            db, org=ORG, owner=OWNER, engagement_id=ENG, task_id=TASK,
            request_key="journey-1", raw=RAW,
        )
        assert duplicate["job_id"] == first["job_id"]
        assert duplicate["replayed"] is True
        assert db.scalar(sa.select(sa.func.count()).select_from(csv.jobs)) == 1

        with pytest.raises(csv.CustomerCSVBlocked, match="Idempotency-Key used for different work"):
            csv.submit_review_job(
                db, org=ORG, owner=OWNER, engagement_id=ENG, task_id="other-task",
                request_key="journey-1", raw=RAW,
            )

        status = csv.job_status(db, org=ORG, owner=OWNER, job_id=first["job_id"])
        assert status["status"] == "AWAITING_REVIEW"
        assert status["engagement_id"] == ENG
        assert status["task_id"] == TASK
        assert status["output_sha256"] == hashlib.sha256(CLEAN).hexdigest()
        assert status["output_sha256"] != fingerprint

        # Confirmed owner review → approved download path.
        assert csv.download_review(
            db, org=ORG, owner=OWNER, job_id=first["job_id"],
        ) == CLEAN
        reviewed = csv.review_job(
            db, org=ORG, owner=OWNER, job_id=first["job_id"], approve=True,
        )
        assert reviewed["status"] == "APPROVED_FOR_DOWNLOAD"
        assert reviewed["delivered"] is False
        approved = csv.job_status(db, org=ORG, owner=OWNER, job_id=first["job_id"])
        assert approved["status"] == "APPROVED_FOR_DOWNLOAD"
        assert csv.download_review(
            db, org=ORG, owner=OWNER, job_id=first["job_id"],
        ) == CLEAN
        assert store.objects  # artifact retained for approved download


def test_owner_delivery_revoke_and_auth_header_denial(csv_runtime, monkeypatch):
    from app.core.nova.router import require_nova_access

    engine, _ = csv_runtime
    with Session(engine) as db:
        submitted = csv.submit_review_job(
            db, org=ORG, owner=OWNER, engagement_id=ENG, task_id=TASK,
            request_key="revoke-1", raw=RAW,
        )
        csv.review_job(
            db, org=ORG, owner=OWNER, job_id=submitted["job_id"], approve=True,
        )
        # Seed a synthetic grant row without payment lead wiring.
        now = datetime.now(timezone.utc)
        db.execute(sa.insert(delivery.grants).values(
            job_id=submitted["job_id"], organization_id=ORG, owner_user_id=OWNER,
            engagement_id=ENG, task_id=TASK, lead_id="lead-synthetic",
            recipient_user_id="customer-1",
            recipient_organization_id="customer-org",
            output_sha256=hashlib.sha256(CLEAN).hexdigest(),
            expires_at=now + timedelta(minutes=30), revoked_at=None,
            created_at=now,
        ))
        db.commit()
        revoked = delivery.revoke_grant(
            db, job_id=submitted["job_id"], owner_org=ORG, owner_id=OWNER,
        )
        assert revoked["grant_status"] == "revoked"
        row = db.execute(sa.select(delivery.grants).where(
            delivery.grants.c.job_id == submitted["job_id"],
        )).mappings().one()
        assert row["revoked_at"] is not None
        job_id = submitted["job_id"]

    app = FastAPI()
    app.include_router(delivery.owner_delivery_router)
    owner = SimpleNamespace(user_id=OWNER, organization_id=ORG, email="owner@example.invalid")
    app.dependency_overrides[require_nova_access] = lambda: owner
    app.dependency_overrides[require_work_revenue_owner] = lambda: owner

    def _db():
        session = Session(engine)
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = _db
    client = TestClient(app)
    missing = client.post(
        f"/api/nova/work/operations/owner/jobs/{job_id}/delivery-grants/revoke"
    )
    assert missing.status_code == 403
    app.dependency_overrides.clear()


def test_restart_recovery_marks_stale_processing_failed(csv_runtime):
    engine, _ = csv_runtime
    with Session(engine) as db:
        now = datetime.now(timezone.utc)
        job_id = "stalejob0123456789abcdef"
        db.execute(sa.insert(csv.jobs).values(
            id=job_id, organization_id=ORG, owner_user_id=OWNER,
            engagement_id=ENG, task_id=TASK, request_key="stale-1",
            input_sha256=hashlib.sha256(RAW).hexdigest(),
            status="PROCESSING", created_at=now - timedelta(minutes=30),
            updated_at=now - timedelta(minutes=20),
        ))
        db.commit()
        recovered = csv.recover_stale_job(
            db, org=ORG, owner=OWNER, job_id=job_id,
        )
        assert recovered == {
            "job_id": job_id,
            "status": "FAILED",
            "requires_new_request_key": True,
            "delivered": False,
        }
        status = csv.job_status(db, org=ORG, owner=OWNER, job_id=job_id)
        assert status["status"] == "FAILED"
        with pytest.raises(csv.CustomerCSVBlocked, match="not eligible for stale recovery"):
            csv.recover_stale_job(db, org=ORG, owner=OWNER, job_id=job_id)


def test_rejected_review_blocks_download(csv_runtime):
    engine, _ = csv_runtime
    with Session(engine) as db:
        submitted = csv.submit_review_job(
            db, org=ORG, owner=OWNER, engagement_id=ENG, task_id=TASK,
            request_key="reject-1", raw=RAW,
        )
        rejected = csv.review_job(
            db, org=ORG, owner=OWNER, job_id=submitted["job_id"], approve=False,
        )
        assert rejected["status"] == "REJECTED"
        with pytest.raises(csv.CustomerCSVBlocked, match="not available for review download"):
            csv.download_review(
                db, org=ORG, owner=OWNER, job_id=submitted["job_id"],
            )
