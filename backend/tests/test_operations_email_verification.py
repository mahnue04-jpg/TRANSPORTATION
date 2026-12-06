"""No real emails, Stripe sessions or external database connections."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
import sqlalchemy as sa
from fastapi import HTTPException
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.db.models import User
from app.core.nova.work_revenue import operations_email_verification as verify


@pytest.fixture
def fixture(monkeypatch):
    engine = sa.create_engine("sqlite://", poolclass=StaticPool,
                              connect_args={"check_same_thread": False})
    User.__table__.create(engine)
    verify.proofs.create(engine)
    sent = []
    monkeypatch.setattr(verify, "_send_code", lambda email, code: sent.append((email, code)))
    with Session(engine) as db:
        for suffix in ("a", "b"):
            db.add(User(id="buyer-" + suffix, email=suffix + "@example.invalid",
                        organization_id="org-" + suffix, role="operations_customer",
                        hashed_password="synthetic-only", is_active=True, is_verified=True))
        db.commit()
        yield db, sent
    engine.dispose()


def context(suffix="a"):
    return SimpleNamespace(user_id="buyer-" + suffix,
                           organization_id="org-" + suffix,
                           email=suffix + "@example.invalid")


def test_proof_is_independent_of_platform_verified_flag(fixture):
    db, sent = fixture
    assert verify.has_email_ownership(db, context()) is False
    assert verify.request_email_proof(db, context()) == {"status": "verification_sent"}
    assert len(sent) == 1 and sent[0][0] == "a@example.invalid"
    code = sent[0][1]
    row = db.execute(sa.select(verify.proofs)).mappings().one()
    assert row["token_hash"] == verify._digest(code)
    assert row["token_hash"] != code
    assert verify.confirm_email_proof(db, context(), code) == {"status": "verified"}
    assert verify.has_email_ownership(db, context()) is True
    row = db.execute(sa.select(verify.proofs)).mappings().one()
    assert row["token_hash"] is None
    with pytest.raises(HTTPException) as exc:
        verify.confirm_email_proof(db, context(), code)
    assert exc.value.status_code == 400


def test_cross_account_and_wrong_code_do_not_consume_proof(fixture):
    db, sent = fixture
    verify.request_email_proof(db, context())
    code = sent[0][1]
    for account, supplied in ((context("b"), code), (context(), "x" * 43)):
        with pytest.raises(HTTPException) as exc:
            verify.confirm_email_proof(db, account, supplied)
        assert exc.value.status_code == 400
    assert verify.confirm_email_proof(db, context(), code)["status"] == "verified"
    assert not verify.has_email_ownership(db, context("b"))


def test_expired_code_and_resend_limit(fixture):
    db, sent = fixture
    verify.request_email_proof(db, context())
    with pytest.raises(HTTPException) as exc:
        verify.request_email_proof(db, context())
    assert exc.value.status_code == 429
    db.execute(verify.proofs.update().values(
        expires_at=datetime.now(timezone.utc)-timedelta(minutes=1)))
    db.commit()
    with pytest.raises(HTTPException) as exc:
        verify.confirm_email_proof(db, context(), sent[0][1])
    assert exc.value.status_code == 400


def test_identity_change_invalidates_proof(fixture):
    db, sent = fixture
    verify.request_email_proof(db, context())
    verify.confirm_email_proof(db, context(), sent[0][1])
    user = db.get(User, "buyer-a")
    user.auth_version = int(user.auth_version or 0) + 1
    db.commit()
    assert not verify.has_email_ownership(db, context())


def test_main_app_mailbox_verification_with_real_authenticated_sessions(monkeypatch):
    from fastapi.testclient import TestClient
    from app.auth import create_access_token
    from app.db.session import get_db
    from app.main import app

    engine = sa.create_engine("sqlite://", poolclass=StaticPool,
                              connect_args={"check_same_thread": False})
    User.__table__.create(engine)
    verify.proofs.create(engine)
    sent = []
    monkeypatch.setattr(verify, "_send_code", lambda email, code: sent.append((email, code)))
    monkeypatch.setenv("NOVA_STRIPE_LIVE_ENABLED", "false")
    monkeypatch.setenv("NOVA_OPERATIONS_CUSTOMER_SALES_ENABLED", "false")
    monkeypatch.setenv("NOVA_OPERATIONS_EMAIL_VERIFICATION_ENABLED", "false")
    with Session(engine) as db:
        for suffix in ("a", "b"):
            db.add(User(id="buyer-" + suffix, email=suffix + "@example.invalid",
                        organization_id="org-" + suffix, role="operations_customer",
                        authorized_roles='["operations_customer"]',
                        hashed_password="synthetic-only", is_active=True, is_verified=True))
        db.commit()

    def isolated_db():
        with Session(engine) as db:
            yield db

    def headers(suffix):
        token = create_access_token({"sub": "buyer-" + suffix,
                                     "role": "operations_customer", "auth_version": 0})
        return {"Authorization": "Bearer " + token}

    base = "/api/nova/operations/email-verification"
    app.dependency_overrides[get_db] = isolated_db
    try:
        client = TestClient(app)
        assert client.get(base).status_code == 401
        assert client.post(base + "/request", headers=headers("a")).status_code == 503
        assert sent == []
        monkeypatch.setenv("NOVA_OPERATIONS_EMAIL_VERIFICATION_ENABLED", "true")
        assert client.post(base + "/request").status_code == 401
        assert client.get(base, headers=headers("a")).json() == {"verified": False}
        requested = client.post(base + "/request", headers=headers("a"))
        assert requested.status_code == 200, requested.text
        assert requested.json() == {"status": "verification_sent"}
        assert len(sent) == 1
        code = sent[0][1]
        assert code not in requested.text
        denied = client.post(base + "/confirm", headers=headers("b"), json={"code": code})
        assert denied.status_code == 400
        confirmed = client.post(base + "/confirm", headers=headers("a"), json={"code": code})
        assert confirmed.status_code == 200, confirmed.text
        assert client.get(base, headers=headers("a")).json() == {"verified": True}
        assert client.get(base, headers=headers("b")).json() == {"verified": False}
        assert client.post(base + "/confirm", headers=headers("a"), json={"code": code}).status_code == 400
        assert client.post("/api/nova/operations/checkout", headers=headers("a"),
                           json={"package": "starter_49"}).status_code == 403
    finally:
        app.dependency_overrides.pop(get_db, None)
        engine.dispose()
