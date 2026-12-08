"""Offline isolation probe for software-delivery credentials.

Synthetic only: no network, no Render writes, no secret values printed.
Verifies the delivery boundary refuses Operations/Studio/production buckets
and that health/inventory payloads stay redacted with commercial sale BLOCKED.
"""
from __future__ import annotations

import json
import sys

from credential_safety import assert_safe_payload, credential_inventory, verify_binding
from staging_delivery import RESERVED_BUCKETS, DeliveryError, reject_remote_bucket


def run_probe() -> dict:
    results = {
        "commercial_sale": "BLOCKED",
        "values_exposed": False,
        "reserved_buckets_denied": [],
        "allowed_bucket_accepted": False,
        "inventory_safe": False,
        "ok": False,
        "errors": [],
    }
    for name in sorted(RESERVED_BUCKETS):
        try:
            reject_remote_bucket(name)
            results["errors"].append(f"expected_denial:{name}")
        except DeliveryError:
            results["reserved_buckets_denied"].append(name)
    try:
        reject_remote_bucket("amicor-nova-operations-extra")
        results["errors"].append("expected_denial:amicor-nova-operations-extra")
    except DeliveryError:
        results["reserved_buckets_denied"].append("amicor-nova-operations-extra")

    try:
        reject_remote_bucket("amicor-software-delivery")
        results["allowed_bucket_accepted"] = True
    except DeliveryError as exc:
        results["errors"].append(f"allowed_bucket_rejected:{type(exc).__name__}")

    inventory = credential_inventory()
    try:
        assert_safe_payload(inventory)
        results["inventory_safe"] = True
    except Exception as exc:  # noqa: BLE001 — probe must never raise secrets
        results["errors"].append(f"inventory_unsafe:{type(exc).__name__}")

    shape = verify_binding(probe_network=False)
    if shape.get("commercial_sale") != "BLOCKED":
        results["errors"].append("commercial_sale_not_blocked")
    if inventory.get("values_exposed") is not False:
        results["errors"].append("values_exposed")

    results["ok"] = (
        not results["errors"]
        and len(results["reserved_buckets_denied"]) >= len(RESERVED_BUCKETS) + 1
        and results["allowed_bucket_accepted"]
        and results["inventory_safe"]
    )
    assert_safe_payload(results)
    return results


def main(argv: list[str] | None = None) -> int:
    del argv
    result = run_probe()
    print(json.dumps(result, sort_keys=True, indent=2))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
