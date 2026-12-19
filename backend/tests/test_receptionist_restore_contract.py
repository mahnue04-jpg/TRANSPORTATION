"""Unit tests for receptionist restore honesty contract (no network)."""

from __future__ import annotations

from app.receptionist_restore_contract import (
    classify_health_isf_main,
    classify_health_payload,
    classify_owner_surface,
    spend_blockers,
)


def test_voice_ready_does_not_imply_live_voice() -> None:
    result = classify_health_payload(
        {
            "status": "ok",
            "runtime": "receptionist",
            "commit": "9a4a41bff6aa",
            "voice_ready": True,
        }
    )
    assert result["is_slim_receptionist_runtime"] is True
    assert result["voice_ready"] is True
    assert result["implies_live_voice"] is False


def test_owner_surface_not_restored_when_html_and_auth_missing() -> None:
    # Matches live h799 probe set from 2026-12-16 evidence.
    result = classify_owner_surface(
        growth_html_status=404,
        static_index_status=404,
        auth_login_status=404,
        receptionist_status_http=401,
        simulator_run_http=401,
    )
    assert result["owner_surface_restored"] is False
    assert "owner_html_missing" in result["blockers"]
    assert "auth_login_unmounted" in result["blockers"]
    assert result["receptionist_api_auth_gated"] is True
    assert result["simulator_auth_gated"] is True


def test_owner_surface_restored_when_html_auth_and_apis_present() -> None:
    result = classify_owner_surface(
        growth_html_status=200,
        static_index_status=200,
        auth_login_status=422,
        receptionist_status_http=401,
        simulator_run_http=401,
    )
    assert result["owner_surface_restored"] is True
    assert result["blockers"] == []


def test_health_isf_main_is_not_receptionist_product() -> None:
    result = classify_health_isf_main(
        growth_agent_api_status=404,
        growth_page_title_marker="<title>AMICOR — Transport. Care. Connect.</title>",
    )
    assert result["growth_agent_receptionist_on_health_isf"] is False
    assert result["code_only_main_restore_feasible"] is False
    assert result["nova_growth_serves_platform_shell"] is True
    assert result["implies_live_voice"] is False


def test_recovered_health_isf_owner_ui_is_not_live_voice() -> None:
    result = classify_health_isf_main(
        growth_agent_api_status=404,
        growth_page_title_marker="<title>AMICOR Nova Growth Agent</title>",
    )
    assert result["nova_growth_serves_owner_ui"] is True
    assert result["implies_live_voice"] is False


def test_spend_blockers_prefer_reuse_h799() -> None:
    blockers = spend_blockers(free_postgres_held_by_490=True)
    assert blockers["reuse_existing_h799_paid_db"]["incremental_monthly_usd"] == 0
    assert blockers["new_isolated_postgres_while_490_holds_free_slot"][
        "incremental_monthly_usd"
    ] == 6
    assert blockers["agent_must_not_purchase"] is True
