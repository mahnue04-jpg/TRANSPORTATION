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
