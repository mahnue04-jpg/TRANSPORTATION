"""Owner-only isolated rehearsal copies of fictional Director sessions.

Copies JSON plans into a distinct rehearsal ID. Never reads, copies, or uploads
Magical Forest Adventure or AMICOR Kids Letters Come Alive media. Originals stay
immutable. Family assets are not accepted as source material.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.core.nova.creative_studio.director_isolated import isolated_media_root
from app.core.nova.creative_studio.director_protect import (
    ProtectedProjectError,
    assert_fixture_is_original,
    assert_isolated_storage,
    assert_not_protected,
    is_protected_project,
)
from app.core.nova.creative_studio.models import new_id

REHEARSAL_AUTH_ENV = "NOVA_CREATIVE_DIRECTOR_REHEARSAL_AUTHORIZED"
_TRUE = {"1", "true", "yes", "on"}
_OWNER_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$")
_REHEARSAL_ID_RE = re.compile(r"^rehearsal_[0-9a-f]{12}$")
_REHEARSAL_COPY_NAMES = frozenset({"original-locked.json", "rehearsal-session.json", "manifest.json"})


class RehearsalError(Exception):
    def __init__(self, code: str, message: str, *, http_status: int = 403):
        super().__init__(message)
        self.code = code
        self.message = message
        self.http_status = http_status


def rehearsal_authorized() -> bool:
    return str(os.getenv(REHEARSAL_AUTH_ENV) or "").strip().lower() in _TRUE


def rehearsal_root() -> Path:
    root = isolated_media_root() / "rehearsal-copies"
    root.mkdir(parents=True, exist_ok=True)
    return assert_isolated_storage(root)


def _require_rehearsal_auth() -> None:
    if not rehearsal_authorized():
        raise RehearsalError(
            "REHEARSAL_UNAUTHORIZED",
            "Owner-only rehearsal copy is locked. Set the isolated rehearsal authorization env for this review runtime.",
        )


def _strict_child(path: Path, parent: Path) -> bool:
    try:
        return path.resolve() != parent.resolve() and path.resolve().is_relative_to(parent.resolve())
    except (OSError, ValueError):
        return False


def _safe_owner_id(owner_id: str) -> str:
    owner = str(owner_id or "").strip()
    parts = owner.replace("\\", "/").split("/")
    if (
        not _OWNER_ID_RE.fullmatch(owner)
        or owner in {".", ".."}
        or any(part in {".", "..", ""} for part in parts)
        or set(owner) <= {".", "-", "_"}
    ):
        raise RehearsalError("REHEARSAL_ID_INVALID", "That rehearsal id is not a valid isolated copy id.")
    return owner


def rehearsal_folder(owner_id: str, rehearsal_id: str) -> Path:
    """Resolve a rehearsal directory that cannot escape the owner folder."""
    owner = _safe_owner_id(owner_id)
    copy_id = str(rehearsal_id or "").strip()
    if not _REHEARSAL_ID_RE.fullmatch(copy_id):
        raise RehearsalError("REHEARSAL_ID_INVALID", "That rehearsal id is not a valid isolated copy id.")
    root = rehearsal_root().resolve()
    owner_path = root / owner
    if owner_path.is_symlink():
        raise RehearsalError("REHEARSAL_PATH_REFUSED", "Rehearsal owner folders cannot be symbolic links.")
    owner_root = owner_path.resolve()
    folder_path = owner_path / copy_id
    if folder_path.is_symlink():
        raise RehearsalError("REHEARSAL_PATH_REFUSED", "Rehearsal copy folders cannot be symbolic links.")
    folder = folder_path.resolve()
    if not _strict_child(owner_root, root):
        raise RehearsalError("REHEARSAL_PATH_REFUSED", "Rehearsal owner folders must stay inside the rehearsal root.")
    if not _strict_child(folder, owner_root):
        raise RehearsalError("REHEARSAL_PATH_REFUSED", "Rehearsal paths must stay inside the owner rehearsal folder.")
    return folder


def _assert_manifest_association(manifest: dict[str, Any], owner_id: str, rehearsal_id: str) -> None:
    if str(manifest.get("owner_id") or "") != str(owner_id).strip():
        raise RehearsalError("REHEARSAL_OWNER_MISMATCH", "That rehearsal copy belongs to a different isolated owner.")
    if str(manifest.get("rehearsal_id") or "") != str(rehearsal_id).strip():
        raise RehearsalError("REHEARSAL_ID_INVALID", "That rehearsal id is not a valid isolated copy id.")
    if not str(manifest.get("source_session_id") or "").strip():
        raise RehearsalError("REHEARSAL_SOURCE_MISSING", "The rehearsal manifest is missing its source session id.")


def _assert_copy_children(folder: Path) -> None:
    for child in folder.iterdir():
        if child.is_symlink() or not child.is_file() or child.name not in _REHEARSAL_COPY_NAMES:
            raise RehearsalError(
                "REHEARSAL_PATH_REFUSED",
                "Rehearsal rollback will only remove an isolated copy folder.",
            )


def _regular_copy_file(folder: Path, name: str) -> Path | None:
    path = folder / name
    if path.exists() and (path.is_symlink() or not path.is_file()):
        raise RehearsalError("REHEARSAL_PATH_REFUSED", "Rehearsal copy folders cannot be symbolic links.")
    if not path.is_file():
        return None
    return path


def _read_json_object(path: Path, *, required: bool) -> dict[str, Any] | None:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        if required:
            raise RehearsalError("REHEARSAL_MALFORMED", "The rehearsal copy is unreadable.")
        return None
    if not isinstance(payload, dict):
        if required:
            raise RehearsalError("REHEARSAL_MALFORMED", "The rehearsal copy is unreadable.")
        return None
    return payload


def _record_owner(payload: dict[str, Any], owner_id: str, *, required: bool) -> None:
    file_owner = str(payload.get("owner_id") or "").strip()
    if required and not file_owner:
        raise RehearsalError("REHEARSAL_OWNER_MISMATCH", "That rehearsal copy belongs to a different isolated owner.")
    if file_owner and file_owner != str(owner_id).strip():
        raise RehearsalError("REHEARSAL_OWNER_MISMATCH", "That rehearsal copy belongs to a different isolated owner.")


def _require_equal_sources(values: list[str]) -> str:
    cleaned = [str(value or "").strip() for value in values]
    if any(not value for value in cleaned) or len(set(cleaned)) != 1:
        raise RehearsalError(
            "REHEARSAL_SOURCE_MISMATCH",
            "The rehearsal copy source session ids do not match.",
        )
    return cleaned[0]


def _assert_complete_copy_records(folder: Path, owner_id: str, rehearsal_id: str) -> tuple[str, dict[str, Any]]:
    """Require regular copy files and matching source identities before checksums."""
    _assert_copy_children(folder)
    original_path = _regular_copy_file(folder, "original-locked.json")
    session_path = _regular_copy_file(folder, "rehearsal-session.json")
    manifest_path = _regular_copy_file(folder, "manifest.json")
    if original_path is None or session_path is None or manifest_path is None:
        raise RehearsalError("REHEARSAL_NOT_FOUND", "That rehearsal copy was not found.", http_status=404)
    original = _read_json_object(original_path, required=True)
    session = _read_json_object(session_path, required=True)
    manifest = _read_json_object(manifest_path, required=True)
    assert original is not None and session is not None and manifest is not None
    for payload in (original, session, manifest):
        _record_owner(payload, owner_id, required=True)
    copy_id = str(rehearsal_id).strip()
    session_id = str(session.get("id") or session.get("rehearsal_id") or "").strip()
    manifest_id = str(manifest.get("rehearsal_id") or "").strip()
    if session_id != copy_id or manifest_id != copy_id:
        raise RehearsalError("REHEARSAL_ID_INVALID", "That rehearsal id is not a valid isolated copy id.")
    source = _require_equal_sources(
        [
            str(original.get("id") or ""),
            str(session.get("source_session_id") or ""),
            str(manifest.get("source_session_id") or ""),
        ]
    )
    meta_source = str((session.get("metadata") or {}).get("source_session_id") or "").strip()
    if meta_source and meta_source != source:
        raise RehearsalError("REHEARSAL_SOURCE_MISMATCH", "The rehearsal copy source session ids do not match.")
    _assert_manifest_association(manifest, owner_id, rehearsal_id)
    return source, manifest


def _inspect_incomplete_copy(folder: Path, owner_id: str, rehearsal_id: str) -> str | None:
    """Bounded cleanup when no manifest exists. Mismatched sources still fail closed."""
    _assert_copy_children(folder)
    sources: list[str] = []
    original_path = _regular_copy_file(folder, "original-locked.json")
    session_path = _regular_copy_file(folder, "rehearsal-session.json")
    if original_path is not None:
        original = _read_json_object(original_path, required=False)
        if original is not None:
            _record_owner(original, owner_id, required=False)
            source = str(original.get("id") or "").strip()
            if source:
                sources.append(source)
    if session_path is not None:
        session = _read_json_object(session_path, required=False)
        if session is not None:
            _record_owner(session, owner_id, required=False)
            rid = str(session.get("id") or session.get("rehearsal_id") or "").strip()
            if rid and rid != str(rehearsal_id).strip():
                raise RehearsalError("REHEARSAL_ID_INVALID", "That rehearsal id is not a valid isolated copy id.")
            source = str(session.get("source_session_id") or "").strip()
            if source:
                sources.append(source)
    if not sources:
        return None
    if len(set(sources)) != 1:
        raise RehearsalError("REHEARSAL_SOURCE_MISMATCH", "The rehearsal copy source session ids do not match.")
    return sources[0]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _json_bytes(payload: Any) -> bytes:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")


def _sha256_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def _plan_only(session: dict[str, Any]) -> dict[str, Any]:
    """JSON plan snapshot. Artifact and library file paths are omitted, never copied."""
    plan = session.get("plan") or {}
    return {
        "id": session.get("id"),
        "owner_id": session.get("owner_id"),
        "studio_project_id": session.get("studio_project_id"),
        "title": session.get("title") or plan.get("title"),
        "category": session.get("category"),
        "plan": plan,
        "prompt": session.get("prompt"),
        "mode": session.get("mode"),
        "artifacts": [],
        "library": {"items": []},
        "family_media": False,
    }


def create_rehearsal_copy(
    session: dict[str, Any],
    *,
    owner_id: str,
    authorize_owner_rehearsal: bool,
    confirm_fictional_only: bool,
) -> dict[str, Any]:
    _require_rehearsal_auth()
    if authorize_owner_rehearsal is not True or confirm_fictional_only is not True:
        raise RehearsalError(
            "REHEARSAL_AUTHORIZATION_REQUIRED",
            "Rehearsal copy needs explicit owner authorization and a fictional-only confirmation.",
        )
    if str(session.get("owner_id") or "") != str(owner_id):
        raise RehearsalError("REHEARSAL_OWNER_MISMATCH", "Rehearsal copies stay on the same isolated owner.")
    plan = session.get("plan") or {}
    title = str(session.get("title") or plan.get("title") or "")
    extra = json.dumps(
        {
            "prompt": session.get("prompt"),
            "characters": plan.get("characters"),
            "category": session.get("category"),
        },
        default=str,
    )
    if is_protected_project(
        project_id=session.get("studio_project_id"),
        title=title,
        metadata=session.get("metadata"),
        extra_text=extra,
    ):
        raise ProtectedProjectError(
            "PROTECTED_PROJECT",
            "Protected owner projects cannot be rehearsal-copied. Originals stay frozen.",
        )
    assert_not_protected(
        project_id=session.get("studio_project_id"),
        title=title,
        metadata=session.get("metadata"),
        extra_text=extra,
        operation="rehearsal_copy",
    )
    assert_fixture_is_original(title, session.get("prompt"), json.dumps(plan.get("characters") or []))

    source_id = str(session.get("id") or "").strip()
    if not source_id:
        raise RehearsalError("REHEARSAL_SOURCE_MISSING", "The source session has no id.")
    copy_id = new_id("rehearsal")
    folder = rehearsal_folder(owner_id, copy_id)
    if folder.exists():
        raise RehearsalError("REHEARSAL_ID_COLLISION", "A rehearsal copy already uses that id.")
    folder.mkdir(parents=True, exist_ok=True)
    try:
        snapshot = _plan_only(session)
        original = {
            **snapshot,
            "copied_at": _now(),
            "immutable": True,
            "family_media": False,
        }
        original_bytes = _json_bytes(original)
        original_path = folder / "original-locked.json"
        original_path.write_bytes(original_bytes)
        original_path.chmod(0o444)

        rehearsal_session = {
            "id": copy_id,
            "source_session_id": source_id,
            "owner_id": owner_id,
            "studio_project_id": None,
            "title": f"[REHEARSAL] {title}"[:200],
            "category": session.get("category"),
            "plan": json.loads(json.dumps(plan, default=str)),
            "prompt": session.get("prompt"),
            "metadata": {
                "rehearsal_copy": True,
                "source_session_id": source_id,
                "family_media": False,
                "protected_owner_project": False,
            },
            "status": "rehearsal",
            "created_at": _now(),
        }
        if str(rehearsal_session["title"]).lower().startswith("[rehearsal] magical") or is_protected_project(title=rehearsal_session["title"]):
            raise ProtectedProjectError("PROTECTED_PROJECT", "Protected titles cannot be rehearsal-copied.")
        copy_bytes = _json_bytes(rehearsal_session)
        copy_path = folder / "rehearsal-session.json"
        copy_path.write_bytes(copy_bytes)

        manifest = {
            "rehearsal_id": copy_id,
            "source_session_id": source_id,
            "owner_id": owner_id,
            "created_at": _now(),
            "locked": True,
            "family_media": False,
            "binary_media_copied": False,
            "original_sha256": _sha256_bytes(original_bytes),
            "copy_sha256": _sha256_bytes(copy_bytes),
            "original_path": str(original_path),
            "copy_path": str(copy_path),
            "rollback": "delete this rehearsal folder only; originals stay",
        }
        manifest_path = folder / "manifest.json"
        manifest_path.write_bytes(_json_bytes(manifest))
        manifest_path.chmod(0o444)
        return {
            "ok": True,
            "rehearsal_id": copy_id,
            "source_session_id": source_id,
            "folder": str(folder),
            "manifest": manifest,
            "immutable_original": True,
            "family_media": False,
            "message": "Fictional rehearsal copy created with a locked checksum manifest. Originals were not modified.",
        }
    except Exception:
        shutil.rmtree(folder, ignore_errors=True)
        raise


def load_rehearsal_manifest(owner_id: str, rehearsal_id: str) -> dict[str, Any]:
    folder = rehearsal_folder(owner_id, rehearsal_id)
    if not folder.exists() or not folder.is_dir():
        raise RehearsalError("REHEARSAL_NOT_FOUND", "That rehearsal copy was not found.", http_status=404)
    _source, manifest = _assert_complete_copy_records(folder, owner_id, rehearsal_id)
    return manifest


def verify_rehearsal_checksums(owner_id: str, rehearsal_id: str) -> dict[str, Any]:
    folder = rehearsal_folder(owner_id, rehearsal_id)
    if not folder.exists() or not folder.is_dir():
        raise RehearsalError("REHEARSAL_NOT_FOUND", "That rehearsal copy was not found.", http_status=404)
    _source, manifest = _assert_complete_copy_records(folder, owner_id, rehearsal_id)
    original = (folder / "original-locked.json").read_bytes()
    copy = (folder / "rehearsal-session.json").read_bytes()
    original_ok = _sha256_bytes(original) == manifest.get("original_sha256")
    copy_ok = _sha256_bytes(copy) == manifest.get("copy_sha256")
    if not original_ok:
        raise RehearsalError("REHEARSAL_ORIGINAL_TAMPERED", "The locked original checksum does not match.")
    if not copy_ok:
        raise RehearsalError("REHEARSAL_COPY_TAMPERED", "The rehearsal session checksum does not match.")
    return {"ok": True, "original_ok": True, "copy_ok": True, "manifest": manifest}


def rollback_rehearsal_copy(owner_id: str, rehearsal_id: str) -> dict[str, Any]:
    _require_rehearsal_auth()
    folder = rehearsal_folder(owner_id, rehearsal_id)
    if not folder.exists() or not folder.is_dir():
        raise RehearsalError("REHEARSAL_NOT_FOUND", "That rehearsal copy was not found.", http_status=404)
    manifest_path = folder / "manifest.json"
    if manifest_path.is_symlink():
        raise RehearsalError("REHEARSAL_PATH_REFUSED", "Rehearsal copy folders cannot be symbolic links.")
    if manifest_path.is_file():
        source_id, _manifest = _assert_complete_copy_records(folder, owner_id, rehearsal_id)
    else:
        source_id = _inspect_incomplete_copy(folder, owner_id, rehearsal_id)
    shutil.rmtree(folder)
    return {
        "ok": True,
        "rolled_back": True,
        "rehearsal_id": rehearsal_id,
        "source_session_id": source_id,
        "originals_untouched": True,
        "message": "Rehearsal copy removed. Source session IDs and files were not modified.",
    }
