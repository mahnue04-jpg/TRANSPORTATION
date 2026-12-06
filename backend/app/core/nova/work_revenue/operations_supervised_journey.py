"""Supervised Operations customer journey gates (synthetic / default-off).

Documents and validates the narrow #558 Scope B sequence without claiming
hosted unattended workers, automatic S3 recovery, or live Stripe charges:

  authenticated intake -> confirmed scope -> supervised CSV/report
  -> owner review -> approved download/status

Payment entitlement remains a hard gate before any durable processing.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.core.nova.billing.operations_catalog import (
    LIVE_OPERATIONS_AMOUNTS,
    LIVE_OPERATIONS_PACKAGES,
    MANAGED_TASK_PACKAGE_KEYS,
    catalog_is_reconciled,
    package_amount_cents,
)

JOURNEY_STEPS = (
    "authenticated_intake",
    "payment_entitlement",
    "confirmed_scope",
    "supervised_processing",
    "owner_review",
    "approved_download_or_status",
)

SCOPE_CONFIRMATION = "owner-confirmed-client-authorization"


@dataclass(frozen=True)
class JourneyGateResult:
    allowed: bool
    step: str
    reason: str
    package: str | None = None
    amount_cents: int | None = None


def require_catalog_ready() -> JourneyGateResult:
    if not catalog_is_reconciled():
        return JourneyGateResult(False, "catalog", "live_catalog_unreconciled")
    return JourneyGateResult(True, "catalog", "ok")


def require_managed_package(package: str) -> JourneyGateResult:
    catalog = require_catalog_ready()
    if not catalog.allowed:
        return catalog
    if package not in MANAGED_TASK_PACKAGE_KEYS:
        return JourneyGateResult(False, "authenticated_intake", "package_not_managed_task")
    return JourneyGateResult(
        True,
        "authenticated_intake",
        "ok",
        package=package,
        amount_cents=package_amount_cents(package),
    )


def require_payment_entitlement(
    *,
    package: str,
    paid: bool,
    entitlement_active: bool,
    amount_cents: int | None,
) -> JourneyGateResult:
    intake = require_managed_package(package)
    if not intake.allowed:
        return intake
    expected = LIVE_OPERATIONS_AMOUNTS[package]
    if amount_cents != expected:
        return JourneyGateResult(
            False,
            "payment_entitlement",
            "amount_mismatch",
            package=package,
            amount_cents=expected,
        )
    if not paid or not entitlement_active:
        return JourneyGateResult(
            False,
            "payment_entitlement",
            "payment_or_entitlement_inactive",
            package=package,
            amount_cents=expected,
        )
    return JourneyGateResult(
        True,
        "payment_entitlement",
        "ok",
        package=package,
        amount_cents=expected,
    )


def require_confirmed_scope(scope_confirmed: str | None) -> JourneyGateResult:
    if scope_confirmed != SCOPE_CONFIRMATION:
        return JourneyGateResult(False, "confirmed_scope", "scope_confirmation_missing")
    return JourneyGateResult(True, "confirmed_scope", "ok")


def require_owner_identity(*, owner_user_id: str, organization_id: str, role: str) -> JourneyGateResult:
    role_normalized = str(role or "").strip().lower()
    if (
        not owner_user_id
        or not organization_id
        or organization_id.lower() == "global"
        or role_normalized not in {"admin", "super_admin_support"}
    ):
        return JourneyGateResult(False, "authenticated_intake", "authenticated_owner_required")
    return JourneyGateResult(True, "authenticated_intake", "ok")


def journey_status_snapshot(
    *,
    package: str,
    paid: bool,
    entitlement_active: bool,
    amount_cents: int | None,
    scope_confirmed: str | None,
    job_status: str | None,
    delivery_granted: bool,
    delivery_revoked: bool,
) -> dict[str, Any]:
    """Read-only status map for owner/customer surfaces and synthetic tests."""
    steps: dict[str, Any] = {step: {"complete": False, "reason": "pending"} for step in JOURNEY_STEPS}
    entitlement = require_payment_entitlement(
        package=package,
        paid=paid,
        entitlement_active=entitlement_active,
        amount_cents=amount_cents,
    )
    steps["authenticated_intake"] = {
        "complete": entitlement.allowed or entitlement.reason != "package_not_managed_task",
        "reason": "ok" if package in LIVE_OPERATIONS_PACKAGES else "unknown_package",
    }
    steps["payment_entitlement"] = {
        "complete": entitlement.allowed,
        "reason": entitlement.reason,
        "amount_cents": entitlement.amount_cents,
    }
    scope = require_confirmed_scope(scope_confirmed)
    steps["confirmed_scope"] = {"complete": scope.allowed, "reason": scope.reason}
    processing_done = job_status in {
        "AWAITING_REVIEW", "APPROVED_FOR_DOWNLOAD", "REJECTED", "FAILED",
    }
    steps["supervised_processing"] = {
        "complete": processing_done,
        "reason": job_status or "not_started",
    }
    steps["owner_review"] = {
        "complete": job_status in {"APPROVED_FOR_DOWNLOAD", "REJECTED"},
        "reason": job_status or "awaiting_processing",
    }
    download_ok = (
        job_status == "APPROVED_FOR_DOWNLOAD"
        and delivery_granted
        and not delivery_revoked
    )
    steps["approved_download_or_status"] = {
        "complete": download_ok,
        "reason": (
            "revoked" if delivery_revoked
            else ("granted" if delivery_granted else "awaiting_owner_grant")
        ),
        "status": job_status,
    }
    return {
        "package": package,
        "catalog_reconciled": catalog_is_reconciled(),
        "executes_unattended": False,
        "live_stripe_charge": False,
        "steps": steps,
        "ready_for_customer_download": download_ok,
    }
