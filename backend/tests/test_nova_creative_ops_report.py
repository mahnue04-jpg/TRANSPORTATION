"""Creative Studio ops-report store + owner-facing enterprise reporting routes."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from app.core.nova.creative_studio.creative_ops_report import (
    build_creative_status_strip,
    clear_creative_ops_reports_for_tests,
    get_creative_ops_report,
    store_creative_ops_report,
)


@pytest.fixture(autouse=True)
def _isolated_ops_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    path = tmp_path / "nova_creative_ops_status.json"
    monkeypatch.setenv("NOVA_CREATIVE_OPS_REPORT_PATH", str(path))
    clear_creative_ops_reports_for_tests()
    yield
    clear_creative_ops_reports_for_tests()


def test_store_and_get_creative_ops_report_round_trip():
    stored = store_creative_ops_report(
        "org-creative-1",
        {
            "product_id": "creative_studio",
            "status": "prepare_only",
            "commercial_sale": "BLOCKED",
        },
    )
    assert stored["organization_id"] == "org-creative-1"
    assert stored["source"] == "nova_creative_studio"
    assert isinstance(stored.get("received_at"), str)
    loaded = get_creative_ops_report("org-creative-1")
    assert loaded is not None
    assert loaded["report"]["product_id"] == "creative_studio"
    assert loaded["report"]["commercial_sale"] == "BLOCKED"
    assert get_creative_ops_report("missing-org") is None


def test_build_creative_status_strip_is_prepare_only():
    strip = build_creative_status_strip(media={"durable": False, "media_root": "/tmp"})
    assert strip["product_id"] == "creative_studio"
    assert strip["status"] == "prepare_only"
    assert strip["commercial_sale"] == "BLOCKED"
    assert strip["publish_ready"] is False
    assert strip["external_publishing"] is False
    assert strip["owner_approval_required"] is True


def test_ops_report_endpoint_helpers_present_in_router():
    from app.core.nova.creative_studio import router as creative_router

    paths = {getattr(route, "path", "") for route in creative_router.router.routes}
    assert "/api/nova/creative/ops-report" in paths
    assert "/api/nova/creative/enterprise-status" in paths
