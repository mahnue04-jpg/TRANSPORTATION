"""Enterprise financial intelligence — verified reporting only.

Separates Stripe TEST from settled LIVE revenue. Never invents totals.
LIVE settled revenue is reported only when an existing provisioned LIVE
source is present; otherwise the strip is honest about unavailability.
Does not create charges, rotate keys, or authorize outreach.
"""

from __future__ import annotations

from typing import Any


def build_financial_intelligence_strip(
    *,
    organization_id: str | None,
    growth_ops: dict[str, Any] | None = None,
    moneymaker_ops: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build an Enterprise-safe financial strip for one org.

    Sources (read-only):
    - Growth ops snapshot echo (owner-gated LIVE flags + operational counters)
    - Explicit LIVE settled block stays unavailable unless a durable LIVE
      reporting source is already wired in-process (not fabricated here)
    """
    report = {}
    if isinstance(growth_ops, dict):
        inner = growth_ops.get("report") if isinstance(growth_ops.get("report"), dict) else growth_ops
        if isinstance(inner, dict):
            report = inner

    growth_live_authorized = bool(report.get("stripe_live_authorized"))
    outreach = bool(report.get("automatic_outreach_authorized"))

    # Enterprise never grants LIVE billing itself; echo only.
    live_settled = {
        "available": False,
        "mode": "LIVE",
        "status": "not_provisioned_in_enterprise_reporter",
        "settled_revenue_usd": None,
        "note": (
            "No LIVE settled-revenue feed is wired into Health ISF Enterprise. "
            "Growth may echo stripe_live_authorized from its own App Secret; "
            "Enterprise does not invent settled totals."
        ),
    }

    test_lane = {
        "mode": "TEST",
        "status": "separated",
        "settled_revenue_usd": None,
        "note": (
            "TEST Stripe activity must never be mixed into LIVE settled totals. "
            "Use Nova payments TEST verification paths for sandbox checks only."
        ),
    }

    operations = {
        "source": "nova_growth_ops_echo" if report else "none",
        "ops_report_present": bool(report),
        "organization_id": organization_id,
        "autonomous_runs": report.get("autonomous_runs"),
        "genuine_prospects": report.get("genuine_prospects"),
        "followups_queued": report.get("followups_queued"),
        "received_at": growth_ops.get("received_at") if isinstance(growth_ops, dict) else report.get("received_at"),
        "growth_stripe_live_authorized_echo": growth_live_authorized,
        "automatic_outreach_authorized": outreach,
        "enterprise_grants_stripe_live": False,
        "enterprise_grants_automatic_outreach": False,
        "customer_charged_by_enterprise": False,
    }

    mm_report: dict[str, Any] = {}
    if isinstance(moneymaker_ops, dict):
        inner_mm = (
            moneymaker_ops.get("report")
            if isinstance(moneymaker_ops.get("report"), dict)
            else moneymaker_ops
        )
        if isinstance(inner_mm, dict):
            mm_report = inner_mm
    historical_actual = mm_report.get("live_settled_revenue_cents")
    if historical_actual is None:
        historical_actual = mm_report.get("actual_revenue_cents")
    try:
        historical_actual_cents = int(historical_actual) if historical_actual is not None else 0
    except (TypeError, ValueError):
        historical_actual_cents = 0
    if historical_actual_cents > 0:
        live_settled = {
            "available": True,
            "mode": "LIVE",
            "status": "historical_verified_settlement",
            "settled_revenue_usd": historical_actual_cents / 100,
            "new_live_charges_authorized": False,
            "note": (
                "Verified historical LIVE settlements stay visible when new LIVE charges "
                "are not authorized. This strip does not create charges."
            ),
        }
    moneymaker_lane = {
        "mode": "SEPARATED",
        "actual_revenue_cents": mm_report.get("actual_revenue_cents", 0) or 0,
        "verified_test_revenue_cents": mm_report.get("verified_test_revenue_cents"),
        "simulated_revenue_cents": mm_report.get("simulated_revenue_cents", 0) or 0,
        "refunded_cents": mm_report.get("refunded_cents"),
        "live_settled_revenue_cents": historical_actual_cents if historical_actual_cents > 0 else None,
        "ops_report_present": bool(mm_report),
        "mix_simulated_into_test": False,
        "mix_test_into_actual": False,
        "mix_simulated_into_actual": False,
        "note": (
            "MoneyMaker ACTUAL, TEST, and SIMULATED totals stay in separate lanes. "
            "Unverified checkouts are excluded."
        ),
    }

    return {
        "product": "enterprise_financial_intelligence",
        "organization_id": organization_id,
        "fabricated": False,
        "test": test_lane,
        "live_settled": live_settled,
        "moneymaker": moneymaker_lane,
        "operations": operations,
        "display_policy": {
            "show_unverified_totals": False,
            "mix_test_into_live": False,
            "mix_simulated_into_test": False,
            "mix_test_into_actual": False,
            "enterprise_may_create_charges": False,
        },
    }


def build_production_owner_integration(
    *,
    org_scope: dict[str, Any] | None,
    synthetic_host: bool | None = None,
) -> dict[str, Any]:
    """Describe how the genuine AMICOR owner org is connected (no new tenants)."""
    scope = org_scope if isinstance(org_scope, dict) else {}
    matched = str(scope.get("matched_code") or "").strip()
    resolved = bool(scope.get("resolved"))
    amicor_codes = {"AMICOR-DEFAULT", "AMICOR-ISF"}
    is_amicor = matched in amicor_codes
    return {
        "connected": resolved and is_amicor,
        "matched_code": matched or None,
        "resolution_source": scope.get("resolution_source"),
        "organization_id_present": bool(scope.get("organization_id_present")),
        "creates_duplicate_org": False,
        "synthetic_host_separated": bool(synthetic_host) if synthetic_host is not None else None,
        "policy": (
            "S2S and Enterprise map to existing Health ISF AMICOR-DEFAULT / AMICOR-ISF; "
            "staging synthetic_only hosts stay separate from production customer records."
        ),
    }
