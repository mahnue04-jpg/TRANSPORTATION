from app.core.nova.snap_preview_gate import snap_test_preview_enabled


def test_snap_requires_both_local_test_flags(monkeypatch):
    for name in ("TESTING", "NOVA_SNAP_TEST_PREVIEW", "RENDER", "RENDER_SERVICE_ID", "APP_ENV", "AMICOR_ENVIRONMENT", "ENVIRONMENT", "RUNTIME_ENVIRONMENT"):
        monkeypatch.delenv(name, raising=False)
    assert not snap_test_preview_enabled()
    monkeypatch.setenv("NOVA_SNAP_TEST_PREVIEW", "1")
    assert not snap_test_preview_enabled()
    monkeypatch.setenv("TESTING", "true")
    assert snap_test_preview_enabled()
    monkeypatch.setenv("RENDER", "true")
    assert not snap_test_preview_enabled()
    monkeypatch.delenv("RENDER")
    monkeypatch.setenv("RENDER_SERVICE_ID", "test-service")
    assert not snap_test_preview_enabled()


def test_snap_rejects_production_environment_even_with_test_flags(monkeypatch):
    for name in ("APP_ENV", "AMICOR_ENVIRONMENT", "ENVIRONMENT", "RUNTIME_ENVIRONMENT", "RENDER", "RENDER_SERVICE_ID"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("TESTING", "true")
    monkeypatch.setenv("NOVA_SNAP_TEST_PREVIEW", "1")
    assert snap_test_preview_enabled()
    for name in ("APP_ENV", "AMICOR_ENVIRONMENT", "ENVIRONMENT", "RUNTIME_ENVIRONMENT"):
        for value in ("production", " PROD ", "live"):
            monkeypatch.setenv(name, value)
            assert not snap_test_preview_enabled()
        monkeypatch.delenv(name)
