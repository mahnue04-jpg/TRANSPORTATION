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
from datetime import datetime, timezone
from urllib.error import HTTPError
from urllib.parse import quote, urlparse
from urllib.request import Request, urlopen

from staging_delivery import (
    COMMERCIAL_SALE,
    LATER_REVOCATION_REASONS,
    RESERVED_BUCKETS,
    VOLUNTARY_REFUND_REASON,
    DeliveryError,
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
