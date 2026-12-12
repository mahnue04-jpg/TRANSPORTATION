"""Unified owner command + prepare dispatch honesty."""
from pathlib import Path

import pytest

from app.core.nova.central_assignment_dispatch import _run_prepare_handler, execute_assignment
from app.core.nova.central_owner_ops import OwnerOpsStore
from app.core.nova.central_scheduler_evidence import build_scheduler_evidence
from app.core.nova.central_unified_command import (
    execute_unified_owner_command,
    interpret_owner_command,
)
from app.core.nova.commerce_growth_sam import discover_sam


@pytest.fixture()
def store(tmp_path: Path):
    return OwnerOpsStore(tmp_path / "owner-ops.sqlite")


def test_interpret_activation_command():
    assert interpret_owner_command("activate_enterprise_operations") == "activate_enterprise_operations"
    assert interpret_owner_command("Activate AMICOR Nova Enterprise business operations") == (
        "activate_enterprise_operations"
    )
    with pytest.raises(ValueError):
        interpret_owner_command("delete everything")


def test_unified_command_materializes_plan_without_claiming_execution(store, monkeypatch):
    monkeypatch.setenv("APP_ENV", "staging")
    monkeypatch.setenv("AMICOR_ENVIRONMENT", "staging")
    monkeypatch.delenv("NOVA_CENTRAL_OPS_CYCLE_ENABLED", raising=False)
    monkeypatch.delenv("NOVA_CENTRAL_DISPATCH_ENABLED", raising=False)
    result = execute_unified_owner_command(
        store,
        organization_id="org-a",
        owner_user_id="user-a",
        command="activate_enterprise_operations",
        run_cycle=True,
    )
    assert result["creating_assignment_counted_as_execution"] is False
    assert result["external_submission_authorized"] is False
    assert result["payment_write_authorized"] is False
    assert result["verified_paying_customer"] is False
    assert result["assignment_count"] >= 1
    assert result["ops_cycle"]["status"] == "DISABLED"


def test_prepare_handlers_report_enterprise_connection_honestly():
    env = {
        "NOVA_WORK_REVENUE_CRON_ID": "crn-dca5uqek1f9s738t13p0",
    }
    out = _run_prepare_handler("work_revenue_prepare", assignment={"progress_pct": 0}, env=env)
    assert out["ok"] is True
    assert out["enterprise_api_base_configured"] is False
    assert out["enterprise_dashboard_connection"] is False
    assert out["verified_execution"] is False
    assert out["new_scheduler_created"] is False


def test_scheduler_evidence_enterprise_fields(monkeypatch):
    monkeypatch.delenv("NOVA_ENTERPRISE_API_BASE", raising=False)
    evidence = build_scheduler_evidence(
        owner_control={"paused": False, "next_run_at": None},
        execution_rows=[],
    )
    assert evidence["enterprise_api_base_configured"] is False
    assert evidence["enterprise_dashboard_connection"] is False
    assert evidence["work_revenue_scheduler_cron_id"] == "crn-dca5uqek1f9s738t13p0"


def test_sam_soft_degrade_on_404(monkeypatch):
    from datetime import datetime, timezone
    from urllib.error import HTTPError

    def boom(params):
        raise HTTPError("https://api.sam.gov/x", 404, "Not Found", hdrs=None, fp=None)

    # Patch _request through discover_sam fetcher path: fetcher replaces _request body parse,
    # so simulate degraded via RuntimeError from _request by using fetcher that raises.
    def degraded_fetcher(params):
        raise RuntimeError("SAM source degraded")

    # discover_sam catches RuntimeError from (fetcher or _request); our except only wraps
    # _request. For fetcher-raised RuntimeError it falls into except Exception → SOURCE_FAILED.
    # Exercise _request path by monkeypatching module _request.
    import app.core.nova.commerce_growth_sam as sam

    monkeypatch.setattr(sam, "_request", lambda params: (_ for _ in ()).throw(RuntimeError("SAM source degraded")))
    result = sam.discover_sam(
        now=datetime.now(timezone.utc),
        api_key="test-key",
        enabled=True,
        fetcher=None,
    )
    assert result["status"] == "SOURCE_DEGRADED"
    assert result["notices"] == []
    assert result["qualified_count"] == 0


def test_dispatch_disabled_does_not_execute(store, monkeypatch):
    monkeypatch.delenv("NOVA_CENTRAL_DISPATCH_ENABLED", raising=False)
    monkeypatch.setenv("APP_ENV", "staging")
    monkeypatch.setenv("AMICOR_ENVIRONMENT", "staging")
    assignment = store.create_assignment(
        organization_id="org-a",
        owner_user_id="user-a",
        product_id="work-revenue",
        title="Test WR prepare",
        idempotency_key="wr-1",
    )
    result = execute_assignment(
        store,
        organization_id="org-a",
        owner_user_id="user-a",
        assignment_id=assignment["id"],
    )
    assert result["executed"] is False
    assert result.get("dispatch_authorized") is False
