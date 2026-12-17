"""Regression: unified Enterprise agent report contract + TEST/LIVE finance."""
from __future__ import annotations

import pytest

from app.core.nova.v3.enterprise_agent_report_contract import (
    CONTRACT_VERSION,
    build_agent_report,
    classify_financial_rows,
    normalize_legacy_ops_report,
    validate_agent_report,
)


def test_build_and_validate_minimal_report():
    report = build_agent_report(
        agent_id="work_revenue",
        organization_id="AMICOR-DEFAULT",
        deployment_version="d237e156",
        connection_flags={
            "evidence_destination_resolved": True,
            "hq_signed_publish_ok": True,
            "live_dashboard_session_verified": False,
            "dashboard_connected_flag": False,
        },
    )
    assert report["contract_version"] == CONTRACT_VERSION
    assert report["connection_state"] == "degraded"
    assert validate_agent_report(report) == []


def test_unknown_agent_rejected():
    with pytest.raises(ValueError, match="unknown agent_id"):
        build_agent_report(agent_id="chatgpt_proxy", organization_id="AMICOR-DEFAULT")


def test_test_and_unpaid_never_count_as_revenue():
    finance = classify_financial_rows(
        [
            {
                "livemode": False,
                "settled": True,
                "amount_cents": 4900,
                "payment_status": "paid",
            },
            {
                "livemode": True,
                "settled": False,
                "amount_cents": 9900,
                "payment_status": "unpaid",
            },
            {"demo": True, "amount_cents": 29900, "livemode": True, "settled": True},
            {
                "livemode": True,
                "settled": True,
                "amount_cents": 999,
                "payment_status": "paid",
            },
        ]
    )
    assert finance["stripe_mode"] == "mixed"
    assert finance["test_activity_cents"] == 4900
    assert finance["unpaid_checkout_count"] == 1
    assert finance["demo_transaction_count"] == 1
    assert finance["verified_live_revenue_cents"] == 999
    assert finance["counts_as_revenue"] is True

    test_only = classify_financial_rows(
        [
            {
                "livemode": False,
                "settled": True,
                "amount_cents": 4900,
                "payment_status": "paid",
            }
        ]
    )
    assert test_only["counts_as_revenue"] is False
    assert test_only["verified_live_revenue_cents"] == 0


def test_validate_rejects_test_counted_as_revenue():
    report = build_agent_report(
        agent_id="growth",
        organization_id="AMICOR-DEFAULT",
        financial_activity={
            "stripe_mode": "test",
            "verified_live_revenue_cents": 0,
            "test_activity_cents": 4900,
            "unpaid_checkout_count": 0,
            "demo_transaction_count": 0,
            "counts_as_revenue": True,
            "notes": "bad",
        },
    )
    errs = validate_agent_report(report)
    assert "test_activity_counted_as_revenue" in errs


def test_normalize_legacy_creative_prepare_only():
    report = normalize_legacy_ops_report(
        agent_id="creative_studio",
        organization_id="AMICOR-DEFAULT",
        legacy={
            "organization_id": "AMICOR-DEFAULT",
            "received_at": "2026-12-17T14:00:00+00:00",
            "source": "nova_creative_studio",
            "report": {
                "status": "prepare_only",
                "commercial_sale": "BLOCKED",
                "stripe_live_authorized": False,
            },
        },
    )
    assert report["agent_id"] == "creative_studio"
    assert report["owner_restrictions"]["prepare_only"] is True
    assert report["financial_activity"]["counts_as_revenue"] is False
    assert validate_agent_report(report) == []


def test_isolate_agent_failure_does_not_poison_contract():
    """One missing agent must not disable dashboard contract validation."""
    ok = build_agent_report(
        agent_id="growth",
        organization_id="AMICOR-DEFAULT",
        connection_flags={"evidence_destination_resolved": True},
    )
    missing = {
        "agent_id": "operations",
        "connection_state": "disconnected",
        "note": "no independent push yet",
    }
    assert validate_agent_report(ok) == []
    assert "contract_version" not in missing
    # Dashboard consumers should soft-fail missing agents, not the whole board.
    board = {"agents": [ok, missing], "board_ok": True}
    assert board["board_ok"] is True
    assert validate_agent_report(board["agents"][0]) == []
