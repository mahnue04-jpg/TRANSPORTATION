"""Twilio signature check for the receptionist fallback path.

The algorithm matches the Growth Agent validator. This copy does not import
the Nova package, so a cold process can reject or answer a webhook before
that package has loaded.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import time
from datetime import datetime, timezone
from typing import Any, Mapping
from urllib.parse import urlsplit, urlunsplit

SIGNATURE_SKEW_SECONDS = 300
_TIMESTAMP_KEYS = ("Timestamp", "MessageDate", "DateCreated", "date_created", "timestamp")


class ReceptionistSignatureError(Exception):
    def __init__(self, http_status: int) -> None:
        self.http_status = http_status
        super().__init__(f"signature status {http_status}")


def compute_twilio_signature(*, url: str, params: Mapping[str, Any], auth_token: str) -> str:
    pieces = [str(url)]
    for key in sorted(params.keys()):
        pieces.append(str(key))
        val = params[key]
        if val is None:
            pieces.append("")
        elif isinstance(val, (list, tuple)):
            pieces.append("".join(str(v) for v in val))
        else:
            pieces.append(str(val))
    payload = "".join(pieces).encode("utf-8")
    digest = hmac.new(auth_token.encode("utf-8"), payload, hashlib.sha1).digest()
    return base64.b64encode(digest).decode("ascii")


def _parse_twilio_timestamp(value: Any) -> float | None:
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        ts = float(value)
        if ts > 1e12:
            ts /= 1000.0
        return ts
    text = str(value).strip()
    if text.isdigit():
        ts = float(text)
        if ts > 1e12:
            ts /= 1000.0
        return ts
    try:
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        parsed = datetime.fromisoformat(text)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.timestamp()
    except ValueError:
        return None


def public_request_url(*, request_url: str, headers: Mapping[str, str] | None = None) -> str:
    hdrs = {str(k).lower(): str(v) for k, v in dict(headers or {}).items()}
    parts = urlsplit(str(request_url))
    base = str(os.getenv("AMICOR_PUBLIC_URL") or "").strip().rstrip("/")
    if base:
        base_parts = urlsplit(base if "://" in base else f"https://{base}")
        return urlunsplit(
            (
                base_parts.scheme or "https",
                base_parts.netloc or parts.netloc,
                parts.path,
                parts.query,
                "",
            )
        )
    scheme = hdrs.get("x-forwarded-proto") or parts.scheme or "https"
    if "," in scheme:
        scheme = scheme.split(",", 1)[0].strip()
    host = hdrs.get("x-forwarded-host") or hdrs.get("host") or parts.netloc
    if "," in host:
        host = host.split(",", 1)[0].strip()
    return urlunsplit((scheme, host, parts.path, parts.query, ""))


def validate_receptionist_signature(
    *,
    url: str,
    params: Mapping[str, Any],
    signature_header: str | None,
    auth_token: str | None,
) -> None:
    token = (auth_token or "").strip()
    if not token:
        raise ReceptionistSignatureError(503)
    if not signature_header:
        raise ReceptionistSignatureError(401)
    for key in _TIMESTAMP_KEYS:
        if key not in params:
            continue
        parsed = _parse_twilio_timestamp(params[key])
        if parsed is None:
            continue
        if abs(time.time() - parsed) > SIGNATURE_SKEW_SECONDS:
            raise ReceptionistSignatureError(403)
        break
    expected = compute_twilio_signature(url=url, params=params, auth_token=token)
    if not hmac.compare_digest(expected, str(signature_header).strip()):
        raise ReceptionistSignatureError(403)
