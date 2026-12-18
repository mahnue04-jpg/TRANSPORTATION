"""Fail-closed transmission guard. No IRS, Minnesota, or partner send path exists."""

from __future__ import annotations

from typing import Any

from app.core.tax_ai.errors import TransmissionRefused

REFUSAL = {
    "transmitted": False,
    "accepted": False,
    "destination": None,
    "irs": False,
    "minnesota": False,
    "efile_partner": False,
    "reason": "Tax AI foundation refuses all return transmission. No filing endpoint may send data to IRS, Minnesota, or an e-file partner.",
    "irs_certified": False,
    "minnesota_certified": False,
    "filing_ready": False,
    "amicor_authorized_efile_provider": False,
}


def refuse_transmission(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    result = dict(REFUSAL)
    result["payload_received"] = bool(payload)
    result["payload_forwarded"] = False
    return result


def transmit_return(*_args: Any, **_kwargs: Any) -> None:
    raise TransmissionRefused(REFUSAL["reason"])
