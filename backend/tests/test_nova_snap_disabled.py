"""Run in a fresh process with NOVA_SNAP_TEST_PREVIEW unset or 0."""
import pytest
from fastapi.testclient import TestClient

from app.core.nova.snap_preview_gate import snap_test_preview_enabled


@pytest.mark.skipif(snap_test_preview_enabled(), reason="disabled-preview checks require a fresh disabled process")
def test_snap_disabled_routes_assets_and_schema():
    from app.main import app
    from app.db.session import engine, init_platform_db
    from sqlalchemy import inspect

    client = TestClient(app)
    for path in (
        "/nova/snap", "/nova/snap/", "/nova/snap/unregistered",
        "/api/nova/snap/status", "/api/nova/snap/conversations",
        "/static/nova-snap/index.html", "/static/nova-snap/snap.js",
        "/assets/nova-snap/index.html", "/assets/nova-snap/snap.js",
        "/assets/nova-snap%2Findex.html",
        "/static/other/../nova-snap/index.html",
    ):
        response = client.get(path, follow_redirects=False)
        assert response.status_code == 404, path
    for path in ("/api/nova/snap/calls", "/api/nova/snap/captures"):
        assert client.post(path, json={}).status_code == 404, path
    assert "camera=()" in client.get("/nova/snap").headers["permissions-policy"]
    assert not any(getattr(route, "path", "").startswith("/api/nova/snap") for route in app.routes)
    init_platform_db()
    assert not any(name.startswith("nova_snap_") for name in inspect(engine).get_table_names())
    assert any(getattr(route, "path", "") == "/nova/synapse" for route in app.routes)
