"""Tenant-scoped registry for presenters, voices, environments, and products.

Crystal demo assets stay in a separate adapter. A general job cannot select them.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path
from typing import Any

SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
KINDS = {"presenter", "voice", "environment", "product"}
CLEARED = {"commercial-cleared", "test-fixture"}


class RegistryError(ValueError):
    pass


def repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def studio_home() -> Path:
    configured = os.environ.get("AMICOR_STUDIO_HOME", "").strip()
    if configured:
        return Path(configured)
    return Path.home() / ".amicor" / "studio"


def registry_root() -> Path:
    configured = os.environ.get("AMICOR_STUDIO_REGISTRY", "").strip()
    if configured:
        return Path(configured)
    return studio_home() / "registry"


def jobs_root() -> Path:
    configured = os.environ.get("AMICOR_STUDIO_JOBS", "").strip()
    if configured:
        return Path(configured)
    return studio_home() / "jobs"


def cache_root() -> Path:
    configured = os.environ.get("AMICOR_STUDIO_CACHE", "").strip()
    if configured:
        return Path(configured)
    return studio_home() / "cache"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _safe_id(value: object, label: str) -> str:
    text = str(value or "").strip()
    if not SAFE_ID.fullmatch(text):
        raise RegistryError(f"invalid {label}")
    return text


def asset_dir(tenant_id: str, kind: str, asset_id: str) -> Path:
    if kind not in KINDS:
        raise RegistryError(f"unsupported asset kind: {kind}")
    return registry_root() / _safe_id(tenant_id, "tenant") / kind / _safe_id(asset_id, "asset id")


def write_asset(record: dict[str, Any], media: Path) -> dict[str, Any]:
    tenant_id = _safe_id(record.get("tenant_id"), "tenant")
    kind = str(record.get("kind") or "")
    asset_id = _safe_id(record.get("id"), "asset id")
    if str(record.get("adapter") or "") == "crystal-demo" and kind != "presenter":
        raise RegistryError("Crystal demo adapter is limited to the demo presenter record")
    if not media.is_file():
        raise RegistryError(f"asset media is missing: {media}")
    folder = asset_dir(tenant_id, kind, asset_id)
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / media.name
    target.write_bytes(media.read_bytes())
    companion = media.with_suffix(media.suffix + ".json")
    registered_companion = folder / companion.name
    alternate_companion = folder / (target.name + ".json")
    config_sha256 = ""
    if companion.is_file():
        registered_companion.write_bytes(companion.read_bytes())
        config_sha256 = sha256_file(registered_companion)
    else:
        for stale in (registered_companion, alternate_companion):
            if stale.is_file() and stale.name != "asset.json":
                stale.unlink()
    saved = {
        "id": asset_id,
        "tenant_id": tenant_id,
        "kind": kind,
        "media": target.name,
        "sha256": sha256_file(target),
        "config_sha256": config_sha256,
        "rights": str(record.get("rights") or "").strip(),
        "owner_approval": record.get("owner_approval") is True,
        "source": str(record.get("source") or "").strip(),
        "adapter": str(record.get("adapter") or "").strip(),
        "license": str(record.get("license") or "").strip(),
        "label": str(record.get("label") or asset_id),
        "motion_capable": record.get("motion_capable") is True,
        "lip_sync_capable": record.get("lip_sync_capable") is True,
    }
    (folder / "asset.json").write_text(json.dumps(saved, indent=2) + "\n", encoding="utf-8")
    return saved


def load_asset(tenant_id: str, kind: str, asset_id: str) -> dict[str, Any]:
    folder = asset_dir(tenant_id, kind, asset_id)
    record_path = folder / "asset.json"
    if not record_path.is_file():
        raise RegistryError(f"{kind} {asset_id} is not registered for this tenant")
    record = json.loads(record_path.read_text(encoding="utf-8"))
    if record.get("tenant_id") != tenant_id:
        raise RegistryError("asset tenant does not match the job tenant")
    media = folder / str(record.get("media") or "")
    if not media.is_file():
        raise RegistryError(f"{kind} media is missing")
    if sha256_file(media) != record.get("sha256"):
        raise RegistryError(f"{kind} media hash does not match the registry")
    companion = media.with_suffix(media.suffix + ".json")
    alternate_companion = media.with_name(media.name + ".json")
    expected_config = str(record.get("config_sha256") or "")
    present_companion = companion if companion.is_file() else alternate_companion if alternate_companion.is_file() else None
    if expected_config:
        if present_companion is None or sha256_file(present_companion) != expected_config:
            raise RegistryError(f"{kind} config hash does not match the registry")
    elif present_companion is not None:
        raise RegistryError(f"{kind} config is present but was not registered")
    elif kind == "voice" and media.suffix.lower() == ".onnx":
        raise RegistryError("voice config is missing")
    record["path"] = str(media)
    return record


def asset_blockers(record: dict[str, Any], *, allow_test_fixture: bool) -> list[str]:
    blockers: list[str] = []
    label = f"{record.get('kind')} {record.get('id')}"
    if record.get("adapter") == "crystal-demo":
        blockers.append(f"{label} is a Crystal demo asset and cannot be used by a general job")
    rights = str(record.get("rights") or "")
    if rights == "test-fixture" and not allow_test_fixture:
        blockers.append(f"{label} is a test fixture and is not cleared for customer production")
    elif rights not in CLEARED:
        blockers.append(f"{label} rights are not cleared")
    if record.get("owner_approval") is not True:
        blockers.append(f"{label} is missing owner approval")
    if not str(record.get("source") or "").strip():
        blockers.append(f"{label} is missing a source")
    if record.get("kind") == "voice" and rights == "commercial-cleared" and not str(record.get("license") or "").strip():
        blockers.append(f"{label} is missing a voice license")
    return blockers
