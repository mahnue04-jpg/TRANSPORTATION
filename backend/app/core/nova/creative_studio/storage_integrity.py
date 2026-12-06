"""Private storage integrity predicates for commercial delivery.

Read-only checks over metadata and local digests. Never uploads, never
contacts providers, never publishes.
"""
from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any, Mapping


def sha256_file(path: Path, *, max_bytes: int = 512 * 1024 * 1024) -> str:
    source = Path(path)
    if not source.is_file():
        raise FileNotFoundError("Asset file missing")
    size = source.stat().st_size
    if not 0 < size <= max_bytes:
        raise ValueError("Asset exceeds integrity scan limit")
    digest = hashlib.sha256()
    with source.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_asset_integrity(
    *,
    local_path: Path | None,
    expected_sha256: str | None,
    metadata: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    meta = dict(metadata or {})
    blockers: list[str] = []
    actual = None
    if not isinstance(expected_sha256, str) or len(expected_sha256) != 64:
        blockers.append("EXPECTED_CHECKSUM_REQUIRED")
    if local_path is None:
        blockers.append("LOCAL_PATH_REQUIRED_FOR_INTEGRITY_SCAN")
    else:
        try:
            actual = sha256_file(Path(local_path))
        except (OSError, ValueError, FileNotFoundError):
            blockers.append("LOCAL_DIGEST_FAILED")
            actual = None
        if actual and expected_sha256 and actual != expected_sha256:
            blockers.append("CHECKSUM_MISMATCH")
        meta_sha = meta.get("sha256") or meta.get("content_sha256")
        if isinstance(meta_sha, str) and actual and meta_sha != actual:
            blockers.append("METADATA_CHECKSUM_DRIFT")
    return {
        "ok": not blockers,
        "blockers": blockers,
        "expected_sha256": expected_sha256,
        "actual_sha256": actual,
        "publish_ready": False,
        "note": "Integrity scan only. Matching checksums do not authorize publish or paid generation.",
    }
