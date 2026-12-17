"""Enterprise agent board — soft-isolation and honest unwired rows."""
from __future__ import annotations

from app.core.nova.v3.enterprise_agent_board import (
    build_enterprise_agent_board,
    persist_agent_heartbeat,
)
from app.core.nova.v3.enterprise_agent_report_contract import validate_agent_report


def test_board_always_ok_with_seven_agents(tmp_path, monkeypatch):
    monkeypatch.setenv("NOVA_ENTERPRISE_AGENT_BOARD_PATH", str(tmp_path / "board.json"))
    board = build_enterprise_agent_board(organization_id="AMICOR-DEFAULT")
    assert board["board_ok"] is True
    assert board["agent_count"] == 7
    ids = {row["report"]["agent_id"] for row in board["agents"]}
    assert ids == {
        "growth",
        "work_revenue",
        "creative_studio",
        "operations",
        "receptionist",
        "communications",
        "casting_auditions",
    }
    # Unwired agents disconnected, not inventing revenue
    for row in board["agents"]:
        assert row["isolation"]["board_disabled"] is False
        assert row["report"]["financial_activity"]["counts_as_revenue"] is False
        assert validate_agent_report(row["report"]) == []


def test_board_with_wr_flags_is_degraded_not_connected(tmp_path, monkeypatch):
    monkeypatch.setenv("NOVA_ENTERPRISE_AGENT_BOARD_PATH", str(tmp_path / "board.json"))
    board = build_enterprise_agent_board(
        organization_id="AMICOR-DEFAULT",
        deployment_version="d237e156",
        work_revenue_flags={
            "evidence_destination_resolved": True,
            "hq_signed_publish_ok": True,
            "live_dashboard_session_verified": False,
            "dashboard_connected_flag": False,
        },
        work_revenue_meta={
            "deployed_git_commit": "d237e156",
            "cycle_status": "accepted",
            "last_accepted_at": "2026-12-17T14:02:00+00:00",
        },
    )
    wr = next(r for r in board["agents"] if r["report"]["agent_id"] == "work_revenue")
    assert wr["report"]["connection_state"] == "degraded"
    assert wr["report"]["scheduled_execution"]["independent_push"] is True


def test_heartbeat_promotes_unwired_to_unverified(tmp_path, monkeypatch):
    monkeypatch.setenv("NOVA_ENTERPRISE_AGENT_BOARD_PATH", str(tmp_path / "board.json"))
    persist_agent_heartbeat(
        "operations",
        organization_id="AMICOR-DEFAULT",
        payload={"schedule_status": "manual_heartbeat", "independent_push": False},
    )
    board = build_enterprise_agent_board(organization_id="AMICOR-DEFAULT")
    ops = next(r for r in board["agents"] if r["report"]["agent_id"] == "operations")
    assert ops["report"]["connection_state"] == "unverified"
    assert ops["report"]["last_successful_heartbeat"]


def test_stale_heartbeat_marks_stale_not_live(tmp_path, monkeypatch):
    from datetime import datetime, timedelta, timezone

    from app.core.nova.v3.enterprise_agent_board import heartbeat_is_stale

    monkeypatch.setenv("NOVA_ENTERPRISE_AGENT_BOARD_PATH", str(tmp_path / "board.json"))
    old = (datetime.now(timezone.utc) - timedelta(hours=8)).isoformat()
    assert heartbeat_is_stale(old) is True
    path = tmp_path / "board.json"
    path.write_text(
        '{"updated_at":"%s","organization_id":"AMICOR-DEFAULT","agents":{"operations":'
        '{"organization_id":"AMICOR-DEFAULT","received_at":"%s","payload":{"schedule_status":"old"}}}}'
        % (old, old),
        encoding="utf-8",
    )
    board = build_enterprise_agent_board(organization_id="AMICOR-DEFAULT")
    ops = next(r for r in board["agents"] if r["report"]["agent_id"] == "operations")
    assert ops["report"]["connection_state"] == "stale"


def test_board_persists_across_reload(tmp_path, monkeypatch):
    """Restart/persistence: disk heartbeats survive a fresh board build."""
    monkeypatch.setenv("NOVA_ENTERPRISE_AGENT_BOARD_PATH", str(tmp_path / "board.json"))
    persist_agent_heartbeat(
        "communications",
        organization_id="AMICOR-DEFAULT",
        payload={"schedule_status": "prepare_only_local_heartbeat", "draft_count": 0},
    )
    # Simulate process restart by rebuilding from the same path.
    board = build_enterprise_agent_board(organization_id="AMICOR-DEFAULT")
    comms = next(r for r in board["agents"] if r["report"]["agent_id"] == "communications")
    assert comms["report"]["last_successful_heartbeat"]
    assert (tmp_path / "board.json").is_file()


def test_refresh_prepare_only_writes_three_agents(tmp_path, monkeypatch):
    from app.core.nova.v3.enterprise_agent_board import refresh_prepare_only_agent_heartbeats

    monkeypatch.setenv("NOVA_ENTERPRISE_AGENT_BOARD_PATH", str(tmp_path / "board.json"))
    written = refresh_prepare_only_agent_heartbeats(organization_id="AMICOR-DEFAULT", db=None)
    assert set(written) >= {"operations", "receptionist", "communications"}
    board = build_enterprise_agent_board(organization_id="AMICOR-DEFAULT")
    for aid in ("operations", "receptionist", "communications"):
        row = next(r for r in board["agents"] if r["report"]["agent_id"] == aid)
        assert row["report"]["connection_state"] in {"unverified", "stale"}
        assert row["report"]["financial_activity"]["counts_as_revenue"] is False