"""Versioned private-delivery artifact manifest (checksums only; no package bytes).

Commercial sale remains BLOCKED. This module never uploads objects or prints secrets.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from staging_runtime import PACKAGE_OBJECTS, COMMERCIAL_SALE

# Align local Commerce download cap with hosted policy documentation.
DELIVERY_DOWNLOAD_CAP = 3
DELIVERY_TOKEN_TTL_SECONDS = 7 * 24 * 3600


def package_manifest(sku: str = "voiceledger_pro") -> dict[str, Any]:
    """Return the approved private ZIP identity for one SKU."""
    if sku not in PACKAGE_OBJECTS:
        raise ValueError(f"Unknown software package: {sku}")
    spec = PACKAGE_OBJECTS[sku]
    version = Path(spec["key"]).stem  # e.g. 1.7.0-rc.1
    return {
        "sku": sku,
        "version": version,
        "object_key": spec["key"],
        "sha256": spec["sha256"],
        "size_bytes": int(spec["size_bytes"]),
        "download_cap": DELIVERY_DOWNLOAD_CAP,
        "token_ttl_seconds": DELIVERY_TOKEN_TTL_SECONDS,
        "commercial_sale": COMMERCIAL_SALE,
        "values_exposed": False,
    }


def verify_local_package(path: Path, *, sku: str = "voiceledger_pro") -> dict[str, Any]:
    """Fail closed unless a local private ZIP matches the published manifest checksum."""
    expected = package_manifest(sku)
    if not path.is_file():
        raise FileNotFoundError(f"Private package missing: {path}")
    data = path.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    ok = digest == expected["sha256"] and len(data) == expected["size_bytes"]
    result = {
        "ok": ok,
        "path": str(path),
        "sha256": digest,
        "size_bytes": len(data),
        "expected_sha256": expected["sha256"],
        "expected_size_bytes": expected["size_bytes"],
        "sku": sku,
        "version": expected["version"],
        "commercial_sale": COMMERCIAL_SALE,
        "values_exposed": False,
    }
    if not ok:
        raise ValueError("Local package does not match the published delivery manifest.")
    return result


def manifest_document() -> dict[str, Any]:
    """Full multi-SKU manifest for operator offline verification."""
    packages = {sku: package_manifest(sku) for sku in sorted(PACKAGE_OBJECTS)}
    return {
        "commercial_sale": COMMERCIAL_SALE,
        "packages": packages,
        "values_exposed": False,
    }


def write_manifest_json(path: Path) -> Path:
    path.write_text(json.dumps(manifest_document(), indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return path
