"""Hotfix: schedule schema normalization + authenticated welcome + safe rendering helpers."""

from __future__ import annotations

import os
import re
from pathlib import Path

os.environ["NOVA_CENTRAL_INTELLIGENCE_ENABLED"] = "true"
os.environ["NOVA_CI_EXECUTIVE_OWNER_EMAILS"] = "admin@amicor.local"
os.environ["NOVA_GROWTH_AGENT_ENABLED"] = "true"
os.environ.setdefault("TESTING", "true")

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.nova.central_intelligence.agent_ops import (
    _as_human_readable,
    agent_activity_dashboards,
)
from app.core.nova.central_intelligence.assistant import assistant_answer
from app.core.nova.growth_agent.schema_ensure import ensure_growth_agent_schema
from app.db import models as db_models
from app.db.session import Base
from tests.test_nova_central_intelligence_final_acceptance import _seed

OPS_MODEL_TABLES = [
    db_models.OperationsTask.__table__,
    db_models.OperationsAssignmentEvent.__table__,
    db_models.OperationsAcknowledgementEvent.__table__,
    db_models.OperationsHandoffEvent.__table__,
    db_models.OperationsNotificationEvent.__table__,
    db_models.OperationsResolutionEvent.__table__,
    db_models.OperationsClosureApprovalEvent.__table__,
]

MASTER_JS = (
    Path(__file__).resolve().parents[1]
    / "static"
    / "nova-central-intelligence"
    / "master.js"
)


def _db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    ensure_growth_agent_schema(bind=engine)
    Base.metadata.create_all(bind=engine, tables=OPS_MODEL_TABLES)
    return sessionmaker(bind=engine)()


def test_as_human_readable_normalizes_mixed_shapes():
    assert _as_human_readable("one", None, ["two", "", None], "one") == ["one", "two"]
    assert _as_human_readable(None) == []


def test_all_agents_return_human_readable_list():
    db = _db()
    org = "org-ci-render-hotfix"
    _seed(db, org)
    dash = agent_activity_dashboards(db, org)
    for agent_id in ("growth_engine", "work_revenue", "operations_agent"):
        next_sched = dash["by_id"][agent_id]["next_scheduled_execution"]
        assert isinstance(next_sched["human_readable"], list), agent_id
        assert all(isinstance(item, str) and item.strip() for item in next_sched["human_readable"]), agent_id


def test_assistant_welcome_accepts_empty_and_greetings():
    snapshot = {
        "organization_id": "org-x",
        "opportunity_research_history": {
            "authoritative_totals": {
                "raw_evaluations_last_cycle": 296,
                "unique_opportunities": 173,
                "verified_eligible_contracts": 14,
            }
        },
    }
    for message in ("", "hi", "hello", "welcome"):
        result = assistant_answer(snapshot, message)
        assert result["welcome"] is True
        assert "signed in" in result["answer"].lower()
        assert "173" in result["answer"]


def test_master_js_defensive_schedule_and_auth_separation():
    source = MASTER_JS.read_text(encoding="utf-8")
    assert "formatScheduleHumanReadable" in source
    assert "asStringList" in source
    assert "class AuthError" in source
    assert "loadAssistantWelcome" in source
    assert "runSection(" in source
    assert "((next.human_readable || []).filter" not in source
    assert "Workspace rendering issue" in source
    assert re.search(r"if \(err && err\.isAuthError\)", source)
    assert 'api("POST", "/api/nova/central-intelligence/assistant", { message: "" })' in source
