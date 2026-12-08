"""Staging runtime for the private software-delivery bucket and D1 database.

Credentials come from the process environment. This module does not import
Nova Operations storage and refuses the three existing AMICOR buckets.
Commercial sale stays blocked.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
from datetime import datetime, timezone
from urllib.error import HTTPError
from urllib.parse import quote, urlparse
from urllib.request import Request, urlopen

from staging_delivery import (
    COMMERCIAL_SALE,
    LATER_REVOCATION_REASONS,
    REFUND_WINDOW_DAYS,
    RESERVED_BUCKETS,
    SUPPORT_MONTHS,
    VOLUNTARY_REFUND_REASON,
    DeliveryError,
    add_months,
    reject_remote_bucket,
)

ENV_ACCESS_KEY_ID = "SOFTWARE_DELIVERY_R2_ACCESS_KEY_ID"
ENV_SECRET_ACCESS_KEY = "SOFTWARE_DELIVERY_R2_SECRET_ACCESS_KEY"
ENV_ENDPOINT = "SOFTWARE_DELIVERY_R2_ENDPOINT"
ENV_BUCKET = "SOFTWARE_DELIVERY_R2_BUCKET"
ENV_D1_ACCOUNT_ID = "SOFTWARE_DELIVERY_D1_ACCOUNT_ID"
ENV_D1_DATABASE_ID = "SOFTWARE_DELIVERY_D1_DATABASE_ID"
ENV_D1_API_TOKEN = "SOFTWARE_DELIVERY_D1_API_TOKEN"

ALLOWED_BUCKET = "amicor-software-delivery"
DEFAULT_ENDPOINT = "https://57e1b0605e486e74e990e23fbf815276.r2.cloudflarestorage.com"
DEFAULT_ACCOUNT_ID = "57e1b0605e486e74e990e23fbf815276"
DEFAULT_DATABASE_ID = "eafd86a8-3200-4b7d-b740-a0af4217c24e"
EMPTY_PAYLOAD_HASH = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"

PACKAGE_OBJECTS = {
    "voiceledger_pro": {
        "key": "voiceledger-pro/1.7.0-rc.1.zip",
        "sha256": "d3514bf1d87a42b1739e940723e7cb419857cf314703d82d8f8ed3835cb1809a",
        "size_bytes": 61347,
    },
    "cfss_budget_copilot": {
        "key": "cfss-budget-copilot/1.4.0-rc.1.zip",
        "sha256": "c18647cf3ffc8647d583110c23db6a1da6ddb8ee93b370a6a7b4378338fa8e93",
        "size_bytes": 48742,
    },
}


def runtime_boundary() -> dict:
    return {
        "commercial_sale": COMMERCIAL_SALE,
        "allowed_bucket": ALLOWED_BUCKET,
        "reserved_buckets": sorted(RESERVED_BUCKETS),
        "endpoint_required": True,
        "d1_uses_r2_secret": False,
        "environment": [
            ENV_ACCESS_KEY_ID,
            ENV_SECRET_ACCESS_KEY,
            ENV_ENDPOINT,
            ENV_BUCKET,
            ENV_D1_ACCOUNT_ID,
            ENV_D1_DATABASE_ID,
            ENV_D1_API_TOKEN,
        ],
    }


def _required(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise DeliveryError(f"Missing {name}.")
    return value


def _endpoint() -> str:
    value = os.environ.get(ENV_ENDPOINT, DEFAULT_ENDPOINT).strip().rstrip("/")
    parsed = urlparse(value)
    if parsed.scheme != "https" or not parsed.netloc.endswith(".r2.cloudflarestorage.com"):
        raise DeliveryError("Software delivery endpoint must be the account R2 endpoint.")
    return f"https://{parsed.netloc}"


def _bucket() -> str:
    name = os.environ.get(ENV_BUCKET, ALLOWED_BUCKET).strip()
    reject_remote_bucket(name)
    if name != ALLOWED_BUCKET:
        raise DeliveryError("Software delivery is limited to amicor-software-delivery.")
    return name


def _sign(method: str, url: str, payload: bytes = b"") -> dict[str, str]:
    access_key = _required(ENV_ACCESS_KEY_ID)
    secret = _required(ENV_SECRET_ACCESS_KEY)
    now = datetime.now(timezone.utc)
    amz_date = now.strftime("%Y%m%dT%H%M%SZ")
    datestamp = now.strftime("%Y%m%d")
    parsed = urlparse(url)
    canonical_uri = quote(parsed.path or "/", safe="/")
    canonical_query = parsed.query
    payload_hash = hashlib.sha256(payload).hexdigest()
    headers = {
        "host": parsed.netloc,
        "x-amz-content-sha256": payload_hash,
        "x-amz-date": amz_date,
    }
    signed = sorted(headers)
    canonical_headers = "".join(f"{name}:{headers[name]}\n" for name in signed)
    canonical_request = "\n".join((
        method,
        canonical_uri,
        canonical_query,
        canonical_headers,
        ";".join(signed),
        payload_hash,
    ))
    scope = f"{datestamp}/auto/s3/aws4_request"
    string_to_sign = "\n".join((
        "AWS4-HMAC-SHA256",
        amz_date,
        scope,
        hashlib.sha256(canonical_request.encode()).hexdigest(),
    ))

    def derive(key: bytes, message: str) -> bytes:
        return hmac.new(key, message.encode(), hashlib.sha256).digest()

    signing_key = derive(derive(derive(derive(("AWS4" + secret).encode(), datestamp), "auto"), "s3"), "aws4_request")
    signature = hmac.new(signing_key, string_to_sign.encode(), hashlib.sha256).hexdigest()
    headers["Authorization"] = (
        f"AWS4-HMAC-SHA256 Credential={access_key}/{scope}, "
        f"SignedHeaders={';'.join(signed)}, Signature={signature}"
    )
    return headers


def _request(method: str, url: str) -> tuple[int, bytes, str]:
    headers = _sign(method, url)
    request = Request(url, headers=headers, method=method)
    try:
        with urlopen(request, timeout=30) as response:
            body = b"" if method == "HEAD" else response.read()
            return response.status, body, ""
    except HTTPError as exc:
        body = exc.read()
        code = ""
        text = body.decode("utf-8", errors="replace")
        start = text.find("<Code>")
        end = text.find("</Code>")
        if start >= 0 and end > start:
            code = text[start + 6:end]
        return exc.code, body if method != "HEAD" else b"", code


def object_url(key: str) -> str:
    cleaned = key.strip().lstrip("/")
    if not cleaned or ".." in cleaned.split("/"):
        raise DeliveryError("Invalid package key.")
    return f"{_endpoint()}/{_bucket()}/{quote(cleaned, safe='/')}"


def get_private_object(key: str) -> bytes:
    status, body, code = _request("GET", object_url(key))
    if status != 200:
        raise DeliveryError(f"Private package read failed ({status} {code}).")
    return body


def head_allowed_bucket() -> int:
    status, _body, code = _request("HEAD", f"{_endpoint()}/{_bucket()}")
    if status != 200:
        raise DeliveryError(f"Allowed bucket check failed ({status} {code}).")
    return status


def probe_reserved_bucket(name: str) -> tuple[int, str]:
    """HEAD a bucket the software credential must not be able to use.

    Only the three existing AMICOR buckets are accepted, and the request is
    HEAD so a successful response would not be printed as object keys.
    """
    if name not in RESERVED_BUCKETS:
        raise DeliveryError("Isolation probe is limited to the three existing AMICOR buckets.")
    status, _body, code = _request("HEAD", f"{_endpoint()}/{quote(name, safe='')}")
    return status, code


def d1_query(sql: str, params: list | None = None) -> dict:
    token = _required(ENV_D1_API_TOKEN)
    account = os.environ.get(ENV_D1_ACCOUNT_ID, DEFAULT_ACCOUNT_ID).strip()
    database = os.environ.get(ENV_D1_DATABASE_ID, DEFAULT_DATABASE_ID).strip()
    if account != DEFAULT_ACCOUNT_ID or database != DEFAULT_DATABASE_ID:
        raise DeliveryError("Software delivery D1 target is fixed to amicor-software-entitlements.")
    url = f"https://api.cloudflare.com/client/v4/accounts/{account}/d1/database/{database}/query"
    payload = json.dumps({"sql": sql, "params": params or []}).encode()
    request = Request(
        url,
        data=payload,
        method="POST",
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
    )
    try:
        with urlopen(request, timeout=30) as response:
            raw = response.read()
            status = response.status
    except HTTPError as exc:
        raise DeliveryError(f"D1 query failed ({exc.code}).") from None
    parsed = json.loads(raw.decode())
    if status != 200 or not parsed.get("success"):
        raise DeliveryError(f"D1 query failed ({status}).")
    return parsed


def authorize_download(row: dict | None, token: str, package_sha256: str, expected_sha256: str) -> str:
    if COMMERCIAL_SALE != "BLOCKED":
        raise DeliveryError("Commercial sale must stay blocked.")
    digest = hashlib.sha256(token.encode()).hexdigest()
    if (
        not row
        or row.get("state") != "active"
        or row.get("token_hash") != digest
        or package_sha256 != expected_sha256
    ):
        raise DeliveryError("Delivery access expired or unavailable.")
    return "authorized"


def revocation_effect(reason: str, *, now: int, refund_until: int) -> str:
    if reason != VOLUNTARY_REFUND_REASON and reason not in LATER_REVOCATION_REASONS:
        raise DeliveryError("Invalid revocation reason.")
    if reason == VOLUNTARY_REFUND_REASON and now > refund_until:
        raise DeliveryError("Voluntary refund window closed.")
    return "revoked"


CLOUD_ENV = (
    ENV_ACCESS_KEY_ID,
    ENV_SECRET_ACCESS_KEY,
    ENV_ENDPOINT,
    ENV_BUCKET,
    ENV_D1_ACCOUNT_ID,
    ENV_D1_DATABASE_ID,
    ENV_D1_API_TOKEN,
)


def cloud_delivery_status() -> str:
    present = [name for name in CLOUD_ENV if os.environ.get(name, "").strip()]
    if not present:
        return "unavailable"
    if len(present) != len(CLOUD_ENV):
        return "incomplete"
    try:
        require_cloud_credentials()
    except DeliveryError:
        return "incomplete"
    return "ready"


def require_cloud_credentials() -> None:
    missing = [name for name in CLOUD_ENV if not os.environ.get(name, "").strip()]
    if missing:
        raise DeliveryError("Missing software-delivery credentials.")
    endpoint = _endpoint()
    bucket = _bucket()
    account = os.environ[ENV_D1_ACCOUNT_ID].strip()
    database = os.environ[ENV_D1_DATABASE_ID].strip()
    token = os.environ[ENV_D1_API_TOKEN].strip()
    secret = os.environ[ENV_SECRET_ACCESS_KEY].strip()
    if account != DEFAULT_ACCOUNT_ID or database != DEFAULT_DATABASE_ID:
        raise DeliveryError("Software delivery D1 target is fixed to amicor-software-entitlements.")
    if endpoint != DEFAULT_ENDPOINT or bucket != ALLOWED_BUCKET:
        raise DeliveryError("Software delivery is limited to amicor-software-delivery.")
    if token == secret or token.lower().startswith("sk") or "whsec" in token.lower() or len(token) < 20:
        raise DeliveryError("D1 API token must be a separate software-delivery token.")


def _d1_rows(parsed: dict) -> list:
    result = parsed.get("result") if isinstance(parsed, dict) else None
    if not isinstance(result, list) or not result:
        return []
    first = result[0]
    if isinstance(first, dict) and isinstance(first.get("results"), list):
        return first["results"]
    return []


def _package_version(key: str) -> str:
    name = key.rsplit("/", 1)[-1]
    if not name.endswith(".zip") or len(name) <= 4:
        raise DeliveryError("Invalid package key.")
    return name[:-4]


class HostedDelivery:
    """Private R2 package reads and D1 entitlement records for one product."""

    def __init__(self, sku: str, *, query=None, fetch_object=None):
        if sku not in PACKAGE_OBJECTS:
            raise DeliveryError("Unknown software package.")
        if COMMERCIAL_SALE != "BLOCKED":
            raise DeliveryError("Commercial sale must stay blocked.")
        require_cloud_credentials()
        self.sku = sku
        self.package = PACKAGE_OBJECTS[sku]
        self._query = query or d1_query
        self._fetch = fetch_object or get_private_object

    def _rows(self, sql: str, params: list) -> list:
        return _d1_rows(self._query(sql, params))

    def persist(self, *, session_id: str, email: str, token: str, now: int) -> dict:
        require_cloud_credentials()
        if not isinstance(session_id, str) or not session_id.startswith("cs_test_"):
            raise DeliveryError("Staging delivery requires a test checkout session.")
        cleaned = str(email or "").strip().lower()
        if len(cleaned) > 254 or "@" not in cleaned:
            raise DeliveryError("A valid customer email is required.")
        if not isinstance(token, str) or not 35 <= len(token) <= 128:
            raise DeliveryError("Invalid delivery token.")
        existing = self._rows(
            "SELECT entitlement_id, sku, state, token_hash FROM entitlements WHERE session_id = ?",
            [session_id],
        )
        if existing:
            # Fail closed for a second distinct payment; callers may resume via
            # active_entitlement() when SQLite lagged behind a prior D1 write.
            raise DeliveryError("This test payment was already accepted.")
        entitlement_id = secrets.token_hex(16)
        purchased_at = int(now)
        record = {
            "entitlement_id": entitlement_id,
            "sku": self.sku,
            "session_id": session_id,
            "email": cleaned,
            "version": _package_version(self.package["key"]),
            "purchased_at": purchased_at,
            "support_until": add_months(purchased_at, SUPPORT_MONTHS),
            "refund_until": purchased_at + REFUND_WINDOW_DAYS * 24 * 3600,
            "state": "active",
            "token_hash": hashlib.sha256(token.encode()).hexdigest(),
        }
        self._query(
            """INSERT INTO entitlements (
                entitlement_id, sku, session_id, email, version, purchased_at,
                support_until, refund_until, state, token_hash)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            [record[name] for name in (
                "entitlement_id", "sku", "session_id", "email", "version", "purchased_at",
                "support_until", "refund_until", "state", "token_hash",
            )],
        )
        stored = self._rows(
            """SELECT entitlement_id, sku, session_id, state, token_hash, refund_until
               FROM entitlements WHERE session_id = ? AND sku = ?""",
            [session_id, self.sku],
        )
        if (
            len(stored) != 1
            or stored[0].get("state") != "active"
            or stored[0].get("sku") != self.sku
            or stored[0].get("token_hash") != record["token_hash"]
        ):
            raise DeliveryError("Entitlement was not persisted.")
        self._record_event(
            event_type="entitlement_persisted",
            session_id=session_id,
            entitlement_id=entitlement_id,
            detail=f"version={record['version']}",
            now=purchased_at,
        )
        return {
            "entitlement_id": entitlement_id,
            "sku": self.sku,
            "version": record["version"],
            "refund_until": record["refund_until"],
            "commercial_sale": COMMERCIAL_SALE,
        }

    def deliver(self, token: str) -> bytes:
        require_cloud_credentials()
        if not isinstance(token, str) or not 35 <= len(token) <= 128:
            raise DeliveryError("Delivery access expired or unavailable.")
        digest = hashlib.sha256(token.encode()).hexdigest()
        rows = self._rows(
            """SELECT sku, state, token_hash
               FROM entitlements WHERE token_hash = ? AND sku = ?""",
            [digest, self.sku],
        )
        row = rows[0] if len(rows) == 1 else None
        authorize_download(row, token, self.package["sha256"], self.package["sha256"])
        if not row or row.get("sku") != self.sku:
            raise DeliveryError("Delivery access expired or unavailable.")
        return self.fetch_verified_package()

    def fetch_verified_package(self) -> bytes:
        """Read the private package after commerce has authorized the request."""
        body = self._fetch(self.package["key"])
        if hashlib.sha256(body).hexdigest() != self.package["sha256"] or len(body) != self.package["size_bytes"]:
            raise DeliveryError("Package integrity check failed.")
        self._record_event(
            event_type="package_delivered",
            session_id=None,
            entitlement_id=None,
            detail=f"bytes={len(body)};sha256={self.package['sha256'][:12]}",
            now=int(datetime.now(timezone.utc).timestamp()),
        )
        return body

    def active_entitlement(self, session_id: str) -> dict | None:
        """Return the active D1 entitlement for this SKU/session, if any."""
        require_cloud_credentials()
        rows = self._rows(
            """SELECT entitlement_id, sku, session_id, state, token_hash, refund_until
               FROM entitlements WHERE session_id = ? AND sku = ?""",
            [session_id, self.sku],
        )
        if len(rows) != 1:
            return None
        row = rows[0]
        if row.get("sku") != self.sku or row.get("state") != "active":
            return None
        return row

    def rotate_token(self, session_id: str, token: str, *, now: int) -> dict:
        """Rotate D1 token_hash for an active entitlement after private review."""
        require_cloud_credentials()
        if not isinstance(token, str) or not 35 <= len(token) <= 128:
            raise DeliveryError("Invalid delivery token.")
        rows = self._rows(
            """SELECT entitlement_id, sku, state FROM entitlements
               WHERE session_id = ? AND sku = ?""",
            [session_id, self.sku],
        )
        if len(rows) != 1 or rows[0].get("sku") != self.sku:
            raise DeliveryError("Unknown entitlement.")
        if rows[0].get("state") != "active":
            raise DeliveryError("Entitlement is not recoverable.")
        digest = hashlib.sha256(token.encode()).hexdigest()
        self._query(
            "UPDATE entitlements SET token_hash = ? WHERE session_id = ? AND sku = ?",
            [digest, session_id, self.sku],
        )
        stored = self._rows(
            "SELECT token_hash, state FROM entitlements WHERE session_id = ? AND sku = ?",
            [session_id, self.sku],
        )
        if (
            len(stored) != 1
            or stored[0].get("state") != "active"
            or stored[0].get("token_hash") != digest
        ):
            raise DeliveryError("Token rotation was not persisted.")
        entitlement_id = str(rows[0].get("entitlement_id") or "")
        self._record_event(
            event_type="token_rotated",
            session_id=session_id,
            entitlement_id=entitlement_id,
            detail="operator_recovery",
            now=int(now),
        )
        return {"entitlement_id": entitlement_id, "sku": self.sku, "state": "active"}

    def revoke(self, session_id: str, reason: str, now: int) -> str:
        require_cloud_credentials()
        rows = self._rows(
            """SELECT sku, state, refund_until, entitlement_id
               FROM entitlements WHERE session_id = ? AND sku = ?""",
            [session_id, self.sku],
        )
        if len(rows) != 1 or rows[0].get("sku") != self.sku:
            raise DeliveryError("Unknown entitlement.")
        effect = revocation_effect(reason, now=int(now), refund_until=int(rows[0]["refund_until"]))
        # Clear token_hash so revoked rows cannot be downloaded even if state is mis-read.
        cleared = hashlib.sha256(f"revoked:{session_id}:{now}".encode()).hexdigest()
        self._query(
            "UPDATE entitlements SET state = ?, token_hash = ? WHERE session_id = ? AND sku = ?",
            [effect, cleared, session_id, self.sku],
        )
        stored = self._rows(
            "SELECT sku, state FROM entitlements WHERE session_id = ? AND sku = ?",
            [session_id, self.sku],
        )
        if len(stored) != 1 or stored[0].get("state") != effect:
            raise DeliveryError("Entitlement revocation was not persisted.")
        self._record_event(
            event_type="entitlement_revoked",
            session_id=session_id,
            entitlement_id=str(rows[0].get("entitlement_id") or ""),
            detail=f"reason={reason}",
            now=int(now),
        )
        return effect

    def _record_event(
        self,
        *,
        event_type: str,
        session_id: str | None,
        entitlement_id: str | None,
        detail: str,
        now: int,
    ) -> None:
        """Best-effort durable audit. Never stores tokens or secrets."""
        event_id = secrets.token_hex(16)
        safe_detail = detail[:200]
        try:
            self._query(
                """INSERT INTO delivery_events (
                    event_id, sku, session_id, entitlement_id, event_type, detail, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                [
                    event_id,
                    self.sku,
                    session_id,
                    entitlement_id,
                    event_type,
                    safe_detail,
                    int(now),
                ],
            )
        except Exception:
            # Audit failure must not unlock delivery or hide the primary result.
            return
