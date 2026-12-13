"""Explicit consent gate before growth-audit processing. Fail-closed."""
import json
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import timedelta, timezone
from urllib.parse import urlsplit

from .commerce_growth_audit_retrieval import assert_public_hostname

_CONSENT_VERSION = "growth_audit_v1"
_MAX_AGE = timedelta(days=365)


def _scope(value):
    if not isinstance(value, str) or not value.strip() or len(value) > 200:
        raise ValueError("Invalid owner scope")
    return value


def _site_root(site_url):
    if not isinstance(site_url, str) or not 1 <= len(site_url) <= 2048:
        raise ValueError("Invalid site URL")
    parsed = urlsplit(site_url)
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.port not in (None, 443)
        or parsed.query
        or parsed.fragment
        or parsed.path not in ("", "/")
    ):
        raise ValueError("Clean HTTPS site root required")
    host = assert_public_hostname(parsed.hostname)
    return host, site_url.rstrip("/") + "/"


@dataclass(frozen=True)
class GrowthAuditConsentSubmission:
    request_id: str
    site_url: str
    consent_version: str
    explicit_acknowledgment: bool
    allowlisted_host: str


class GrowthAuditConsentStore:
    def __init__(self, path):
        self.path = str(path)
        if self.path == ":memory:":
            raise ValueError("Persistent path required")
        with closing(self._connect()) as db, db:
            db.execute(
                """CREATE TABLE IF NOT EXISTS growth_audit_consent (
                scope TEXT NOT NULL,
                request_id TEXT NOT NULL,
                site_host TEXT NOT NULL,
                site_url TEXT NOT NULL,
                consent_version TEXT NOT NULL,
                explicit_ack INTEGER NOT NULL,
                recorded_at TEXT NOT NULL,
                PRIMARY KEY(scope, request_id))"""
            )

    def _connect(self):
        return sqlite3.connect(self.path, timeout=5)

    def record_consent(self, *, authorized_scope, owner_authenticated, submission, now):
        _scope(authorized_scope)
        if owner_authenticated is not True:
            raise ValueError("Owner authentication required")
        if not isinstance(submission, GrowthAuditConsentSubmission):
            raise ValueError("Consent submission required")
        if now.utcoffset() is None:
            raise ValueError("Timezone-aware time required")
        if submission.explicit_acknowledgment is not True:
            raise ValueError("Explicit acknowledgment required")
        if submission.consent_version != _CONSENT_VERSION:
            raise ValueError("Unsupported consent version")
        host, normalized_site = _site_root(submission.site_url)
        if submission.allowlisted_host.casefold() != host:
            raise ValueError("Allowlisted host must match site URL")
        stamp = now.astimezone(timezone.utc).isoformat(timespec="microseconds")
        with closing(self._connect()) as db, db:
            db.execute(
                """INSERT OR REPLACE INTO growth_audit_consent
                (scope,request_id,site_host,site_url,consent_version,explicit_ack,recorded_at)
                VALUES (?,?,?,?,?,?,?)""",
                (
                    authorized_scope,
                    submission.request_id.strip(),
                    host,
                    normalized_site,
                    submission.consent_version,
                    1,
                    stamp,
                ),
            )
        return {
            "status": "CONSENT_RECORDED",
            "request_id": submission.request_id.strip(),
            "allowlisted_host": host,
            "consent_version": _CONSENT_VERSION,
            "processing_authorized": False,
            "independently_verified": False,
        }

    def load_verified_gate(self, *, authorized_scope, request_id, site_url, now):
        _scope(authorized_scope)
        expected_host, expected_site = _site_root(site_url)
        with closing(self._connect()) as db:
            row = db.execute(
                """SELECT site_host, site_url, consent_version, explicit_ack, recorded_at
                FROM growth_audit_consent WHERE scope=? AND request_id=?""",
                (authorized_scope, request_id.strip()),
            ).fetchone()
        if not row:
            raise ValueError("Consent not recorded")
        site_host, recorded_site, version, explicit_ack, recorded_at = row
        if explicit_ack != 1 or version != _CONSENT_VERSION:
            raise ValueError("Consent invalid")
        if site_host != expected_host or recorded_site != expected_site:
            raise ValueError("Consent site mismatch")
        from datetime import datetime

        observed = datetime.fromisoformat(recorded_at.replace("Z", "+00:00"))
        if observed.utcoffset() is None:
            observed = observed.replace(tzinfo=timezone.utc)
        if now.utcoffset() is None:
            raise ValueError("Timezone-aware time required")
        if not observed <= now <= observed + _MAX_AGE:
            raise ValueError("Consent stale or not yet valid")
        return {
            "status": "CONSENT_VERIFIED",
            "request_id": request_id.strip(),
            "allowlisted_host": site_host,
            "site_url": recorded_site,
            "consent_recorded": True,
            "processing_allowed": True,
            "network_retrieval_allowed": True,
            "consent_independently_verified": False,
        }


def consent_gate_for_processing(*, consent_store, authorized_scope, request_id, site_url, now):
    """Fail-closed gate used before fetch or audit preparation."""
    return consent_store.load_verified_gate(
        authorized_scope=authorized_scope,
        request_id=request_id,
        site_url=site_url,
        now=now,
    )