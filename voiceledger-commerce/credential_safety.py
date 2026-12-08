"""Private delivery credential binding without exposing secret values.

This module never prints Access Key IDs, Secret Access Keys, D1 tokens,
Stripe secrets, or download tokens. It only reports presence, shape, and
safe fingerprints so operators can verify binding without pasting secrets
into chat, git, or public health payloads.
"""
from __future__ import annotations

import hashlib
import os
import re
from typing import Iterable

from staging_runtime import (
    ALLOWED_BUCKET,
    CLOUD_ENV,
    DEFAULT_ACCOUNT_ID,
    DEFAULT_DATABASE_ID,
    DEFAULT_ENDPOINT,
    ENV_ACCESS_KEY_ID,
    ENV_BUCKET,
    ENV_D1_ACCOUNT_ID,
    ENV_D1_API_TOKEN,
    ENV_D1_DATABASE_ID,
    ENV_ENDPOINT,
    ENV_SECRET_ACCESS_KEY,
    cloud_delivery_status,
    require_cloud_credentials,
)
from staging_delivery import DeliveryError, RESERVED_BUCKETS

SECRET_ENV_NAMES = frozenset({
    ENV_ACCESS_KEY_ID,
    ENV_SECRET_ACCESS_KEY,
    ENV_D1_API_TOKEN,
    "VL_STRIPE_TEST_SECRET",
    "VL_STRIPE_WEBHOOK_SECRET",
})

# Match secret *values*, not configuration variable names that appear in inventories.
_SECRETISH = re.compile(
    r"(?i)("
    r"sk_live_[A-Za-z0-9]+|"
    r"sk_test_[A-Za-z0-9]+|"
    r"rk_live_[A-Za-z0-9]+|"
    r"rk_test_[A-Za-z0-9]+|"
    r"whsec_[A-Za-z0-9]+|"
    r"cfut_[A-Za-z0-9_-]+|"
    r"\bAKIA[0-9A-Z]{16}\b"
    r")"
)


def fingerprint(value: str | None) -> str | None:
    cleaned = (value or "").strip()
    if not cleaned:
        return None
    digest = hashlib.sha256(cleaned.encode("utf-8")).hexdigest()
    return digest[:12]


def redact_text(text: str) -> str:
    """Remove credential-looking substrings from operator-facing text."""
    if not isinstance(text, str) or not text:
        return ""
    redacted = text
    for name in SECRET_ENV_NAMES:
        raw = os.environ.get(name, "")
        if raw and raw in redacted:
            redacted = redacted.replace(raw, f"[{name}_REDACTED]")
    redacted = re.sub(r"(?i)[sr]k_(?:live|test)_[A-Za-z0-9]+", "[STRIPE_SECRET_REDACTED]", redacted)
    redacted = re.sub(r"(?i)whsec_[A-Za-z0-9]+", "[WEBHOOK_SECRET_REDACTED]", redacted)
    redacted = re.sub(r"(?i)cfut_[A-Za-z0-9_-]+", "[D1_TOKEN_REDACTED]", redacted)
    redacted = re.sub(r"\bAKIA[0-9A-Z]{16}\b", "[ACCESS_KEY_REDACTED]", redacted)
    return redacted


def contains_secret_material(text: str) -> bool:
    if not isinstance(text, str) or not text:
        return False
    if _SECRETISH.search(text):
        return True
    for name in SECRET_ENV_NAMES:
        raw = os.environ.get(name, "")
        if raw and len(raw) >= 12 and raw in text:
            return True
    return False


def _presence(name: str) -> dict:
    raw = os.environ.get(name, "")
    present = bool(raw.strip())
    return {
        "name": name,
        "present": present,
        "length": len(raw.strip()) if present else 0,
        "fingerprint": fingerprint(raw) if present else None,
        "secret": name in SECRET_ENV_NAMES,
    }


def credential_inventory() -> dict:
    """Safe inventory for health/operator output. Never includes secret values."""
    status = cloud_delivery_status()
    items = [_presence(name) for name in CLOUD_ENV]
    secret_fingerprints = {
        item["name"]: item["fingerprint"]
        for item in items
        if item["secret"] and item["present"]
    }
    # Access key and D1 token must not share a fingerprint with the R2 secret.
    collisions = []
    secret = secret_fingerprints.get(ENV_SECRET_ACCESS_KEY)
    for other in (ENV_ACCESS_KEY_ID, ENV_D1_API_TOKEN):
        if secret and secret_fingerprints.get(other) == secret:
            collisions.append(other)
    return {
        "commercial_sale": "BLOCKED",
        "cloud_delivery": status,
        "allowed_bucket": ALLOWED_BUCKET,
        "reserved_buckets": sorted(RESERVED_BUCKETS),
        "endpoint_expected": DEFAULT_ENDPOINT,
        "d1_account_expected": DEFAULT_ACCOUNT_ID,
        "d1_database_expected": DEFAULT_DATABASE_ID,
        "variables": items,
        "secret_collisions": collisions,
        "values_exposed": False,
    }


def assert_safe_payload(payload: object) -> None:
    """Fail closed if a serializable payload still contains secret material."""
    text = repr(payload)
    if contains_secret_material(text):
        raise DeliveryError("Credential payload would expose secret material.")
    for name in SECRET_ENV_NAMES:
        raw = os.environ.get(name, "")
        if raw and len(raw) >= 8 and raw in text:
            raise DeliveryError("Credential payload would expose secret material.")


def verify_binding(*, probe_network: bool = False) -> dict:
    """Validate binding shape. Network probes stay optional and default off."""
    inventory = credential_inventory()
    assert_safe_payload(inventory)
    result = {
        "ok": False,
        "cloud_delivery": inventory["cloud_delivery"],
        "commercial_sale": "BLOCKED",
        "errors": [],
        "inventory": inventory,
        "network_probed": False,
    }
    if inventory["secret_collisions"]:
        result["errors"].append("D1 or access-key material collides with the R2 secret fingerprint.")
    if inventory["cloud_delivery"] == "unavailable":
        result["errors"].append("No software-delivery credentials are configured.")
        return result
    if inventory["cloud_delivery"] == "incomplete":
        result["errors"].append("Software delivery credentials are incomplete.")
        return result
    try:
        require_cloud_credentials()
    except DeliveryError as exc:
        result["errors"].append(redact_text(str(exc)))
        return result
    if os.environ.get(ENV_ENDPOINT, "").strip().rstrip("/") != DEFAULT_ENDPOINT:
        result["errors"].append("Endpoint must be the fixed account R2 endpoint.")
    if os.environ.get(ENV_BUCKET, "").strip() != ALLOWED_BUCKET:
        result["errors"].append("Bucket must be amicor-software-delivery.")
    if os.environ.get(ENV_D1_ACCOUNT_ID, "").strip() != DEFAULT_ACCOUNT_ID:
        result["errors"].append("D1 account id is fixed.")
    if os.environ.get(ENV_D1_DATABASE_ID, "").strip() != DEFAULT_DATABASE_ID:
        result["errors"].append("D1 database id is fixed to amicor-software-entitlements.")
    if probe_network:
        # Intentionally not implemented here: live network probes require the
        # restricted credential already bound on the validation service and
        # must not run from developer laptops against production resources.
        result["errors"].append("Network probing is disabled in this offline verifier.")
        result["network_probed"] = False
    result["ok"] = not result["errors"]
    assert_safe_payload(result)
    return result


def scan_paths_for_secrets(paths: Iterable[str]) -> list[dict]:
    """Offline repo scan for accidental committed secrets in named files."""
    findings: list[dict] = []
    for path in paths:
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as handle:
                text = handle.read()
        except OSError:
            continue
        if contains_secret_material(text):
            # Do not echo the matching value — only the path and a generic code.
            findings.append({"path": path, "code": "possible_secret_material"})
    return findings
