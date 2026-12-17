"""Consent-aware click and conversion tracking for Creative Studio commercials.

Events persist on the existing Render disk pattern (no new infrastructure).
Growth Agent / Enterprise Dashboard read summaries via creative ops report.
"""

from __future__ import annotations

import json
import os
import tempfile
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

try:
    import fcntl
except ImportError:  # pragma: no cover
    fcntl = None  # type: ignore[assignment]

_STORE_LOCK = threading.Lock()

CTA_INTENTS = frozenset(
    {"visit_website", "learn_more", "book_appointment", "buy_now", "qr_scan"}
)


def _persist_path() -> Path:
    configured = str(os.getenv("NOVA_CREATIVE_CLICK_EVENTS_PATH") or "").strip()
    if configured:
        return Path(configured)
    if Path("/data/onboarding_docs").is_dir():
        return Path("/data/onboarding_docs/nova_creative_click_events.json")
    return Path(tempfile.gettempdir()) / "nova_creative_click_events.json"


def _read_store(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"events": []}
    except (OSError, ValueError):
        return {"events": []}
    if isinstance(data, dict) and isinstance(data.get("events"), list):
        return data
    return {"events": []}


def _write_store(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = path.with_suffix(path.suffix + ".lock")
    with _STORE_LOCK:
        with lock_path.open("a+", encoding="utf-8") as lock_file:
            if fcntl is not None:
                fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
            try:
                serialized = json.dumps(payload, indent=2, sort_keys=True)
                tmp_path: str | None = None
                try:
                    with tempfile.NamedTemporaryFile(
                        mode="w",
                        encoding="utf-8",
                        dir=path.parent,
                        prefix=f".{path.name}.",
                        suffix=".tmp",
                        delete=False,
                    ) as tmp_file:
                        tmp_path = tmp_file.name
                        tmp_file.write(serialized)
                        tmp_file.flush()
                        os.fsync(tmp_file.fileno())
                    os.replace(tmp_path, path)
                    tmp_path = None
                finally:
                    if tmp_path is not None:
                        try:
                            os.unlink(tmp_path)
                        except OSError:
                            pass
            finally:
                if fcntl is not None:
                    fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)


def record_conversion_event(
    *,
    organization_id: str | None,
    project_id: str,
    asset_id: str | None,
    cta_intent: str,
    destination: str,
    consent_granted: bool,
    platform: str | None = None,
    user_agent: str | None = None,
) -> dict[str, Any]:
    """Append a conversion event only when consent_granted is true."""
    if not consent_granted:
        return {
            "recorded": False,
            "reason": "consent_required",
            "consent_granted": False,
        }
    intent = str(cta_intent or "").strip().lower()
    if intent not in CTA_INTENTS:
        return {
            "recorded": False,
            "reason": "invalid_intent",
            "consent_granted": True,
        }
    org = (
        str(organization_id or "").strip()
        or str(os.getenv("AMICOR_DEFAULT_ORG_ID") or "AMICOR-DEFAULT").strip()
        or "AMICOR-DEFAULT"
    )
    event = {
        "organization_id": org,
        "project_id": str(project_id or "").strip(),
        "asset_id": str(asset_id or "").strip() or None,
        "cta_intent": intent,
        "destination": str(destination or "").strip(),
        "consent_granted": True,
        "platform": str(platform or "").strip() or None,
        "user_agent": (str(user_agent or "").strip() or None),
        "ts": datetime.now(timezone.utc).isoformat(),
        "source": "nova_creative_interactive_player",
    }
    path = _persist_path()
    store = _read_store(path)
    events = list(store.get("events") or [])
    events.append(event)
    # Keep a bounded window for disk safety.
    store["events"] = events[-5000:]
    store["updated_at"] = event["ts"]
    _write_store(path, store)
    return {"recorded": True, "event": event}


def conversion_summary(
    *,
    organization_id: str | None = None,
    project_id: str | None = None,
) -> dict[str, Any]:
    """Aggregate consent-granted clicks for Growth / Enterprise reporting."""
    store = _read_store(_persist_path())
    events = [e for e in (store.get("events") or []) if isinstance(e, dict)]
    org = str(organization_id or "").strip()
    project = str(project_id or "").strip()
    if org:
        events = [e for e in events if str(e.get("organization_id") or "") == org]
    if project:
        events = [e for e in events if str(e.get("project_id") or "") == project]
    by_intent: dict[str, int] = {}
    for event in events:
        intent = str(event.get("cta_intent") or "unknown")
        by_intent[intent] = by_intent.get(intent, 0) + 1
    return {
        "product_id": "creative_studio",
        "name": "AMICOR Creative Studio",
        "consent_aware": True,
        "total_clicks": len(events),
        "by_intent": by_intent,
        "latest_ts": events[-1]["ts"] if events else None,
        "growth_reporting": True,
        "enterprise_reporting": True,
        "paid_advertising": False,
        "external_publishing": False,
    }
