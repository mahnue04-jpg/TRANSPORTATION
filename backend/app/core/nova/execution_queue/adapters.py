"""Product adapters that reuse verified existing interfaces.

Creative Studio is status-only. No paid render, no outreach, no LIVE charges,
no external Work & Revenue submission.
"""

from __future__ import annotations

from typing import Any, Callable

from sqlalchemy.orm import Session

from app.auth import UserContext

Adapter = Callable[..., dict[str, Any]]

PRODUCT_PRIORITY = {
    "paid_opportunity": 10,
    "work_revenue": 20,
    "moneymaker": 30,
    "growth": 40,
    "operations": 50,
    "creative_studio": 60,
}

PRODUCT_KIND = {
    "paid_opportunity": "qualify_paid_opportunity",
    "work_revenue": "prepare_and_discover",
    "moneymaker": "discover_qualify",
    "growth": "read_ops_status",
    "operations": "read_ops_status",
    "creative_studio": "read_status",
}

PRODUCT_PROVIDER = {
    "paid_opportunity": "commercial",
    "work_revenue": "work_revenue",
    "moneymaker": "moneymaker",
    "growth": "growth",
    "operations": "operations",
    "creative_studio": "creative_studio",
}


def _safe(result: dict[str, Any]) -> dict[str, Any]:
    result.setdefault("external_submission", False)
    result.setdefault("automatic_outreach", False)
    result.setdefault("stripe_live_authorized", False)
    result.setdefault("fabricated_revenue", False)
    result.setdefault("customer_charged_live", False)
    return result


def _classify_source_failure(exc: Exception) -> str:
    text = f"{type(exc).__name__}: {exc}".lower()
    if "401" in text or "403" in text or "api key" in text or "credential" in text or "unauthorized" in text:
        return "missing_credentials"
    if "429" in text or "quota" in text:
        return "quota_exhausted"
    if "timeout" in text or "404" in text or "5" == text[:1] or "outage" in text or "unavailable" in text:
        return "source_outage"
    return "failed"


def run_work_revenue(db: Session, organization_id: str, user: UserContext | None, payload: dict[str, Any]) -> dict[str, Any]:
    from app.core.nova.work_revenue.flags import discovery_diagnostics, live_discovery_enabled
    from app.core.nova.work_revenue.schema_ensure import ensure_work_revenue_schema
    from app.core.nova.work_revenue.v2_scheduler import prepare_jobs
    from app.core.nova.work_revenue.v2_status import monitoring_snapshot

    ensure_work_revenue_schema(db.get_bind())
    diagnostics = discovery_diagnostics()
    prepared = {"created": [], "skipped": []}
    snapshot: dict[str, Any] = {}
    if user is not None:
        try:
            prepared = prepare_jobs(db, organization_id=organization_id, user=user)
        except Exception as exc:
            return _safe(
                {
                    "product": "work_revenue",
                    "outcome": _classify_source_failure(exc),
                    "error": f"{type(exc).__name__}: {exc}"[:400],
                    "source_count": 0,
                    "qualified_count": 0,
                    "discovery": diagnostics,
                }
            )
        try:
            snapshot = monitoring_snapshot(db, organization_id=organization_id, user=user)
        except Exception:
            snapshot = {}
    discovery_result: dict[str, Any] | None = None
    source_count = 0
    qualified_count = 0
    outcome = "succeeded"
    if live_discovery_enabled() and user is not None and not payload.get("skip_live_discovery"):
        try:
            from app.core.nova.v3.autopilot_cycle import run_autopilot_cycle

            discovery_result = run_autopilot_cycle(db, organization_id=organization_id, user=user)
            source_count = int(discovery_result.get("ranked_count") or discovery_result.get("selected_count") or 0)
            counts = discovery_result.get("qualification_counts") if isinstance(discovery_result.get("qualification_counts"), dict) else {}
            qualified_count = int(counts.get("QUALIFIED") or discovery_result.get("ready_for_owner_review_count") or 0)
            provider_errors = discovery_result.get("provider_errors") or []
            if source_count == 0 and provider_errors:
                joined = " ".join(str(item) for item in provider_errors).lower()
                if "401" in joined or "403" in joined or "key" in joined or "credential" in joined:
                    outcome = "missing_credentials"
                elif "429" in joined or "quota" in joined:
                    outcome = "quota_exhausted"
                else:
                    outcome = "source_outage"
            elif source_count == 0:
                outcome = "zero_results"
        except Exception as exc:
            outcome = _classify_source_failure(exc)
            return _safe(
                {
                    "product": "work_revenue",
                    "outcome": outcome,
                    "error": f"{type(exc).__name__}: {exc}"[:400],
                    "source_count": 0,
                    "qualified_count": 0,
                    "prepared_jobs": len(prepared.get("created") or []),
                    "discovery": diagnostics,
                    "missing_credentials_distinguished": outcome == "missing_credentials",
                    "source_outage_distinguished": outcome == "source_outage",
                }
            )
    elif not live_discovery_enabled():
        outcome = "discovery_flag_off"
    verified_revenue = snapshot.get("active_received") or 0
    return _safe(
        {
            "product": "work_revenue",
            "outcome": outcome,
            "source_count": source_count,
            "qualified_count": qualified_count,
            "prepared_jobs": len(prepared.get("created") or []),
            "skipped_jobs": len(prepared.get("skipped") or []),
            "discovery": diagnostics,
            "monitoring": {
                "prepared_jobs": snapshot.get("prepared_jobs"),
                "waiting_owner_review": snapshot.get("waiting_owner_review"),
                "scheduler_state": snapshot.get("scheduler_state"),
            },
            "verified_revenue": verified_revenue,
            "live_discovery": discovery_result is not None,
            "approval_required": True,
        }
    )


def run_moneymaker(db: Session, organization_id: str, user: UserContext | None, payload: dict[str, Any]) -> dict[str, Any]:
    from app.core.nova.moneymaker.scheduler import run_window

    window_key = str(payload.get("window_key") or payload.get("slot_key") or "")
    result = run_window(db, organization_id, window_key=window_key or None)
    discovered = int(result.get("discovered_count") or 0)
    qualified = int(result.get("qualified_count") or 0)
    status = str(result.get("status") or "")
    if result.get("duplicate") and status == "running":
        outcome = "duplicate_in_flight"
    elif status == "failed":
        outcome = "failed"
    elif discovered == 0 and status == "succeeded":
        outcome = "zero_results"
    else:
        outcome = "succeeded" if status in {"succeeded", ""} or result.get("duplicate") else status or "succeeded"
    return _safe(
        {
            "product": "moneymaker",
            "outcome": outcome,
            "source_count": discovered,
            "qualified_count": qualified,
            "window_key": result.get("window_key"),
            "duplicate": bool(result.get("duplicate")),
            "held_count": result.get("held_count"),
            "enterprise_linked": result.get("enterprise_linked"),
        }
    )


def run_growth(db: Session, organization_id: str, user: UserContext | None, payload: dict[str, Any]) -> dict[str, Any]:
    from app.core.nova.growth_enterprise_ops_report import get_ops_report

    ops = get_ops_report(organization_id)
    present = bool(isinstance(ops, dict) and ops.get("report"))
    report = ops.get("report") if present and isinstance(ops, dict) else {}
    return _safe(
        {
            "product": "growth",
            "outcome": "succeeded" if present else "status_unavailable",
            "source_count": 1 if present else 0,
            "qualified_count": 0,
            "ops_report_present": present,
            "received_at": (ops or {}).get("received_at") if isinstance(ops, dict) else None,
            "stripe_live_authorized": bool((report or {}).get("stripe_live_authorized")) if isinstance(report, dict) else False,
            "automatic_outreach_authorized": False,
            "prepare_only": True,
        }
    )


def run_operations(db: Session, organization_id: str, user: UserContext | None, payload: dict[str, Any]) -> dict[str, Any]:
    queued = 0
    failed = 0
    try:
        from app.core.nova.autonomy.models import NovaAutonomyJob

        rows = db.query(NovaAutonomyJob).filter(NovaAutonomyJob.organization_id == organization_id).all()
        queued = len([row for row in rows if str(getattr(row, "status", "")) in {"queued", "claimed", "running"}])
        failed = len([row for row in rows if str(getattr(row, "status", "")) == "failed"])
        outcome = "succeeded"
    except Exception:
        outcome = "status_unavailable"
    return _safe(
        {
            "product": "operations",
            "outcome": outcome,
            "source_count": queued,
            "qualified_count": 0,
            "open_jobs": queued,
            "failed_jobs": failed,
            "prepare_only": True,
        }
    )


def run_creative_studio(db: Session, organization_id: str, user: UserContext | None, payload: dict[str, Any]) -> dict[str, Any]:
    from app.core.nova.creative_studio.creative_ops_report import build_creative_status_strip, get_creative_ops_report

    strip = build_creative_status_strip()
    ops = get_creative_ops_report(organization_id)
    return _safe(
        {
            "product": "creative_studio",
            "outcome": "succeeded",
            "source_count": 1,
            "qualified_count": 0,
            "status": strip.get("status"),
            "commercial_sale": strip.get("commercial_sale"),
            "paid_photoreal_motion": strip.get("paid_photoreal_motion"),
            "ops_report_present": bool(ops and isinstance(ops.get("report"), dict)),
            "pipeline_mutated": False,
            "paid_render_started": False,
        }
    )


def run_paid_opportunity(db: Session, organization_id: str, user: UserContext | None, payload: dict[str, Any]) -> dict[str, Any]:
    """Prioritize legitimate paid/private-sector opportunities already stored."""
    opportunities: list[dict[str, Any]] = []
    try:
        from app.core.nova.commercial_revenue.reporting import build_enterprise_strip

        strip = build_enterprise_strip(db, organization_id)
        opportunities.append(
            {
                "source": "commercial_revenue",
                "private_sector_count": strip.get("private_sector_count", 0),
                "sales_opportunity_count": strip.get("sales_opportunity_count", 0),
                "actual_revenue_cents": strip.get("actual_revenue_cents", 0),
            }
        )
        actual = int(strip.get("actual_revenue_cents") or 0)
        sales = int(strip.get("sales_opportunity_count") or 0)
        private = int(strip.get("private_sector_count") or 0)
    except Exception:
        actual = 0
        sales = 0
        private = 0
        strip = {}
    qualified = sales + private
    outcome = "succeeded" if qualified or actual else "zero_results"
    return _safe(
        {
            "product": "paid_opportunity",
            "outcome": outcome,
            "source_count": qualified,
            "qualified_count": qualified,
            "verified_revenue_cents": actual,
            "opportunities": opportunities,
            "approval_required": True,
        }
    )


ADAPTERS: dict[str, Adapter] = {
    "paid_opportunity": run_paid_opportunity,
    "work_revenue": run_work_revenue,
    "moneymaker": run_moneymaker,
    "growth": run_growth,
    "operations": run_operations,
    "creative_studio": run_creative_studio,
}


def run_adapter(
    product: str,
    db: Session,
    organization_id: str,
    user: UserContext | None,
    payload: dict[str, Any],
    *,
    overrides: dict[str, Adapter] | None = None,
) -> dict[str, Any]:
    registry = dict(ADAPTERS)
    if overrides:
        registry.update(overrides)
    adapter = registry.get(product)
    if adapter is None:
        return _safe({"product": product, "outcome": "unknown_product", "source_count": 0, "qualified_count": 0})
    return adapter(db, organization_id, user, payload)
