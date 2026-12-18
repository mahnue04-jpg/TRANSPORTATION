"""Synthetic-only taxpayer identifier rules.

This foundation never collects real SSNs, ITINs, EINs, names, or addresses.
"""

from __future__ import annotations

import re
from typing import Any

from app.core.tax_ai.errors import IdentifierRejected

SYNTHETIC_TAXPAYER_ID_RE = re.compile(r"^SYN-TAXPAYER-\d{3}$")
SYNTHETIC_SSN_RE = re.compile(r"^000-00-\d{4}$")
SYNTHETIC_ITIN_RE = re.compile(r"^SYN-ITIN-\d{3}$")
SYNTHETIC_EIN_RE = re.compile(r"^SYN-EIN-\d{3}$")
REAL_SSN_RE = re.compile(r"^(?!000)\d{3}-\d{2}-\d{4}$")
REAL_ITIN_RE = re.compile(r"^9\d{2}-\d{2}-\d{4}$")
REAL_EIN_RE = re.compile(r"^\d{2}-\d{7}$")

REDACTED = "[TIN_REDACTED]"


def is_synthetic_taxpayer_id(value: str) -> bool:
    return bool(SYNTHETIC_TAXPAYER_ID_RE.match(str(value or "").strip()))


def is_synthetic_ssn(value: str) -> bool:
    return bool(SYNTHETIC_SSN_RE.match(str(value or "").strip()))


def looks_like_real_ssn(value: str) -> bool:
    text = str(value or "").strip()
    if is_synthetic_ssn(text):
        return False
    return bool(REAL_SSN_RE.match(text) or REAL_ITIN_RE.match(text))


def redact_tins(text: str) -> str:
    redacted = re.sub(r"\b\d{3}-\d{2}-\d{4}\b", REDACTED, str(text or ""))
    redacted = re.sub(r"\b\d{2}-\d{7}\b", REDACTED, redacted)
    return redacted


def require_synthetic_identifier(kind: str, value: str) -> str:
    text = str(value or "").strip()
    kind_key = str(kind or "").strip().lower()
    if kind_key in {"taxpayer_id", "id"}:
        if not is_synthetic_taxpayer_id(text):
            raise IdentifierRejected("Taxpayer id must be a synthetic value such as SYN-TAXPAYER-001")
        return text
    if kind_key == "ssn":
        if looks_like_real_ssn(text) or not is_synthetic_ssn(text):
            raise IdentifierRejected("Real-looking SSN/ITIN collection is refused; use 000-00-0001 style synthetic values")
        return text
    if kind_key == "itin":
        if not SYNTHETIC_ITIN_RE.match(text):
            raise IdentifierRejected("Real ITIN collection is refused; use SYN-ITIN-001 style values")
        return text
    if kind_key == "ein":
        if REAL_EIN_RE.match(text) or not SYNTHETIC_EIN_RE.match(text):
            raise IdentifierRejected("Real EIN collection is refused; use SYN-EIN-001 style values")
        return text
    raise IdentifierRejected(f"Unsupported identifier kind: {kind}")


def validate_synthetic_taxpayer(record: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(record, dict):
        raise IdentifierRejected("Taxpayer fixture must be an object")
    taxpayer_id = require_synthetic_identifier("taxpayer_id", str(record.get("taxpayer_id") or ""))
    ssn = require_synthetic_identifier("ssn", str(record.get("ssn") or ""))
    display_name = str(record.get("display_name") or "").strip()
    if not display_name.startswith("Synthetic "):
        raise IdentifierRejected("Display names must be labeled Synthetic; real names are refused")
    address = str(record.get("address") or "").strip()
    if "SYNTHETIC" not in address.upper() and "EXAMPLE" not in address.upper():
        raise IdentifierRejected("Addresses must be labeled SYNTHETIC or EXAMPLE")
    if record.get("real_person") is True:
        raise IdentifierRejected("Real-person taxpayer records are refused")
    return {
        "taxpayer_id": taxpayer_id,
        "ssn": ssn,
        "display_name": display_name,
        "address": address,
        "synthetic": True,
        "real_person": False,
    }
