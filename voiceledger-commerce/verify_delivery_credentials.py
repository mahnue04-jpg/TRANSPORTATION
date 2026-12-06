#!/usr/bin/env python3
"""Offline credential-binding verifier. Prints no secret values."""
from __future__ import annotations

import json
import sys

from credential_safety import assert_safe_payload, verify_binding


def main() -> int:
    result = verify_binding(probe_network=False)
    assert_safe_payload(result)
    # Strip fingerprints of secret env names from stdout if requested later;
    # default report keeps fingerprints only (never raw values).
    print(json.dumps({
        "ok": result["ok"],
        "commercial_sale": result["commercial_sale"],
        "cloud_delivery": result["cloud_delivery"],
        "errors": result["errors"],
        "variables": [
            {
                "name": item["name"],
                "present": item["present"],
                "length": item["length"],
                "fingerprint": item["fingerprint"],
                "secret": item["secret"],
            }
            for item in result["inventory"]["variables"]
        ],
        "values_exposed": False,
        "network_probed": result["network_probed"],
    }, indent=2))
    return 0 if result["ok"] else 2


if __name__ == "__main__":
    sys.exit(main())
