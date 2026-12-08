#!/usr/bin/env python3
"""Hosted VoiceLedger purchase-to-download preflight (checkout stays closed).

Probes a hosted checkout base URL without enabling TEST or live checkout,
without minting Stripe/D1 credentials, and without printing secrets.

Exit codes:
  0 — health closed + delivery ready + personal/business POSTs refused while closed
  2 — probe failed or checkout appears enabled
  3 — refused to enable checkout (safety)
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request
from typing import Any

from delivery_manifest import package_manifest
from sandbox_policy import VARIANTS

COMMERCIAL_SALE = "BLOCKED"
APPROVED_TIP_SHA = "d812eeffea7d6657a999d338d8bd48bba1c0a0df"
RENDER_STARTER_SERVICE_ID = "srv-dcbo2ak9v7es73c0bcfg"
D1_DATABASE_ID = "eafd86a8-3200-4b7d-b740-a0af4217c24e"
D1_DATABASE_NAME = "amicor-software-entitlements"
# Tip TEST env names (never print values). Production uses separate VL_PROD_* and stays disabled.
TIP_TEST_ENV_NAMES = (
    "VL_CHECKOUT_MODE",
    "VL_STRIPE_TEST_SECRET",
    "VL_STRIPE_WEBHOOK_SECRET",
    "VL_STRIPE_TEST_PRICE_ID",
    "VL_CHECKOUT_SUCCESS_URL",
    "VL_CHECKOUT_CANCEL_URL",
    "VL_DATABASE_PATH",
    "VL_PRIVATE_PACKAGE_PATH",
    "VL_STORAGE_BACKEND",
    "VL_CUSTOMER_TEST_GATE",
    "SOFTWARE_DELIVERY_R2_ACCESS_KEY_ID",
    "SOFTWARE_DELIVERY_R2_SECRET_ACCESS_KEY",
    "SOFTWARE_DELIVERY_R2_ENDPOINT",
    "SOFTWARE_DELIVERY_R2_BUCKET",
    "SOFTWARE_DELIVERY_D1_ACCOUNT_ID",
    "SOFTWARE_DELIVERY_D1_DATABASE_ID",
    "SOFTWARE_DELIVERY_D1_API_TOKEN",
)
PRODUCTION_ENV_NAMES_KEEP_DISABLED = (
    "VL_PROD_NEW_SALES",
    "VL_PROD_STRIPE_KEY",
    "VL_PROD_SIGNING_SECRET",
    "VL_PROD_TAX_REGISTRATION",
    "VL_PROD_D1_ACCOUNT",
    "VL_PROD_D1_DATABASE",
    "VL_PROD_D1_TOKEN",
    "VL_PROD_ORIGIN",
    "VL_PROD_PACKAGE_FILE",
    "VL_PROD_PACKAGE_SHA256",
    "VL_PROD_PACKAGE_VERSION",
)


def _get_json(url: str, timeout: float = 25.0) -> tuple[int, dict[str, Any] | None, str]:
    req = urllib.request.Request(url, method="GET", headers={"Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            try:
                body = json.loads(raw)
            except json.JSONDecodeError:
                body = None
            return int(resp.status), body if isinstance(body, dict) else None, raw[:500]
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        try:
            body = json.loads(raw)
        except json.JSONDecodeError:
            body = None
        return int(exc.code), body if isinstance(body, dict) else None, raw[:500]
    except Exception as exc:  # noqa: BLE001 — preflight must report, not crash-open
        return 0, None, f"{type(exc).__name__}: {exc}"


def _post_json(url: str, payload: dict[str, Any], timeout: float = 25.0) -> tuple[int, str]:
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        method="POST",
        headers={"Accept": "application/json", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return int(resp.status), resp.read().decode("utf-8", errors="replace")[:300]
    except urllib.error.HTTPError as exc:
        return int(exc.code), exc.read().decode("utf-8", errors="replace")[:300]
    except Exception as exc:  # noqa: BLE001
        return 0, f"{type(exc).__name__}: {exc}"


def owner_binding_checklist() -> dict[str, Any]:
    """Exact owner actions — never includes secret values."""
    return {
        "render_service_id": RENDER_STARTER_SERVICE_ID,
        "tip_sha_expected": APPROVED_TIP_SHA,
        "tip_test_env_names": list(TIP_TEST_ENV_NAMES),
        "production_env_names_keep_disabled": list(PRODUCTION_ENV_NAMES_KEEP_DISABLED),
        "keep_vl_prod_new_sales": "disabled",
        "d1_customer_test_notes": (
            "When VL_STORAGE_BACKEND=d1, health checkout_enabled requires "
            "VL_CHECKOUT_MODE=test and VL_CUSTOMER_TEST_GATE (length >= 32). "
            "API POST /api/voiceledger/checkout stays closed; use /api/voiceledger/customer/checkout "
            "with gate + synthetic @example.com email."
        ),
        "revoke_temporary_d1_token_after_test": (
            "Owner must revoke/replace the temporary seven-day D1 Edit token after TEST purchases; "
            "do not leave temporary Edit as permanent posture. Prefer database-scoped token only."
        ),
        "keep_vl_checkout_mode": "disabled",
        "stripe_test_restricted_key": {
            "prefer_prefix": "rk_test_",
            "also_accepted": "sk_test_",
            "reject": ["sk_live_", "rk_live_"],
            "render_env": "VL_STRIPE_TEST_SECRET",
            "minimum_permissions": [
                "Checkout Sessions: write (create) and read (retrieve + line_items)",
                "Customers: write (Checkout billing address flow)",
                "Products: read",
                "Prices: read",
            ],
            "webhook_events": [
                "checkout.session.completed",
                "checkout.session.async_payment_succeeded",
                "charge.refunded",
                "charge.dispute.created",
            ],
            "webhook_url_template": "https://<service-host>/api/voiceledger/stripe/webhook",
            "webhook_secret_env": "VL_STRIPE_WEBHOOK_SECRET",
            "price_env": "VL_STRIPE_TEST_PRICE_ID",
            "allowlisted_variants": {
                use: {"product": v.product, "price": v.price} for use, v in VARIANTS.items()
            },
            "note": "Mint in Stripe Dashboard TEST mode only. Paste via Render UI into srv-dcbo2ak9v7es73c0bcfg only. Never paste into chat/git.",
        },
        "d1_access": {
            "database_name": D1_DATABASE_NAME,
            "database_id": D1_DATABASE_ID,
            "render_env": "SOFTWARE_DELIVERY_D1_API_TOKEN",
            "preference": "Create a Cloudflare API token scoped to this D1 database only (D1 read/write on amicor-software-entitlements).",
            "forbidden_without_explicit_owner_approval": "Account-wide D1 write token",
            "do_not_reuse": "R2 Access Key / Secret is not a D1 token",
        },
        "separate_approval_required_before": "VL_CHECKOUT_MODE=test",
        "after_approval_only": [
            "Set VL_CHECKOUT_MODE=test on Render Starter only",
            "Run personal TEST purchase → webhook → operator_outbox fulfill → download",
            "Run business TEST purchase → same path",
            "Verify delivered ZIP SHA-256 matches approved identity",
            "Set VL_CHECKOUT_MODE=disabled again unless further approval",
        ],
    }


def purchase_runbook_closed() -> dict[str, Any]:
    """Steps prepared for hosted personal/business tests — not executable while closed."""
    vl = package_manifest("voiceledger_pro")
    return {
        "status": "prepared_checkout_closed",
        "commercial_sale": COMMERCIAL_SALE,
        "variants": sorted(VARIANTS),
        "approved_package": {
            "object_key": vl["object_key"],
            "sha256": vl["sha256"],
            "size_bytes": vl["size_bytes"],
            "version": vl["version"],
        },
        "while_closed_assertions": [
            "GET /health → checkout_enabled=false, commercial_sale=BLOCKED, values_exposed=false",
            "POST /api/voiceledger/checkout personal → not 200 (expect 503)",
            "POST /api/voiceledger/checkout business → not 200 (expect 503)",
        ],
        "after_owner_enables_test_mode_only": [
            "POST checkout personal with MN billing address + automatic_tax",
            "Complete Stripe TEST card payment (no live card)",
            "Confirm signed webhook creates entitlement / outbox row",
            "operator_outbox.py list|fulfill --reveal-token (private)",
            "Download once; sha256sum must equal approved sha256",
            "Repeat for business variant with business allowlisted price",
            "Disable VL_CHECKOUT_MODE again",
        ],
    }


def run_preflight(base_url: str) -> dict[str, Any]:
    base = base_url.rstrip("/")
    health_code, health, health_raw = _get_json(f"{base}/health")
    personal_code, personal_body = _post_json(
        f"{base}/api/voiceledger/checkout",
        {"email": "preflight-personal@example.invalid", "customer_use": "personal"},
    )
    business_code, business_body = _post_json(
        f"{base}/api/voiceledger/checkout",
        {"email": "preflight-business@example.invalid", "customer_use": "business"},
    )

    errors: list[str] = []
    if health_code != 200 or not health:
        errors.append(f"health_unreachable:{health_code}:{health_raw[:120]}")
    else:
        if health.get("commercial_sale") != COMMERCIAL_SALE:
            errors.append("commercial_sale_not_blocked")
        if health.get("checkout_enabled") is not False:
            errors.append("checkout_enabled_true")
        if health.get("production_checkout") is not False:
            errors.append("production_checkout_true")
        if health.get("values_exposed") is not False:
            errors.append("values_exposed")
        if health.get("cloud_delivery") != "ready":
            errors.append(f"cloud_delivery:{health.get('cloud_delivery')}")
        if health.get("cloud_delivery_binding_ok") is not True:
            errors.append("cloud_delivery_binding_not_ok")
        present = health.get("cloud_delivery_variables_present")
        required = health.get("cloud_delivery_variables_required")
        if present != required or present != 7:
            errors.append(f"delivery_vars:{present}/{required}")

    # While closed, checkout must not succeed.
    if personal_code == 200:
        errors.append("personal_checkout_unexpectedly_open")
    if business_code == 200:
        errors.append("business_checkout_unexpectedly_open")
    if personal_code not in (503, 401, 403, 404):
        # 503 is the tip/closed contract; other non-success codes still mean closed.
        if personal_code == 0:
            errors.append("personal_checkout_probe_failed")
    if business_code not in (503, 401, 403, 404) and business_code == 0:
        errors.append("business_checkout_probe_failed")

    tip_markers = {
        "health_has_commercial_sale": bool(health and "commercial_sale" in health),
        "health_has_values_exposed": bool(health and "values_exposed" in health),
        "tip_api_py_email_delivery_expected_on_tip": "manual_test_outbox_only",
        "hosted_email_delivery": (health or {}).get("email_delivery"),
        "deploy_commit_verified": False,
        "deploy_commit_note": (
            "Hosted /health does not expose git SHA. Owner must confirm Render "
            f"{RENDER_STARTER_SERVICE_ID} deploy commit == {APPROVED_TIP_SHA}."
        ),
        "tip_sha_expected": APPROVED_TIP_SHA,
    }
    if (health or {}).get("email_delivery") == "manual_test_outbox_only":
        tip_markers["hosted_matches_tip_email_delivery_field"] = True
    else:
        tip_markers["hosted_matches_tip_email_delivery_field"] = False
        tip_markers["deploy_commit_note"] += (
            " Hosted email_delivery differs from tip api.py; do not claim tip pin."
        )

    vl = package_manifest("voiceledger_pro")
    report = {
        "ok": not errors,
        "commercial_sale": COMMERCIAL_SALE,
        "base_url": base,
        "render_service_id": RENDER_STARTER_SERVICE_ID,
        "health": {
            "http_status": health_code,
            "checkout_enabled": (health or {}).get("checkout_enabled"),
            "production_checkout": (health or {}).get("production_checkout"),
            "commercial_sale": (health or {}).get("commercial_sale"),
            "cloud_delivery": (health or {}).get("cloud_delivery"),
            "cloud_delivery_binding_ok": (health or {}).get("cloud_delivery_binding_ok"),
            "cloud_delivery_variables_present": (health or {}).get("cloud_delivery_variables_present"),
            "cloud_delivery_variables_required": (health or {}).get("cloud_delivery_variables_required"),
            "values_exposed": (health or {}).get("values_exposed"),
            "customer_checkout_enabled": (health or {}).get("customer_checkout_enabled"),
        },
        "closed_checkout_probes": {
            "personal": {"http_status": personal_code, "body_prefix": personal_body},
            "business": {"http_status": business_code, "body_prefix": business_body},
        },
        "approved_zip_identity": {
            "object_key": vl["object_key"],
            "sha256": vl["sha256"],
            "size_bytes": vl["size_bytes"],
            "version": vl["version"],
            "remote_sha_verified_this_run": False,
            "remote_sha_note": (
                "Private R2 object not fetched (no secrets in agent). Owner isolation "
                "probe must match this sha256/size without changing the object."
            ),
        },
        "deploy_verification": tip_markers,
        "owner_binding_checklist": owner_binding_checklist(),
        "purchase_runbook": purchase_runbook_closed(),
        "errors": errors,
        "values_exposed": False,
        "checkout_enable_requested": False,
    }
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--base-url",
        default="https://voiceledger-checkout-validation-562.onrender.com",
        help="Hosted checkout base URL (no trailing slash required)",
    )
    parser.add_argument(
        "--enable-test-checkout",
        action="store_true",
        help="Refused: this tool never enables VL_CHECKOUT_MODE=test",
    )
    parser.add_argument(
        "--print-owner-checklist-only",
        action="store_true",
        help="Print owner Stripe/D1/Render checklist without probing the network",
    )
    args = parser.parse_args(argv)

    if args.enable_test_checkout:
        print(
            json.dumps(
                {
                    "ok": False,
                    "error": "refused_enable_test_checkout",
                    "message": (
                        "Separate owner approval is required before VL_CHECKOUT_MODE=test. "
                        "This preflight never enables checkout."
                    ),
                    "commercial_sale": COMMERCIAL_SALE,
                },
                indent=2,
            )
        )
        return 3

    if args.print_owner_checklist_only:
        print(
            json.dumps(
                {
                    "commercial_sale": COMMERCIAL_SALE,
                    "owner_binding_checklist": owner_binding_checklist(),
                    "purchase_runbook": purchase_runbook_closed(),
                    "approved_zip_identity": package_manifest("voiceledger_pro"),
                    "values_exposed": False,
                },
                indent=2,
                sort_keys=True,
            )
        )
        return 0

    report = run_preflight(args.base_url)
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report["ok"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
