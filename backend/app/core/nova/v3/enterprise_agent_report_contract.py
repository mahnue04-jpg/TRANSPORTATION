"""Unified AMICOR Enterprise agent reporting contract.

Single authoritative shape for Growth, Work & Revenue, Creative Studio, and
future agent adapters. Does not invent activity or revenue. Distinguishes
connection states and Stripe TEST vs LIVE financial rows.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Mapping

from app.core.nova.v3.enterprise_probe_classify import summarize_connection_states

CONTRACT_VERSION = "enterprise_agent_report_v1"

# Canonical agent product ids (stable; do not invent new agents).
AGENT_IDS = frozenset(
    {
        "growth",
        "work_revenue",
        "creative_studio",
        "operations",
        "receptionist",
        "communications",
        "casting_auditions",
    }
)

CONNECTION_STATES = frozenset(
    {"connected", "degraded", "disconnected", "stale", "unverified"}
)

REQUIRED_TOP_LEVEL = (
    "contract_version",
    "agent_id",
    "organization_id",
    "deployment_version",
    "connection_state",
    "reported_at",
)


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


def empty_financial_activity() -> dict[str, Any]:
    """Honest zero financial block — never treat unpaid/demo as revenue."""
    return {
        "stripe_mode": "none",  # none | test | live | mixed
        "verified_live_revenue_cents": 0,
        "test_activity_cents": 0,
        "unpaid_checkout_count": 0,
        "demo_transaction_count": 0,
        "counts_as_revenue": False,
        "notes": "No verified LIVE settled revenue in this report.",
    }


def classify_financial_rows(rows: list[Mapping[str, Any]] | None) -> dict[str, Any]:
    """Separate Stripe TEST from LIVE; never count unpaid/demo as revenue.

    Expected optional keys per row (all optional; missing → ignored safely):
    livemode (bool), settled (bool), payment_status (str), amount_cents (int),
    demo (bool), source (str).
    """
    out = empty_financial_activity()
    if not rows:
        return out

    test_cents = 0
    live_cents = 0
    unpaid = 0
    demo_n = 0
    saw_test = False
    saw_live = False

    for row in rows:
        if not isinstance(row, Mapping):
            continue
        if bool(row.get("demo")) or str(row.get("source") or "").lower() in {
            "demo",
            "fixture",
            "synthetic",
        }:
            demo_n += 1
            continue
        status = str(row.get("payment_status") or "").lower()
        if status in {"unpaid", "open", "expired", "canceled", "cancelled"}:
            unpaid += 1
            continue
        amount = row.get("amount_cents")
        try:
            cents = int(amount) if amount is not None else 0
        except (TypeError, ValueError):
            cents = 0
        livemode = row.get("livemode")
        settled = row.get("settled")
        if livemode is True:
            saw_live = True
            if settled is True and cents > 0:
                live_cents += cents
        elif livemode is False:
            saw_test = True
            if cents > 0:
                test_cents += cents

    if saw_live and saw_test:
        mode = "mixed"
    elif saw_live:
        mode = "live"
    elif saw_test:
        mode = "test"
    else:
        mode = "none"

    out.update(
        {
            "stripe_mode": mode,
            "verified_live_revenue_cents": live_cents,
            "test_activity_cents": test_cents,
            "unpaid_checkout_count": unpaid,
            "demo_transaction_count": demo_n,
            "counts_as_revenue": live_cents > 0,
            "notes": (
                "LIVE settled cents only count as revenue; TEST/unpaid/demo excluded."
                if (test_cents or unpaid or demo_n or live_cents)
                else out["notes"]
            ),
        }
    )
    return out


def build_agent_report(
    *,
    agent_id: str,
    organization_id: str,
    deployment_version: str | None = None,
    last_successful_heartbeat: str | None = None,
    last_successful_report: str | None = None,
    scheduled_execution: Mapping[str, Any] | None = None,
    assignments: Mapping[str, Any] | None = None,
    customer_activity: Mapping[str, Any] | None = None,
    opportunity_activity: Mapping[str, Any] | None = None,
    errors: list[Mapping[str, Any]] | None = None,
    recovery_attempts: list[Mapping[str, Any]] | None = None,
    financial_rows: list[Mapping[str, Any]] | None = None,
    financial_activity: Mapping[str, Any] | None = None,
    owner_approvals: Mapping[str, Any] | None = None,
    owner_restrictions: Mapping[str, Any] | None = None,
    connection_flags: Mapping[str, Any] | None = None,
    connection_state: str | None = None,
    source: str | None = None,
    extras: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Build a contract-compliant report. Unknown agent_id raises ValueError."""
    aid = str(agent_id or "").strip()
    if aid not in AGENT_IDS:
        raise ValueError(f"unknown agent_id: {aid!r}")
    org = str(organization_id or "").strip()
    if not org:
        raise ValueError("organization_id required")

    flags = dict(connection_flags or {})
    state = connection_state or summarize_connection_states(flags)
    if state not in CONNECTION_STATES:
        state = "unverified"

    finance = (
        dict(financial_activity)
        if isinstance(financial_activity, Mapping)
        else classify_financial_rows(financial_rows)
    )

    report: dict[str, Any] = {
        "contract_version": CONTRACT_VERSION,
        "agent_id": aid,
        "organization_id": org,
        "deployment_version": str(deployment_version or "").strip() or "unknown",
        "last_successful_heartbeat": last_successful_heartbeat,
        "last_successful_report": last_successful_report,
        "scheduled_execution": dict(scheduled_execution or {"status": "unknown"}),
        "assignments": dict(
            assignments
            or {"completed": 0, "pending": 0, "items": []}
        ),
        "customer_activity": dict(customer_activity or {"count": 0, "items": []}),
        "opportunity_activity": dict(
            opportunity_activity or {"count": 0, "items": []}
        ),
        "errors": list(errors or []),
        "recovery_attempts": list(recovery_attempts or []),
        "financial_activity": finance,
        "owner_approvals": dict(owner_approvals or {}),
        "owner_restrictions": dict(
            owner_restrictions
            or {
                "no_live_charges": True,
                "no_unauthorized_outreach": True,
                "no_fabricated_activity": True,
            }
        ),
        "connection_flags": flags,
        "connection_state": state,
        "reported_at": _utcnow(),
        "source": source or f"nova_{aid}_contract",
    }
    if extras:
        # Non-authoritative extension bag; never overrides contract keys.
        safe_extras = {
            str(k): v
            for k, v in extras.items()
            if str(k) not in report and not str(k).startswith("_")
        }
        report["extensions"] = safe_extras
    return report


def validate_agent_report(payload: Mapping[str, Any]) -> list[str]:
    """Return a list of validation errors (empty = ok). Does not mutate."""
    errors: list[str] = []
    if not isinstance(payload, Mapping):
        return ["payload must be a mapping"]
    for key in REQUIRED_TOP_LEVEL:
        if key not in payload:
            errors.append(f"missing:{key}")
    if payload.get("contract_version") != CONTRACT_VERSION:
        errors.append("contract_version_mismatch")
    if payload.get("agent_id") not in AGENT_IDS:
        errors.append("invalid_agent_id")
    if not str(payload.get("organization_id") or "").strip():
        errors.append("empty_organization_id")
    if payload.get("connection_state") not in CONNECTION_STATES:
        errors.append("invalid_connection_state")
    finance = payload.get("financial_activity")
    if not isinstance(finance, Mapping):
        errors.append("financial_activity_missing")
    else:
        if finance.get("counts_as_revenue") and int(
            finance.get("verified_live_revenue_cents") or 0
        ) <= 0:
            errors.append("revenue_flag_without_live_cents")
        if int(finance.get("test_activity_cents") or 0) > 0 and finance.get(
            "counts_as_revenue"
        ):
            # Test cents alone must never flip counts_as_revenue without live.
            if int(finance.get("verified_live_revenue_cents") or 0) <= 0:
                errors.append("test_activity_counted_as_revenue")
    return errors


def normalize_legacy_ops_report(
    *,
    agent_id: str,
    organization_id: str,
    legacy: Mapping[str, Any] | None,
    deployment_version: str | None = None,
    connection_flags: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Map Growth/Creative disk ops snapshots into the unified contract."""
    body = dict(legacy or {})
    report_body = body.get("report") if isinstance(body.get("report"), dict) else body
    return build_agent_report(
        agent_id=agent_id,
        organization_id=organization_id
        or str(body.get("organization_id") or "").strip(),
        deployment_version=deployment_version
        or str(report_body.get("deployment_version") or report_body.get("git_commit") or ""),
        last_successful_report=str(body.get("received_at") or "") or None,
        last_successful_heartbeat=str(report_body.get("heartbeat_at") or "") or None,
        scheduled_execution={
            "status": str(report_body.get("schedule_status") or "unknown"),
            "unattended": bool(report_body.get("unattended")),
        },
        customer_activity={
            "count": int(report_body.get("genuine_prospects") or 0),
            "items": [],
        },
        opportunity_activity={
            "count": int(report_body.get("followups_queued") or 0),
            "items": [],
        },
        financial_activity=classify_financial_rows(
            list(report_body.get("financial_rows") or [])
            if isinstance(report_body.get("financial_rows"), list)
            else None
        ),
        owner_approvals={
            "commercial_sale": report_body.get("commercial_sale"),
            "stripe_live_authorized": bool(report_body.get("stripe_live_authorized")),
        },
        owner_restrictions={
            "no_live_charges": not bool(report_body.get("stripe_live_authorized")),
            "no_unauthorized_outreach": not bool(
                report_body.get("automatic_outreach_authorized")
            ),
            "no_fabricated_activity": True,
            "prepare_only": str(report_body.get("status") or "") == "prepare_only",
        },
        connection_flags=connection_flags
        or {
            "evidence_destination_resolved": bool(
                report_body.get("enterprise_reporting")
                or body.get("durable")
                or body.get("received_at")
            ),
            "hq_signed_publish_ok": None,
            "live_dashboard_session_verified": False,
            "dashboard_connected_flag": False,
        },
        source=str(body.get("source") or f"legacy_{agent_id}"),
        extras={"legacy_keys": sorted(str(k) for k in report_body.keys())[:32]},
    )
