"""HTTP gates for controlled voice testing — simulator on, live voice hard-off."""

from __future__ import annotations

import os

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

os.environ["NOVA_GROWTH_AGENT_ENABLED"] = "true"

from app.auth import UserContext
from app.core.nova.growth_agent.flags import REAL_VOICE
from app.core.nova.growth_agent.schema_ensure import ensure_growth_agent_schema
from app.core.nova.growth_agent.tenant import require_growth_owner
from app.db.session import Base, get_db


@pytest.fixture()
def db_session():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    ensure_growth_agent_schema(bind=engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    try:
        yield session
    finally:
        session.close()


def _owner():
    return UserContext(
        user_id="voice-owner",
        email="voice-owner@example.invalid",
        role="admin",
        organization_id="voice-org",
    )


def test_real_voice_remains_hard_off():
    assert REAL_VOICE is False


def test_voice_simulator_disabled_returns_404(db_session, monkeypatch):
    monkeypatch.delenv("NOVA_GROWTH_AGENT_VOICE_SIMULATOR", raising=False)
    from app.core.nova.growth_agent.router import router

    app = FastAPI()
    app.include_router(router)

    def _db():
        yield db_session

    app.dependency_overrides[get_db] = _db
    app.dependency_overrides[require_growth_owner] = _owner
    with TestClient(app) as client:
        flags = client.get("/api/nova/growth-agent/flags")
        assert flags.status_code == 200
        assert flags.json()["flags"]["REAL_VOICE"] is False
        assert flags.json()["flags"]["VOICE_SIMULATOR"] is False
        denied = client.post(
            "/api/nova/growth-agent/voice/simulator/run",
            json={
                "called_number": "+15555550111",
                "caller_number": "+15555550100",
                "intent": "faq_answer",
                "utterance": "What are your hours?",
            },
        )
        assert denied.status_code == 404


def test_voice_webhook_rejects_unsigned_simulator_when_disabled(db_session, monkeypatch):
    monkeypatch.delenv("NOVA_GROWTH_AGENT_VOICE_SIMULATOR", raising=False)
    from app.core.nova.growth_agent.router import router

    app = FastAPI()
    app.include_router(router)

    def _db():
        yield db_session

    app.dependency_overrides[get_db] = _db
    with TestClient(app) as client:
        response = client.post(
            "/api/nova/growth-agent/voice/twilio/webhook",
            data={
                "To": "+15555550111",
                "From": "+15555550100",
                "CallSid": "CA-unsigned",
                "event_type": "faq_answer",
                "event_id": "evt-unsigned-1",
                "simulated": "true",
            },
        )
        assert response.status_code == 403
