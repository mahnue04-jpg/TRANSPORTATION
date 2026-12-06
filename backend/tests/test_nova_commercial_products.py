"""Central Intelligence commercial-products aggregator."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from app.core.nova.commercial_products import commercial_products_report
from app.core.nova.growth_agent.nci_bridge import (
    publish_commercial_readiness,
    publish_growth_activity,
    publish_revenue_reporting_stub,
)


@pytest.fixture()
def memory(tmp_path, monkeypatch):
    monkeypatch.setenv("NOVA_MEMORY_PATH", str(tmp_path / "nova_memory.json"))
    from app.core.nova import memory as mem

    mem.memory_store = mem.NovaMemoryStore(str(tmp_path / "nova_memory.json"))
    return tmp_path


def test_commercial_products_aggregates_growth_and_optional_vl(memory, monkeypatch):
    org = "org-commercial-ci"
    publish_growth_activity(
        org,
        action="appointment.book",
        entity_type="appointment",
        entity_id="appt-1",
        summary="Booked",
    )
    publish_commercial_readiness(org, {"ok": True, "live_payments": False})
    publish_revenue_reporting_stub(
        org,
        {"window_days": 7, "inquiries": 2, "consented_leads": 1, "booked_appointments": 1, "opt_outs": 0},
    )

    vl_path = Path(memory) / "vl-nci.json"
    vl_path.write_text(
        json.dumps(
            [
                {
                    "event_id": "vl-1",
                    "event_type": "voiceledger.entitlement_issued",
                    "timestamp": "2026-12-06T00:00:00+00:00",
                    "severity": "info",
                    "correlation_id": "cs_test_1",
                    "operational_context": {"commercial_sale": "BLOCKED", "live_payments": False},
                }
            ]
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("NOVA_NCI_REPORT_PATH", str(vl_path))

    report = commercial_products_report(None, org, limit=50)
    assert report["commercial_sale"] == "BLOCKED"
    assert report["live_payments"] is False
    assert report["live_telephony"] is False
    growth = report["products"]["growth_agent"]
    assert growth["counts"]["activity"] >= 1
    assert growth["counts"]["readiness"] >= 1
    assert growth["counts"]["revenue_signals"] >= 1
    vl = report["products"]["voiceledger_pro"]
    assert vl["report_path_configured"] is True
    assert vl["counts"]["events"] == 1
    assert vl["events"][0]["event_type"] == "voiceledger.entitlement_issued"
    blob = json.dumps(report)
    assert "sk_live_" not in blob
    assert "whsec_" not in blob
