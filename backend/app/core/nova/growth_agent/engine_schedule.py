"""Durable Growth engine schedule. Default off. The loop starts only when the flag is on."""

from __future__ import annotations

import logging
import threading
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4
from zoneinfo import ZoneInfo

from sqlalchemy.exc import OperationalError, ProgrammingError

from app.core.nova.growth_agent.flags import engine_schedule_enabled

logger = logging.getLogger("amicor.nova.growth_agent.engine_schedule")


def _zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name or "America/Chicago")
    except Exception:
        return ZoneInfo("America/Chicago")


def schedule_windows(moment: datetime, timezone_name: str) -> dict[str, str]:
    local = moment.astimezone(_zone(timezone_name))
    hour = local.hour - (local.hour % 2)
    day = local.date().isoformat()
    bucket = f"{day}T{hour:02d}"
    return {
        "discover": f"discover:{day}",
        "monitor": f"monitor:{bucket}",
        "follow_up": f"follow:{bucket}",
        "report": f"report:{day}",
    }


def _paused_schedule_result(windows: dict[str, str] | None = None) -> dict[str, Any]:
    return {
        "status": "paused",
        "paused": True,
        "windows": windows or {},
        "discover": {"status": "paused", "paused": True, "messages_sent": 0, "live_send": False, "charge": False},
        "monitor": {"status": "paused", "paused": True, "replies": 0, "messages_sent": 0, "live_send": False, "charge": False},
        "follow_up": {"status": "paused", "paused": True, "dispatched": 0, "messages_sent": 0, "live_send": False, "charge": False},
        "report": {"status": "paused", "paused": True, "messages_sent": 0, "live_send": False, "charge": False},
        "messages_sent": 0,
        "cost_usd": 0,
        "live_send": False,
        "charge": False,
        "claimed": False,
    }


def run_due(engine, org_id: str, *, now: datetime, actor_user_id: str | None) -> dict[str, Any]:
    """One claim per window: daily discovery, two-hour replies, two-hour follow-up, daily report."""
    if not engine_schedule_enabled():
        return {
            "status": "schedule_disabled",
            "messages_sent": 0,
            "cost_usd": 0,
            "live_send": False,
            "charge": False,
        }
    settings = engine.settings_for(org_id)
    profile = engine.svc._profile(org_id)
    timezone_name = profile.timezone if profile is not None else "America/Chicago"
    windows = schedule_windows(now, timezone_name)
    if settings.emergency_paused:
        # Do not claim durable windows while paused so resume can still run them.
        return _paused_schedule_result(windows)
    discovery = engine.run(
        org_id,
        now=now,
        records=None,
        replies=[],
        actor_user_id=actor_user_id,
        window_key=windows["discover"],
    )
    monitor = engine.durable(
        org_id,
        windows["monitor"],
        now,
        lambda: engine.collect_replies(org_id, now=now, actor_user_id=actor_user_id),
    )
    follow = engine.durable(
        org_id,
        windows["follow_up"],
        now,
        lambda: engine.dispatch_ready(org_id, now=now, actor_user_id=actor_user_id),
    )
    report = engine.durable(
        org_id,
        windows["report"],
        now,
        lambda: engine.daily_report(org_id, discovery),
    )
    return {
        "status": "scheduled",
        "windows": windows,
        "discover": discovery,
        "monitor": monitor,
        "follow_up": follow,
        "report": report,
        "messages_sent": int((follow or {}).get("messages_sent") or 0),
        "cost_usd": 0,
        "live_send": bool((follow or {}).get("live_send")),
        "charge": False,
    }


class EngineScheduleLoop:
    """Polls saved pilots. Daily discovery, two-hour replies, two-hour follow-up, daily report."""

    def __init__(self, session_factory) -> None:
        self.session_factory = session_factory
        self.scheduler_id = f"ga-engine-{uuid4().hex[:8]}"
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def run_once(self, *, now: datetime | None = None) -> dict[str, Any]:
        if not engine_schedule_enabled():
            return {
                "status": "schedule_disabled",
                "organizations": 0,
                "messages_sent": 0,
                "live_send": False,
                "cost_usd": 0,
                "charge": False,
            }
        from app.core.nova.growth_agent.engine import GrowthEngine
        from app.core.nova.growth_agent.errors import GrowthAgentError
        from app.core.nova.growth_agent.models import GaEngineSettings

        moment = now or datetime.now(timezone.utc)
        db = self.session_factory()
        processed = 0
        skipped = 0
        try:
            rows = db.query(GaEngineSettings).all()
            engine = GrowthEngine(db)
            for row in rows:
                org_id = row.organization_id
                if row.emergency_paused:
                    skipped += 1
                    continue
                try:
                    engine.scheduled_tick(org_id, now=moment, actor_user_id="engine-schedule")
                    # Independent CI discovery + durable reports (no browser session).
                    try:
                        from app.core.nova.central_intelligence.background_ops import (
                            run_organization_background_tick,
                        )

                        run_organization_background_tick(
                            db,
                            org_id,
                            actor_user_id="engine-schedule",
                        )
                    except Exception:
                        logger.exception(
                            "CI background discovery/report tick failed org=%s",
                            org_id,
                        )
                    processed += 1
                except GrowthAgentError:
                    skipped += 1
            return {
                "status": "scheduled",
                "organizations": processed,
                "skipped": skipped,
                "messages_sent": 0,
                "live_send": False,
                "cost_usd": 0,
                "charge": False,
                "browser_required": False,
            }
        except (OperationalError, ProgrammingError):
            db.rollback()
            return {
                "status": "storage_unavailable",
                "organizations": 0,
                "messages_sent": 0,
                "live_send": False,
                "cost_usd": 0,
                "charge": False,
            }
        finally:
            db.close()

    def run_loop(self, *, poll_seconds: float = 900.0) -> None:
        self._stop.clear()
        while not self._stop.is_set():
            if not engine_schedule_enabled():
                self._stop.wait(max(1.0, float(poll_seconds)))
                continue
            try:
                self.run_once()
            except Exception:
                logger.exception("growth engine schedule tick failed id=%s", self.scheduler_id)
            self._stop.wait(max(1.0, float(poll_seconds)))

    def start_background(self, *, poll_seconds: float = 900.0) -> threading.Thread:
        if self._thread and self._thread.is_alive():
            return self._thread
        self._stop.clear()
        self._thread = threading.Thread(
            target=self.run_loop,
            kwargs={"poll_seconds": poll_seconds},
            name=f"nova-ga-engine-{self.scheduler_id}",
            daemon=True,
        )
        self._thread.start()
        return self._thread

    def join(self, timeout: float | None = 5.0) -> None:
        self._stop.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=timeout)


_RUNTIME_ENGINE: EngineScheduleLoop | None = None
_RUNTIME_LOCK = threading.Lock()


def start_runtime_engine_schedule(session_factory, *, poll_seconds: float = 900.0) -> EngineScheduleLoop | None:
    """Start the loop only when NOVA_GROWTH_ENGINE_SCHEDULE_ENABLED is on. Live send stays off."""
    global _RUNTIME_ENGINE
    if not engine_schedule_enabled():
        return None
    with _RUNTIME_LOCK:
        if _RUNTIME_ENGINE and _RUNTIME_ENGINE._thread and _RUNTIME_ENGINE._thread.is_alive():
            return _RUNTIME_ENGINE
        loop = EngineScheduleLoop(session_factory)
        loop.start_background(poll_seconds=poll_seconds)
        _RUNTIME_ENGINE = loop
        logger.info("Nova Growth engine schedule started id=%s", loop.scheduler_id)
        return loop


def stop_runtime_engine_schedule(timeout: float = 5.0) -> None:
    global _RUNTIME_ENGINE
    with _RUNTIME_LOCK:
        loop = _RUNTIME_ENGINE
        _RUNTIME_ENGINE = None
    if loop:
        loop.join(timeout=timeout)
