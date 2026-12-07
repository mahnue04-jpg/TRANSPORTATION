"""Owner-scoped private playback/download grants with expiry and revocation.

In-memory store suitable for staging tests. Never issues URL bearer tokens.
Cross-tenant access always fails closed. No publish side effects.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Mapping
from uuid import uuid4


class DeliveryAccessError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _aware(value: datetime | None = None) -> datetime:
    if value is None:
        return datetime.now(timezone.utc)
    if value.tzinfo is None or value.utcoffset() is None:
        raise DeliveryAccessError("CLOCK_NOT_AWARE", "Aware UTC clock required")
    return value.astimezone(timezone.utc)


@dataclass
class DeliveryGrant:
    grant_id: str
    owner_id: str
    project_id: str
    asset_id: str
    purpose: str
    created_at: datetime
    expires_at: datetime
    revoked_at: datetime | None = None
    sha256: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "grant_id": self.grant_id,
            "owner_id": self.owner_id,
            "project_id": self.project_id,
            "asset_id": self.asset_id,
            "purpose": self.purpose,
            "created_at": self.created_at.isoformat(),
            "expires_at": self.expires_at.isoformat(),
            "revoked_at": self.revoked_at.isoformat() if self.revoked_at else None,
            "sha256": self.sha256,
            "bearer_token_in_url": False,
            "active": self.revoked_at is None,
        }


class DeliveryAccessStore:
    """Tenant-isolated grant ledger. Keys never leak across owners."""

    def __init__(self) -> None:
        self._grants: dict[str, DeliveryGrant] = {}

    def issue_grant(
        self,
        *,
        owner_id: str,
        project_id: str,
        asset_id: str,
        purpose: str,
        ttl_seconds: int = 900,
        sha256: str | None = None,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        if not isinstance(owner_id, str) or not owner_id.strip():
            raise DeliveryAccessError("OWNER_REQUIRED", "Owner id required")
        if not isinstance(project_id, str) or not project_id.strip():
            raise DeliveryAccessError("PROJECT_REQUIRED", "Project id required")
        if not isinstance(asset_id, str) or not asset_id.strip():
            raise DeliveryAccessError("ASSET_REQUIRED", "Asset id required")
        if purpose not in {"protected_playback", "secure_download"}:
            raise DeliveryAccessError("PURPOSE_INVALID", "Unsupported delivery purpose")
        if not isinstance(ttl_seconds, int) or not 60 <= ttl_seconds <= 3600:
            raise DeliveryAccessError("TTL_INVALID", "TTL must be 60–3600 seconds")
        if sha256 is not None and (not isinstance(sha256, str) or len(sha256) != 64):
            raise DeliveryAccessError("CHECKSUM_INVALID", "sha256 must be 64 hex chars")
        clock = _aware(now)
        grant = DeliveryGrant(
            grant_id=f"dlg_{uuid4().hex}",
            owner_id=owner_id.strip(),
            project_id=project_id.strip(),
            asset_id=asset_id.strip(),
            purpose=purpose,
            created_at=clock,
            expires_at=clock + timedelta(seconds=ttl_seconds),
            sha256=sha256,
        )
        self._grants[grant.grant_id] = grant
        return {
            **grant.as_dict(),
            "status": "ISSUED",
            "query_token_forbidden": True,
            "cache_control": "private, no-store",
        }

    def revoke_grant(self, *, owner_id: str, grant_id: str, now: datetime | None = None) -> dict[str, Any]:
        grant = self._require_owned(owner_id, grant_id)
        clock = _aware(now)
        if grant.revoked_at is None:
            grant.revoked_at = clock
        return {**grant.as_dict(), "status": "REVOKED"}

    def authorize(
        self,
        *,
        owner_id: str,
        project_id: str,
        asset_id: str,
        grant_id: str,
        purpose: str,
        now: datetime | None = None,
        sha256: str | None = None,
    ) -> dict[str, Any]:
        grant = self._require_owned(owner_id, grant_id)
        clock = _aware(now)
        blockers: list[str] = []
        if grant.project_id != project_id or grant.asset_id != asset_id:
            blockers.append("GRANT_SCOPE_MISMATCH")
        if grant.purpose != purpose:
            blockers.append("PURPOSE_MISMATCH")
        if grant.revoked_at is not None:
            blockers.append("GRANT_REVOKED")
        if clock >= grant.expires_at:
            blockers.append("GRANT_EXPIRED")
        if grant.sha256 and sha256 and grant.sha256 != sha256:
            blockers.append("CHECKSUM_MISMATCH")
        if blockers:
            return {
                "authorized": False,
                "status": "DENIED",
                "blockers": blockers,
                "grant": grant.as_dict(),
                "cross_owner_denied": True,
            }
        return {
            "authorized": True,
            "status": "AUTHORIZED",
            "blockers": [],
            "grant": grant.as_dict(),
            "cross_owner_denied": True,
            "bearer_token_in_url": False,
            "cache_control": "private, no-store",
        }

    def assert_tenant_isolation(
        self,
        *,
        owner_id: str,
        other_owner_id: str,
        grant_id: str,
    ) -> dict[str, Any]:
        if owner_id == other_owner_id:
            raise DeliveryAccessError("DISTINCT_OWNERS_REQUIRED", "Owners must differ")
        try:
            self._require_owned(other_owner_id, grant_id)
            leaked = True
        except DeliveryAccessError as exc:
            leaked = exc.code != "GRANT_NOT_FOUND" and exc.code != "CROSS_OWNER_DENIED"
            if exc.code == "CROSS_OWNER_DENIED":
                return {
                    "isolated": True,
                    "status": "CROSS_OWNER_DENIED",
                    "cross_owner_denied": True,
                }
            if exc.code == "GRANT_NOT_FOUND":
                return {
                    "isolated": True,
                    "status": "GRANT_NOT_VISIBLE",
                    "cross_owner_denied": True,
                }
        if leaked:
            return {"isolated": False, "status": "LEAK", "cross_owner_denied": False}
        return {"isolated": True, "status": "CROSS_OWNER_DENIED", "cross_owner_denied": True}

    def _require_owned(self, owner_id: str, grant_id: str) -> DeliveryGrant:
        grant = self._grants.get(grant_id)
        if grant is None:
            raise DeliveryAccessError("GRANT_NOT_FOUND", "Grant not found")
        if grant.owner_id != owner_id:
            raise DeliveryAccessError("CROSS_OWNER_DENIED", "Cross-owner delivery access denied")
        return grant


_STORE = DeliveryAccessStore()


def get_delivery_access_store() -> DeliveryAccessStore:
    return _STORE


def reset_delivery_access_store_for_tests() -> None:
    global _STORE
    _STORE = DeliveryAccessStore()


def job_claim_key(*, owner_id: str, project_id: str, job_kind: str, idempotency_key: str) -> str:
    """Stable restart/idempotency key scoped to one owner+project."""
    if not all(isinstance(v, str) and v.strip() for v in (owner_id, project_id, job_kind, idempotency_key)):
        raise DeliveryAccessError("IDEMPOTENCY_KEY_INVALID", "Idempotency fields required")
    if len(idempotency_key) > 200:
        raise DeliveryAccessError("IDEMPOTENCY_KEY_TOO_LONG", "Idempotency key too long")
    return f"{owner_id.strip()}::{project_id.strip()}::{job_kind.strip()}::{idempotency_key.strip()}"


def claim_or_replay_job(
    ledger: dict[str, Mapping[str, Any]],
    *,
    owner_id: str,
    project_id: str,
    job_kind: str,
    idempotency_key: str,
    payload: Mapping[str, Any],
) -> dict[str, Any]:
    """Record first claim; identical retries replay without duplicating work."""
    key = job_claim_key(
        owner_id=owner_id,
        project_id=project_id,
        job_kind=job_kind,
        idempotency_key=idempotency_key,
    )
    existing = ledger.get(key)
    if existing is not None:
        if dict(existing.get("payload") or {}) != dict(payload):
            return {
                "status": "CONFLICT",
                "idempotent_replay": False,
                "blockers": ["IDEMPOTENCY_PAYLOAD_MISMATCH"],
                "claim_key": key,
            }
        return {
            "status": "REPLAY",
            "idempotent_replay": True,
            "blockers": [],
            "claim_key": key,
            "record": dict(existing),
        }
    record = {
        "owner_id": owner_id,
        "project_id": project_id,
        "job_kind": job_kind,
        "idempotency_key": idempotency_key,
        "payload": dict(payload),
        "status": "CLAIMED",
        "provider_submission_authorized": False,
    }
    ledger[key] = record
    return {
        "status": "CLAIMED",
        "idempotent_replay": False,
        "blockers": [],
        "claim_key": key,
        "record": record,
    }
