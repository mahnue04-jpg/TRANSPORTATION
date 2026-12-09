"""Growth → Nova Central Intelligence bridge (existing event bus)."""

from __future__ import annotations

import os

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

os.environ["NOVA_GROWTH_AGENT_ENABLED"] = "true"
os.environ["NOVA_GROWTH_AGENT_VOICE_SIMULATOR"] = "true"

from app.core.nova.event_bus import nova_event_bus
from app.core.nova.growth_agent.nci_bridge import (
    publish_commercial_readiness,
    publish_growth_activity,
    publish_revenue_reporting_stub,
)
from app.core.nova.growth_agent.schema_ensure import ensure_growth_agent_schema
from app.core.nova.growth_agent.service import GrowthAgentService
from app.db.session import Base


@pytest.fixture()
def db(tmp_path, monkeypatch):
    monkeypatch.setenv("NOVA_MEMORY_PATH", str(tmp_path / "nova_memory.json"))
    # Reset memory store path if module already imported a default
    from app.core.nova import memory as mem

    mem.memory_store = mem.NovaMemoryStore(str(tmp_path / "nova_memory.json"))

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


def test_publish_growth_activity_replay_safe(db, tmp_path, monkeypatch):
    monkeypatch.setenv("NOVA_MEMORY_PATH", str(tmp_path / "m.json"))
    from app.core.nova import memory as mem

    mem.memory_store = mem.NovaMemoryStore(str(tmp_path / "m.json"))

    out = publish_growth_activity(
        "org-nci",
        action="appointment.book",
        entity_type="appointment",
        entity_id="appt-1",
        summary="Booked consult",
        payload={"token": "secret-should-redact", "service": "consult"},
    )
    assert out is not None
    assert out["published_count"] >= 1
    events = nova_event_bus.replay_events("org-nci", limit=10)
    assert any(e.get("event_type") == "growth.appointment.book" for e in events)
    blob = str(events)
    assert "secret-should-redact" not in blob


def test_commercial_readiness_publishes_nci(db, tmp_path, monkeypatch):
    monkeypatch.setenv("NOVA_MEMORY_PATH", str(tmp_path / "m2.json"))
    from app.core.nova import memory as mem

    mem.memory_store = mem.NovaMemoryStore(str(tmp_path / "m2.json"))

    svc = GrowthAgentService(db)
    # Minimal activate path may require profile helpers — call report with empty org still ok
    report = svc.commercial_readiness_report("org-ready")
    assert report["live_payments"] is False
    assert report["voice"]["live_telephony"] is False
    assert report["commercial_sale"] == "BLOCKED"
    assert report["nci"]["readiness_published"] >= 1
    assert report["nci"]["revenue_signal_published"] >= 1
    replay = nova_event_bus.replay_events("org-ready", limit=20)
    types = {e.get("event_type") for e in replay}
    assert "growth.commercial.readiness" in types or any("readiness" in (t or "") for t in types)
    assert any("revenue" in (t or "") for t in types)


def test_direct_readiness_helpers(tmp_path, monkeypatch):
    monkeypatch.setenv("NOVA_MEMORY_PATH", str(tmp_path / "m3.json"))
    from app.core.nova import memory as mem

    mem.memory_store = mem.NovaMemoryStore(str(tmp_path / "m3.json"))
    publish_commercial_readiness("org-x", {"ok": True, "live_payments": False})
    publish_revenue_reporting_stub(
        "org-x",
        {"window_days": 7, "inquiries": 1, "consented_leads": 1, "booked_appointments": 0, "opt_outs": 0},
    )
    events = nova_event_bus.replay_events("org-x", limit=10)
    assert len(events) >= 2


def test_real_audit_action_names_publish(tmp_path, monkeypatch):
    """Allowlist must match GrowthAgentService.audit / handoff_queue action strings."""
    monkeypatch.setenv("NOVA_MEMORY_PATH", str(tmp_path / "m4.json"))
    from app.core.nova import memory as mem

    mem.memory_store = mem.NovaMemoryStore(str(tmp_path / "m4.json"))
    for action in (
        "lead.update",
        "conversation.handoff",
        "workflow.execute",
        "profile.upsert",
        "handoff.create",
        "handoff.acknowledge",
        "handoff.resolve",
        "appointment.book",
    ):
        out = publish_growth_activity(
            "org-actions",
            action=action,
            entity_type="test",
            entity_id=f"id-{action}",
            summary=action,
        )
        assert out is not None and out["published_count"] >= 1, action
    types = {e.get("event_type") for e in nova_event_bus.replay_events("org-actions", limit=20)}
    assert "growth.lead.update" in types
    assert "growth.conversation.handoff" in types
    assert "growth.handoff.create" in types
