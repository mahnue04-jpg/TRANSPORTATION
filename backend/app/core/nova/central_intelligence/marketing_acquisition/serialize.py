"""JSON-safe marketing payloads — never include secrets or non-serializable values."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

_SECRET_KEYS = {
    "token",
    "access_token",
    "refresh_token",
    "api_token",
    "api_key",
    "client_secret",
    "password",
    "authorization",
    "x-mc-auth",
    "usertoken",
    "credentials_json",
    "private_key",
}


def _is_secret_key(key: str) -> bool:
    lowered = key.lower().replace("-", "_")
    if lowered in _SECRET_KEYS:
        return True
    if lowered.endswith(("_token", "_secret", "_password", "_key")) and not lowered.endswith(("_present", "_configured", "_ok", "_count")):
        return True
    if lowered in {"authorization", "usertoken", "credentials_json", "private_key"}:
        return True
    return False


def json_safe_marketing_payload(value: Any, *, depth: int = 0) -> Any:
    if depth > 12:
        return None
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, bytes):
        return f"<{len(value)}_bytes_redacted>"
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for key, item in value.items():
            name = str(key)
            if _is_secret_key(name):
                out[name] = "[redacted]"
                continue
            out[name] = json_safe_marketing_payload(item, depth=depth + 1)
        return out
    if isinstance(value, (list, tuple, set)):
        return [json_safe_marketing_payload(item, depth=depth + 1) for item in list(value)[:500]]
    return str(value)
