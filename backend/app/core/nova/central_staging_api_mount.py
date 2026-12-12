"""Mount UID dashboard session and lean workspace/language APIs on staging.

The isolated staging entrypoint only adds login/logout + Work & Revenue. The
hosted UID also needs browser-session bridging and lightweight dashboard /
language routes that do not require the full Nova workspace schema.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path

from fastapi import Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from app.auth import UserContext, get_current_user_context
from app.core.nova.language.catalog import SUPPORTED, status


class _LanguageUpdate(BaseModel):
    screen_language: str = Field(min_length=2, max_length=8)


def _language_store_path() -> Path:
    root = (
        os.getenv("NOVA_CENTRAL_INTELLIGENCE_PRIVATE_DIR")
        or os.getenv("NOVA_CENTRAL_OWNER_OPS_DATABASE")
        or ""
    ).strip()
    if root.endswith(".sqlite3") or root.endswith(".sqlite"):
        base = Path(root).parent
    elif root:
        base = Path(root)
    else:
        base = Path("/tmp")
    base.mkdir(parents=True, exist_ok=True)
    return base / "nova-language-preferences.json"


def _read_language_map() -> dict:
    path = _language_store_path()
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def _write_language_map(data: dict) -> None:
    path = _language_store_path()
    path.write_text(json.dumps(data, sort_keys=True), encoding="utf-8")


def _language_payload(code: str, persisted: bool) -> dict:
    body = status(code)
    body["persisted"] = persisted
    body["workspace_fallback"] = False
    return body


def mount_uid_dashboard_staging_routes(app) -> None:
    """Attach browser-session + lean dashboard/language routes used by the UID."""
    from app import auth as auth_module

    app.add_api_route(
        "/api/auth/browser-session",
        auth_module.browser_session_cookie,
        methods=["POST"],
    )

    @app.get("/api/nova/workspace/dashboard")
    def staging_workspace_dashboard(
        user: UserContext = Depends(get_current_user_context),
    ):
        # Staging UID needs a signed-in dashboard shell; project persistence is
        # owned by the full Nova workspace service and stays out of this pin.
        _ = user
        return {
            "recent_work": [],
            "recent_conversations": [],
            "recent_files": [],
            "active_projects": [],
            "saved_searches": [],
            "assistant_history": [],
            "staging_lean_dashboard": True,
        }

    @app.get("/api/nova/workspace/transfers")
    def staging_workspace_transfers(
        user: UserContext = Depends(get_current_user_context),
    ):
        _ = user
        return []

    @app.get("/api/nova/language")
    def staging_read_language(
        response: Response,
        user: UserContext = Depends(get_current_user_context),
    ):
        response.headers["Cache-Control"] = "no-store"
        stored = _read_language_map().get(str(user.user_id)) or {}
        code = str(stored.get("screen_language") or "en").strip().lower()
        if code not in SUPPORTED:
            return _language_payload("en", False)
        return _language_payload(code, True)

    @app.put("/api/nova/language")
    def staging_update_language(
        payload: _LanguageUpdate,
        response: Response,
        user: UserContext = Depends(get_current_user_context),
    ):
        response.headers["Cache-Control"] = "no-store"
        code = payload.screen_language.strip().lower()
        if code not in SUPPORTED:
            raise HTTPException(
                status_code=422,
                detail="That screen language is not in the shared Nova catalog yet.",
            )
        data = _read_language_map()
        data[str(user.user_id)] = {
            "screen_language": code,
            "organization_id": str(user.organization_id or ""),
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
        _write_language_map(data)
        return _language_payload(code, True)

    # Keep Request import referenced for FastAPI dependency introspection stability
    # when auth.browser_session_cookie is mounted as a plain route.
    _ = Request
