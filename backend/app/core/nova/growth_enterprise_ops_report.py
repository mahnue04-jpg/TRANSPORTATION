"""Store for Nova Growth → Enterprise operational reports.

Bidirectional Growth ↔ Enterprise link without new infrastructure:
Growth POSTs an authorized S2S ops snapshot; the enterprise dashboard
reads it into the `nova_growth` panel.

Persistence uses an existing writable data directory when available so
reports survive process restarts on the Render web service. Secret-looking
fields are never persisted.
"""
from __future__ import annotations

import json
import os
from collections.abc import Iterator
from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Lock
from typing import Any

try:
    import fcntl
except ImportError:  # pragma: no cover - non-POSIX fallback
    fcntl = None  # type: ignore[assignment]

_LOCK = Lock()
_REPORTS: dict[str, dict[str, Any]] = {}

# Hard caps — reject runaway payloads.
_MAX_KEYS = 64
_MAX_STRING = 4000
_MAX_LIST = 40
_MAX_BYTES = 256_000


def _persist_path() -> Path:
    configured = (os.environ.get("NOVA_GROWTH_OPS_REPORT_PATH") or "").strip()
    if configured:
        return Path(configured)
    # Render mounts this subdirectory, not its writable ephemeral parent.
    return Path("/data/onboarding_docs/nova_growth_ops_reports.json")


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


def _sanitize(value: Any, *, depth: int = 0) -> Any:
    if depth > 4:
        return None
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        return value[:_MAX_STRING]
    if isinstance(value, list):
        return [_sanitize(item, depth=depth + 1) for item in value[:_MAX_LIST]]
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for idx, (key, item) in enumerate(value.items()):
            if idx >= _MAX_KEYS:
                break
            safe_key = str(key)[:80]
            lowered = safe_key.lower()
            if any(token in lowered for token in ("token", "secret", "password", "authorization", "api_key")):
                continue
            out[safe_key] = _sanitize(item, depth=depth + 1)
        return out
    return str(value)[:_MAX_STRING]


@contextmanager
def _file_lock(path: Path) -> Iterator[None]:
    path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = path.with_name(f"{path.name}.lock")
    with open(lock_path, "a+", encoding="utf-8") as lock_file:
        if fcntl is not None:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            if fcntl is not None:
                fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)


def _read_persisted_strict(path: Path) -> dict[str, dict[str, Any]]:
    """Load persisted reports from disk; raise OSError on IO/parse failure so we never wipe."""
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return {}
    try:
        data = json.loads(raw)
    except (json.JSONDecodeError, TypeError, ValueError) as exc:
        raise OSError("Growth report store is unreadable or corrupted") from exc
    if not isinstance(data, dict):
        raise OSError("Growth report store is not a JSON object")
    cleaned: dict[str, dict[str, Any]] = {}
    for key, value in list(data.items())[:200]:
        if isinstance(value, dict) and value.get("organization_id"):
            cleaned[str(key)] = value
    return cleaned


def _load_persisted() -> None:
    path = _persist_path()
    try:
        cleaned = _read_persisted_strict(path)
    except OSError:
        return
    with _LOCK:
        _REPORTS.clear()
        _REPORTS.update(cleaned)


def _save_persisted(rows: dict[str, dict[str, Any]], *, path: Path | None = None) -> None:
    """Caller holds _LOCK and _file_lock. Never acknowledge a snapshot we cannot reload."""
    target = path or _persist_path()
    payload = json.dumps(rows, separators=(",", ":"), allow_nan=False).encode()
    if len(payload) > _MAX_BYTES or len(rows) > 200:
        raise OSError("Growth report store capacity exceeded")
    target.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=target.parent, delete=False) as f:
        tmp = Path(f.name)
        try:
            f.write(payload)
            f.flush()
            os.fsync(f.fileno())
        except BaseException:
            tmp.unlink(missing_ok=True)
            raise
    try:
        tmp.replace(target)
        fd = os.open(target.parent, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    finally:
        tmp.unlink(missing_ok=True)


_load_persisted()


def unattended_cron_blocked() -> dict[str, Any]:
    """Read-only diagnostic: never substitute a Health ISF heartbeat for Growth activity."""
    return {
        "ok": False,
        "code": "growth_machine_access_required",
        "unattended": False,
        "growth_tick_executed": False,
        "operations_report_written": False,
        "stripe_live_authorized": False,
        "automatic_outreach_authorized": False,
        "customer_charged": False,
    }


def store_ops_report(org_id: str, payload: dict[str, Any] | None) -> dict[str, Any]:
    org = str(org_id or "").strip()
    if not org:
        raise ValueError("organization_id required")
    body = _sanitize(payload if isinstance(payload, dict) else {})
    if not isinstance(body, dict):
        body = {}
    record = {
        "organization_id": org,
        "received_at": _utcnow(),
        "report": body,
        "source": "nova_growth_pilot_s2s",
        "durable": True,
    }
    path = _persist_path()
    with _LOCK:
        with _file_lock(path):
            existing = _read_persisted_strict(path)
            merged = {**existing, org: record}
            _save_persisted(merged, path=path)
            _REPORTS.clear()
            _REPORTS.update(merged)
    return deepcopy(record)


def _current_reports_snapshot() -> dict[str, dict[str, Any]]:
    path = _persist_path()
    with _LOCK:
        try:
            if path.is_file():
                fresh = _read_persisted_strict(path)
                _REPORTS.clear()
                _REPORTS.update(fresh)
        except OSError:
            pass
        return deepcopy(_REPORTS)


def get_ops_report(org_id: str | None) -> dict[str, Any] | None:
    org = str(org_id or "").strip()
    if not org:
        return None
    row = _current_reports_snapshot().get(org)
    return row if row else None


def latest_ops_authorization_echo() -> dict[str, Any]:
    """Safe Growth authorization echoes from the newest ops report (no secrets)."""
    rows = list(_current_reports_snapshot().values())
    if not rows:
        return {
            "ops_report_present": False,
            "stripe_live_authorized": False,
            "automatic_outreach_authorized": False,
            "received_at": None,
        }
    rows.sort(key=lambda r: str(r.get("received_at") or ""), reverse=True)
    top = rows[0]
    report = top.get("report") if isinstance(top.get("report"), dict) else {}
    return {
        "ops_report_present": True,
        "stripe_live_authorized": bool(report.get("stripe_live_authorized")),
        "automatic_outreach_authorized": bool(report.get("automatic_outreach_authorized")),
        "received_at": top.get("received_at"),
        "genuine_prospects": report.get("genuine_prospects"),
        "demo_leads": report.get("demo_leads"),
        "fictional_or_demo": report.get("fictional_or_demo"),
        "followups_queued": report.get("followups_queued"),
        "autonomous_runs": report.get("autonomous_runs"),
        "deploy_sha_short": report.get("deploy_sha_short") or (
            str(report.get("deploy_sha") or "")[:12] or None
        ),
    }


def clear_ops_reports_for_tests() -> None:
    with _LOCK:
        _REPORTS.clear()
    path = _persist_path()
    try:
        if path.is_file():
            path.unlink()
    except OSError:
        pass
