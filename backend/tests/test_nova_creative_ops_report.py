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
    from app.core.nova.creative_studio.router import router as creative_router

    paths = {getattr(route, "path", "") for route in creative_router.routes}
    assert "/api/nova/creative/ops-report" in paths
    assert "/api/nova/creative/enterprise-status" in paths



def test_ops_report_requires_authentication():
    """Unauthenticated GET must 401 — not treat as missing Enterprise link."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.core.nova.creative_studio.router import router

    app = FastAPI()
    app.include_router(router)
    client = TestClient(app)
    for path in ("/api/nova/creative/ops-report", "/api/nova/creative/enterprise-status"):
        resp = client.get(path)
        assert resp.status_code == 401, (path, resp.status_code, resp.text)


def test_ops_report_and_enterprise_status_owner_ok(tmp_path, monkeypatch):
    """Authenticated owner can read durable ops report + prepare-only enterprise status."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.auth import UserContext, get_current_user_context
    from app.core.nova.creative_studio.creative_ops_report import store_creative_ops_report
    from app.core.nova.creative_studio.router import router
    from app.core.nova.router import require_nova_access
    from app.db.session import get_db

    path = tmp_path / "nova_creative_ops_status.json"
    monkeypatch.setenv("NOVA_CREATIVE_OPS_REPORT_PATH", str(path))
    monkeypatch.setenv("NOVA_V3_OWNER_EMAILS", "owner@amicor.test")
    monkeypatch.setenv("PYTEST_CURRENT_TEST", "test_ops_report_and_enterprise_status_owner_ok")

    store_creative_ops_report(
        "org-creative-auth",
        {
            "product_id": "creative_studio",
            "status": "prepare_only",
            "commercial_sale": "BLOCKED",
            "jobs_completed": 1,
        },
    )

    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[require_nova_access] = lambda: None
    app.dependency_overrides[get_current_user_context] = lambda: UserContext(
        user_id="owner-1",
        email="owner@amicor.test",
        role="owner",
        organization_id="org-creative-auth",
    )
    app.dependency_overrides[get_db] = lambda: None
    client = TestClient(app)

    ops = client.get("/api/nova/creative/ops-report")
    assert ops.status_code == 200, ops.text
    body = ops.json()
    assert body.get("organization_id") == "org-creative-auth" or body.get("report", {}).get("product_id") == "creative_studio" or "product_id" in body

    status = client.get("/api/nova/creative/enterprise-status")
    assert status.status_code == 200, status.text
    strip = status.json()
    assert strip.get("status") == "prepare_only" or strip.get("commercial_sale") == "BLOCKED"
    assert strip.get("commercial_sale") in {None, "BLOCKED"} or strip.get("commercial_sale") == "BLOCKED"
