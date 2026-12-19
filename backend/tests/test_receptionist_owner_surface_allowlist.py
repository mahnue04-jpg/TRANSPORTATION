"""Exercise the actual owner mount function without production credentials."""
import ast
import os
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import APIRouter, FastAPI
from fastapi.routing import APIRoute
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles


@pytest.mark.parametrize("missing_me", [False, True])
def test_owner_auth_allowlist(monkeypatch, tmp_path, missing_me):
    import sys
    from types import ModuleType

    source = Path(__file__).resolve().parents[1] / "app" / "receptionist_runtime.py"
    tree = ast.parse(source.read_text())
    function = next(n for n in tree.body if isinstance(n, ast.FunctionDef)
                    and n.name == "_mount_owner_surface")
    module = ast.Module(body=[function], type_ignores=[])
    router = APIRouter(prefix="/api/auth")
    async def endpoint():
        return {}
    router.add_api_route("/login", endpoint, methods=["POST"])
    if not missing_me:
        router.add_api_route("/me", endpoint, methods=["GET"])
    router.add_api_route("/register", endpoint, methods=["POST"])
    router.add_api_route("/deployment/seed-status", endpoint, methods=["GET"])
    auth = ModuleType("app.auth")
    auth.router = router
    monkeypatch.setitem(sys.modules, "app.auth", auth)
    app = FastAPI()
    ns = dict(app=app, os=os, _STATIC_DIR=str(tmp_path),
              StaticFiles=StaticFiles, FileResponse=FileResponse,
              JSONResponse=JSONResponse)
    exec(compile(module, str(source), "exec"), ns)
    if missing_me:
        with pytest.raises(RuntimeError, match="allowlist mismatch"):
            ns["_mount_owner_surface"]()
        assert not any(r.path.startswith("/api/auth/") for r in app.routes)
        return
    ns["_mount_owner_surface"]()
    ns["_mount_owner_surface"]()
    actual = [(r.path, m) for r in app.routes if isinstance(r, APIRoute)
              and r.path.startswith("/api/auth/") for m in r.methods]
    assert sorted(actual) == [("/api/auth/login", "POST"), ("/api/auth/me", "GET")]
    assert any(r.path == "/nova/growth" for r in app.routes)
