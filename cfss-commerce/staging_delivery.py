"""Isolated staging delivery for a purchased software version.

This module does not call Cloudflare, Stripe, or the Nova Operations storage
client. It keeps private packages and entitlement records on the staging
machine. Commercial sale stays blocked.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import re
import secrets
import shutil
import sqlite3
import time
from pathlib import Path

REFUND_WINDOW_DAYS = 14
VOLUNTARY_REFUND_REASON = "refund"
LATER_REVOCATION_REASONS = frozenset({"dispute", "chargeback", "security", "legal_refund"})
SUPPORT_MONTHS = 12
TOKEN_TTL_SECONDS = 7 * 24 * 3600
TOKEN_DOWNLOAD_LIMIT = 5
COMMERCIAL_SALE = "BLOCKED"
SUBSCRIPTION = False
VERSION_ACCESS = "purchased_version_indefinite"
RESERVED_BUCKETS = frozenset({
    "amicor-nova-operations-prod",
    "amicor-nova-studio-staging",
    "amicor-prod",
})


class DeliveryError(RuntimeError):
    pass


def infrastructure_boundary() -> dict:
    return {
        "commercial_sale": COMMERCIAL_SALE,
        "subscription": SUBSCRIPTION,
        "refund_window_days": REFUND_WINDOW_DAYS,
        "voluntary_refund_reason": VOLUNTARY_REFUND_REASON,
        "later_revocation_reasons": sorted(LATER_REVOCATION_REASONS),
        "support_months": SUPPORT_MONTHS,
        "version_access": VERSION_ACCESS,
        "reserved_buckets": sorted(RESERVED_BUCKETS),
        "remote_writes": False,
    }


def add_months(epoch: int, months: int) -> int:
    current = datetime.fromtimestamp(epoch, timezone.utc)
    index = current.month - 1 + months
    year = current.year + index // 12
    month = index % 12 + 1
    if month == 12:
        following = datetime(year + 1, 1, 1, tzinfo=timezone.utc)
    else:
        following = datetime(year, month + 1, 1, tzinfo=timezone.utc)
    last_day = (following - timedelta(days=1)).day
    day = min(current.day, last_day)
    shifted = current.replace(day=1, year=year, month=month).replace(day=day)
    return int(shifted.timestamp())


def reject_remote_bucket(name: str | None) -> None:
    cleaned = (name or "").strip()
    if not cleaned:
        return
    if cleaned in RESERVED_BUCKETS or cleaned.startswith("amicor-nova-operations"):
        raise DeliveryError(
            "Software delivery cannot use an existing AMICOR operations, studio, or production bucket."
        )


def _email(value: str) -> str:
    email = str(value or "").strip().lower()
    if len(email) > 254 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise DeliveryError("A valid customer email is required.")
    return email


def _review_reference(value: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{8,80}", value):
        raise DeliveryError("Private operator review reference required.")
    return value


class _Closing:
    def __init__(self, connection: sqlite3.Connection):
        self._connection = connection

    def __enter__(self) -> sqlite3.Connection:
        return self._connection

    def __exit__(self, exc_type, exc, tb) -> None:
        self._connection.close()


class StagingDelivery:
    def __init__(self, root: Path, *, sku: str, price_cents: int, product_name: str):
        if not re.fullmatch(r"[a-z0-9_]{3,40}", sku):
            raise DeliveryError("Invalid product SKU.")
        if not isinstance(price_cents, int) or price_cents <= 0:
            raise DeliveryError("Invalid one-time price.")
        self.root = Path(root).resolve()
        self.private = self.root / "private"
        self.public = self.root / "public"
        self.db_path = self.root / "entitlements.sqlite3"
        self.sku = sku
        self.price_cents = price_cents
        self.product_name = product_name
        self.private.mkdir(parents=True, exist_ok=True)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init()

    def db(self) -> _Closing:
        connection = sqlite3.connect(str(self.db_path), timeout=10, isolation_level=None)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA busy_timeout=10000")
        return _Closing(connection)

    def _init(self) -> None:
        with self.db() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS packages (
                    version TEXT PRIMARY KEY,
                    sha256 TEXT NOT NULL,
                    size_bytes INTEGER NOT NULL,
                    published_at INTEGER NOT NULL);
                CREATE TABLE IF NOT EXISTS entitlements (
                    entitlement_id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL UNIQUE,
                    email TEXT NOT NULL,
                    version TEXT NOT NULL,
                    purchased_at INTEGER NOT NULL,
                    support_until INTEGER NOT NULL,
                    refund_until INTEGER NOT NULL,
                    state TEXT NOT NULL,
                    token_hash TEXT NOT NULL UNIQUE,
                    token_expires_at INTEGER NOT NULL,
                    download_count INTEGER NOT NULL DEFAULT 0);
                CREATE TABLE IF NOT EXISTS reviews (
                    reference TEXT PRIMARY KEY,
                    entitlement_id TEXT NOT NULL,
                    action TEXT NOT NULL,
                    created_at INTEGER NOT NULL);
            """)

    def _package_path(self, version: str) -> Path:
        if not re.fullmatch(r"[A-Za-z0-9._-]{1,40}", version):
            raise DeliveryError("Invalid package version.")
        path = (self.private / f"{self.sku}-{version}.zip").resolve()
        if not path.is_relative_to(self.private.resolve()):
            raise DeliveryError("Package path escaped the private store.")
        return path

    def publish(self, source: Path, version: str) -> dict:
        path = self._package_path(version)
        data = Path(source).read_bytes()
        if len(data) < 32 or data[:2] != b"PK":
            raise DeliveryError("Private package must be a ZIP.")
        digest = hashlib.sha256(data).hexdigest()
        path.write_bytes(data)
        published_at = int(time.time())
        with self.db() as db:
            db.execute(
                """INSERT INTO packages (version, sha256, size_bytes, published_at)
                   VALUES (?,?,?,?)
                   ON CONFLICT(version) DO UPDATE SET
                     sha256=excluded.sha256, size_bytes=excluded.size_bytes,
                     published_at=excluded.published_at""",
                (version, digest, len(data), published_at),
            )
        return {"version": version, "sha256": digest, "bytes": len(data)}

    def accept_payment(self, proof: dict, *, now: int | None = None) -> dict:
        if proof.get("livemode") is not False:
            raise DeliveryError("Staging delivery accepts test payments only.")
        if proof.get("payment_status") != "paid" or proof.get("status") != "complete":
            raise DeliveryError("Payment is not complete.")
        if proof.get("mode") != "payment":
            raise DeliveryError("A subscription cannot create a software entitlement.")
        if proof.get("currency") != "usd" or proof.get("sku") != self.sku:
            raise DeliveryError("Product or currency mismatch.")
        session_id = proof.get("session_id", "")
        if not isinstance(session_id, str) or not re.fullmatch(r"cs_test_[A-Za-z0-9_]+", session_id):
            raise DeliveryError("Staging delivery requires a test checkout session.")
        try:
            subtotal = int(proof["amount_subtotal"])
            tax = int(proof["amount_tax"])
            total = int(proof["amount_total"])
        except (KeyError, TypeError, ValueError):
            raise DeliveryError("Price does not match the approved one-time amount.") from None
        if subtotal != self.price_cents or tax < 0 or total != subtotal + tax:
            raise DeliveryError("Price does not match the approved one-time amount.")
        email = _email(proof.get("email", ""))
        version = proof.get("version", "")
        path = self._package_path(version)
        timestamp = int(time.time()) if now is None else int(now)
        with self.db() as db:
            package = db.execute("SELECT sha256 FROM packages WHERE version=?", (version,)).fetchone()
        if not package or not path.is_file():
            raise DeliveryError("Published private package is missing.")
        token = secrets.token_urlsafe(32)
        entitlement_id = secrets.token_hex(16)
        support_until = add_months(timestamp, SUPPORT_MONTHS)
        refund_until = timestamp + REFUND_WINDOW_DAYS * 24 * 3600
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT 1 FROM entitlements WHERE session_id=?", (session_id,)).fetchone():
                db.rollback()
                raise DeliveryError("This test payment was already accepted.")
            db.execute(
                """INSERT INTO entitlements (
                    entitlement_id, session_id, email, version, purchased_at,
                    support_until, refund_until, state, token_hash, token_expires_at)
                   VALUES (?,?,?,?,?,?,?,'active',?,?)""",
                (
                    entitlement_id, session_id, email, version, timestamp,
                    support_until, refund_until,
                    hashlib.sha256(token.encode()).hexdigest(),
                    timestamp + TOKEN_TTL_SECONDS,
                ),
            )
            db.commit()
        return {
            "entitlement_id": entitlement_id,
            "token": token,
            "version": version,
            "support_until": support_until,
            "refund_until": refund_until,
            "access": VERSION_ACCESS,
            "commercial_sale": COMMERCIAL_SALE,
        }

    def download(self, token: str, *, now: int | None = None) -> bytes:
        if not isinstance(token, str) or not 35 <= len(token) <= 128:
            raise DeliveryError("Invalid delivery token.")
        timestamp = int(time.time()) if now is None else int(now)
        token_hash = hashlib.sha256(token.encode()).hexdigest()
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT * FROM entitlements WHERE token_hash=? AND state='active'",
                (token_hash,),
            ).fetchone()
            if (
                not row
                or row["token_expires_at"] <= timestamp
                or row["download_count"] >= TOKEN_DOWNLOAD_LIMIT
            ):
                db.rollback()
                raise DeliveryError("Delivery access expired or unavailable.")
            package = db.execute(
                "SELECT sha256, size_bytes FROM packages WHERE version=?",
                (row["version"],),
            ).fetchone()
            path = self._package_path(row["version"])
            data = path.read_bytes() if path.is_file() else b""
            digest = hashlib.sha256(data).hexdigest()
            if not package or len(data) != package["size_bytes"] or digest != package["sha256"]:
                db.rollback()
                raise DeliveryError("Package integrity check failed.")
            db.execute(
                "UPDATE entitlements SET download_count=download_count+1 WHERE entitlement_id=?",
                (row["entitlement_id"],),
            )
            db.commit()
        return data

    def recover(self, entitlement_id: str, verified_email: str, *, review_reference: str, now: int | None = None) -> dict:
        email = _email(verified_email)
        reference = _review_reference(review_reference)
        timestamp = int(time.time()) if now is None else int(now)
        token = secrets.token_urlsafe(32)
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            prior = db.execute(
                "SELECT entitlement_id, action FROM reviews WHERE reference=?", (reference,)
            ).fetchone()
            if prior:
                db.rollback()
                if prior["entitlement_id"] != entitlement_id or prior["action"] != "recover":
                    raise DeliveryError("Review reference already used.")
                return {"status": "already_reviewed"}
            row = db.execute(
                "SELECT * FROM entitlements WHERE entitlement_id=?", (entitlement_id,)
            ).fetchone()
            if not row or row["email"] != email or row["state"] != "active":
                db.rollback()
                raise DeliveryError("Entitlement is not recoverable.")
            db.execute(
                "INSERT INTO reviews VALUES (?,?,?,?)",
                (reference, entitlement_id, "recover", timestamp),
            )
            db.execute(
                """UPDATE entitlements SET token_hash=?, token_expires_at=?, download_count=0
                   WHERE entitlement_id=?""",
                (
                    hashlib.sha256(token.encode()).hexdigest(),
                    timestamp + TOKEN_TTL_SECONDS,
                    entitlement_id,
                ),
            )
            db.commit()
        return {"status": "recovered", "token": token, "version": row["version"]}

    def revoke(self, entitlement_id: str, *, reason: str, review_reference: str, now: int | None = None) -> str:
        if reason != VOLUNTARY_REFUND_REASON and reason not in LATER_REVOCATION_REASONS:
            raise DeliveryError("Invalid revocation reason.")
        reference = _review_reference(review_reference)
        timestamp = int(time.time()) if now is None else int(now)
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            prior = db.execute(
                "SELECT entitlement_id, action FROM reviews WHERE reference=?", (reference,)
            ).fetchone()
            if prior:
                db.rollback()
                if prior["entitlement_id"] != entitlement_id or prior["action"] != reason:
                    raise DeliveryError("Review reference already used.")
                return "already_reviewed"
            row = db.execute(
                "SELECT state, refund_until FROM entitlements WHERE entitlement_id=?",
                (entitlement_id,),
            ).fetchone()
            if not row:
                db.rollback()
                raise DeliveryError("Unknown entitlement.")
            if reason == VOLUNTARY_REFUND_REASON and timestamp > row["refund_until"]:
                db.rollback()
                raise DeliveryError("Voluntary refund window closed.")
            db.execute(
                "INSERT INTO reviews VALUES (?,?,?,?)",
                (reference, entitlement_id, reason, timestamp),
            )
            db.execute(
                "UPDATE entitlements SET state='revoked', token_hash=? WHERE entitlement_id=?",
                (hashlib.sha256(secrets.token_bytes(32)).hexdigest(), entitlement_id),
            )
            db.commit()
        return "revoked"

    def support_status(self, entitlement_id: str, *, now: int | None = None) -> str:
        timestamp = int(time.time()) if now is None else int(now)
        with self.db() as db:
            row = db.execute(
                "SELECT state, support_until FROM entitlements WHERE entitlement_id=?",
                (entitlement_id,),
            ).fetchone()
        if not row or row["state"] != "active":
            raise DeliveryError("Unknown entitlement.")
        if timestamp <= row["support_until"]:
            return "updates_included"
        return "purchased_version_only"

    def backup(self, dest: Path) -> dict:
        target = Path(dest).resolve()
        if target.is_relative_to(self.private.resolve()):
            raise DeliveryError("Backup must stay outside the private package store.")
        if self.public.exists() and target.is_relative_to(self.public.resolve()):
            raise DeliveryError("Backup must stay outside the public website.")
        target.parent.mkdir(parents=True, exist_ok=True)
        source = sqlite3.connect(str(self.db_path))
        copy = sqlite3.connect(str(target))
        try:
            source.backup(copy)
        finally:
            copy.close()
            source.close()
        with self.db() as db:
            entitlements = db.execute("SELECT COUNT(*) FROM entitlements").fetchone()[0]
            packages = db.execute("SELECT COUNT(*) FROM packages").fetchone()[0]
        return {"bytes": target.stat().st_size, "entitlements": entitlements, "packages": packages}

    def restore(self, backup: Path) -> dict:
        source = Path(backup).resolve()
        if not source.is_file() or source.read_bytes()[:15] != b"SQLite format 3":
            raise DeliveryError("Backup is not a staging entitlement database.")
        if source.is_relative_to(self.private.resolve()):
            raise DeliveryError("Backup must stay outside the private package store.")
        temporary = self.db_path.with_suffix(".sqlite3.restore")
        shutil.copyfile(source, temporary)
        temporary.replace(self.db_path)
        return self.verify_packages()

    def verify_packages(self) -> dict:
        mismatched = []
        ok = 0
        with self.db() as db:
            rows = db.execute("SELECT version, sha256, size_bytes FROM packages").fetchall()
        for row in rows:
            path = self._package_path(row["version"])
            if not path.is_file():
                mismatched.append(row["version"])
                continue
            data = path.read_bytes()
            if len(data) != row["size_bytes"] or hashlib.sha256(data).hexdigest() != row["sha256"]:
                mismatched.append(row["version"])
            else:
                ok += 1
        return {"ok": ok, "mismatched": mismatched}
