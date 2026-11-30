"""Executive experience acceptance for Central Intelligence Master Workspace."""

from __future__ import annotations

import os
from pathlib import Path

os.environ["NOVA_CENTRAL_INTELLIGENCE_ENABLED"] = "true"
os.environ["NOVA_CI_EXECUTIVE_OWNER_EMAILS"] = "admin@amicor.local"
os.environ["NOVA_GROWTH_AGENT_ENABLED"] = "true"
os.environ.setdefault("TESTING", "true")
# Do not force SYNTHETIC_FULFILLMENT off at import time — that pollutes sibling suites.

from app.core.nova.central_intelligence.assistant import assistant_answer
from app.core.nova.central_intelligence.health import verify_agent_health
from app.core.nova.central_intelligence.product_registry import product_registry_snapshot
from app.core.nova.central_intelligence.release import rehearse_activation
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.nova.growth_agent.schema_ensure import ensure_growth_agent_schema
from app.db import models as db_models
from app.db.session import Base
from tests.test_nova_central_intelligence_final_acceptance import _seed

STATIC = Path(__file__).resolve().parents[1] / "static" / "nova-central-intelligence"
OPS_MODEL_TABLES = [
    db_models.OperationsTask.__table__,
    db_models.OperationsAssignmentEvent.__table__,
    db_models.OperationsAcknowledgementEvent.__table__,
    db_models.OperationsHandoffEvent.__table__,
    db_models.OperationsNotificationEvent.__table__,
    db_models.OperationsResolutionEvent.__table__,
    db_models.OperationsClosureApprovalEvent.__table__,
]


def test_executive_shell_hides_developer_controls_and_keeps_design():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    css = (STATIC / "master.css").read_text(encoding="utf-8")
    js = (STATIC / "master.js").read_text(encoding="utf-8")
    assert 'id="signed-out-session"' in html
    assert 'id="signed-in-session"' in html
    assert "Sign in" in html
    assert "fulfill-prospect" not in html
    assert "Grant durable owner approval" not in html
    assert "Connect authorized fulfillment" not in html
    assert "issue #542" not in html.lower()
    assert "Master Workspace · issue" not in html
    assert "login-password" in js
    assert "passwordInput.value = \"\"" in js or "passwordInput.value = ''" in js
    assert "clearWorkspaceDom" in js
    assert "amicor_session" in js
    assert "amicor_growth_token" in js
    assert "--bg: #0b0f14" in css
    assert "@media (max-width: 880px)" in css
    for section in (
        "overview", "master", "agents", "customers", "pipeline", "contracts",
        "operations", "finance", "products", "approvals", "security", "reports",
        "assistant", "settings",
    ):
        assert f'data-section="{section}"' in html


def test_idle_services_are_online_not_degraded():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    ensure_growth_agent_schema(bind=engine)
    Base.metadata.create_all(bind=engine, tables=OPS_MODEL_TABLES)
    db = sessionmaker(bind=engine)()
    org = "org-ci-exec-health"
    _seed(db, org)
    health = verify_agent_health(db, org)
    assert health["assumed_online"] is False
    by_id = {item["id"]: item for item in health["agents"]}
    assert by_id["growth_engine"]["state"] == "online"
    assert by_id["growth_engine"]["activity_level"] in {"idle", "active", "ready"}
    assert by_id["operations_agent"]["state"] == "online"
    # Work & Revenue stays online when storage exists; offline only if table missing.
    assert by_id["work_revenue"]["state"] in {"online", "offline"}
    if by_id["work_revenue"]["state"] == "online":
        assert by_id["work_revenue"]["activity_level"] in {"idle", "active", "ready"}
        assert by_id["work_revenue"]["state"] != "degraded"
    assert "idle services stay online" in (health.get("classification_policy") or "").lower()
    db.close()


def test_assistant_uses_business_language_and_marks_unavailable():
    reply = assistant_answer(
        {
            "organization_id": "org-x",
            "executive_overview": {
                "growth_prospects": 0,
                "actual_prospects": 0,
                "synthetic_prospects": 0,
                "pending_approvals": 0,
                "real_authorized_revenue_usd": 0,
                "synthetic_revenue_usd": 0,
                "emergency_paused": False,
                "agents_verified_online": ["central_intelligence"],
            },
            "agent_activity": {"health": {"agents": [], "verified_online": []}},
            "financial_intelligence": {
                "real": {"authorized_total_usd": 0},
                "pending": {"total_usd": 0},
                "synthetic": {"actual_charge_usd": 0, "customer_charged": False},
                "period_summaries": {"available": False},
                "estimates": {"available": False},
                "unavailable": [],
            },
            "customers_and_opportunities": [],
            "contracts_and_proposals": [],
            "opportunity_lifecycle": {"available": False},
            "product_management": {"registry": {"count": 29}},
            "security_and_emergency": {"emergency_paused": False},
            "master_intelligence": {"executive_summary": "Private read-only mode."},
        },
        "What is our financial performance?",
    )
    assert reply["accurate_to_snapshot"] is True
    assert "authorized revenue" in reply["answer"].lower()
    assert "unavailable" in " ".join(reply["missing_information"]).lower() or "period" in reply["answer"].lower()
    assert "customer_charged=" not in reply["answer"]


def test_product_registry_has_descriptions_and_audiences():
    snap = product_registry_snapshot()
    assert snap["count"] >= 25
    v3 = next(p for p in snap["products"] if p["id"] == "nova_v3_lab")
    assert v3["audience"] == "internal"
    assert "laboratory" in (v3.get("description") or "").lower() or "development" in (v3.get("description") or "").lower()
    demo = next(p for p in snap["products"] if p["id"] == "nova_master_demo")
    assert demo["audience"] == "preview"
    assert demo["integration_contract"]["capabilities"]["operational_claim"] is False


def test_release_package_still_blocks_synthetic_and_mail():
    report = rehearse_activation(
        {
            "NOVA_CENTRAL_INTELLIGENCE_ENABLED": "true",
            "NOVA_CI_SYNTHETIC_FULFILLMENT_ENABLED": "false",
            "NOVA_STRIPE_LIVE_ENABLED": "false",
        }
    )
    assert report["synthetic_fulfillment_must_stay_disabled_initially"] is True
    assert report["migration_plan"]["repeat_growth_migration"] is False
