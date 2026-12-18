"""Compare electronic-filing paths. Foundation phase does not transmit returns."""

from __future__ import annotations

from typing import Any

PATHS: tuple[dict[str, Any], ...] = (
    {
        "id": "software_developer_only",
        "title": "AMICOR as Software Developer only",
        "transmits_in_this_phase": False,
        "irs_roles": ["Software Developer"],
        "summary": (
            "Build calculation, form, and MeF-formatting capability later. Do not transmit. "
            "A Software Developer ETIN remains in Test. Production transmission still requires a Transmitter."
        ),
        "advantages": [
            "Matches a no-transmission foundation phase.",
            "Pub 4163 allows suitability skip only if software development is the sole provider role.",
            "Keeps AMICOR from sending returns to IRS or Minnesota.",
        ],
        "constraints": [
            "Cannot legally transmit production returns without Transmitter registration or a partner transmitter.",
            "ATS is still required before any later Software Developer acceptance.",
            "Minnesota TY2026 LOI window closed October 30, 2026.",
        ],
    },
    {
        "id": "amicor_as_transmitter",
        "title": "AMICOR as Transmitter",
        "transmits_in_this_phase": False,
        "irs_roles": ["Software Developer", "Transmitter"],
        "summary": (
            "Direct MeF transmission requires Transmitter registration, production ETIN, communications testing, "
            "and, for A2A, System ID plus possible Strong Authentication certificates."
        ),
        "advantages": [
            "Would eventually allow AMICOR to send data directly to IRS.",
        ],
        "constraints": [
            "Adds suitability checks because Transmitter is an additional provider function.",
            "Requires communications testing and production operations AMICOR does not have.",
            "Unauthorized in this foundation phase; no returns may be transmitted.",
        ],
    },
    {
        "id": "partner_authorized_transmitter_or_ero",
        "title": "Partner with an authorized transmitter or ERO",
        "transmits_in_this_phase": False,
        "irs_roles": ["Software Developer later", "third-party Transmitter or ERO"],
        "summary": (
            "AMICOR could later prepare software while an already-authorized transmitter or ERO originates or sends returns. "
            "Pub 3112 states EROs may contract with an accepted third-party transmitter."
        ),
        "advantages": [
            "Avoids AMICOR becoming a Transmitter in the near term.",
            "Uses an existing authorized provider for any future live filing.",
        ],
        "constraints": [
            "Partner fees and contracts are additional spend and are not authorized now.",
            "Minnesota certification still applies to software that prepares Minnesota forms.",
            "No partner outreach is authorized in this phase.",
        ],
    },
)


def compare_filing_paths() -> dict[str, Any]:
    return {
        "phase": "foundation",
        "transmission_authorized": False,
        "returns_transmitted": 0,
        "paths": [dict(item) for item in PATHS],
        "recommendation": recommended_foundation_path(),
    }


def recommended_foundation_path() -> dict[str, Any]:
    return {
        "id": "software_developer_research_only_no_transmission",
        "recommended_near_term_role": "none_until_owner_authorization",
        "later_target_if_authorized": "software_developer_only",
        "do_not_become_transmitter_now": True,
        "partner_outreach_authorized": False,
        "reason": (
            "This foundation phase must not transmit returns. The least operationally risky later path is "
            "Software Developer only, with any live filing deferred to an already-authorized transmitter or ERO "
            "after IRS/Minnesota requirements, ATS, and owner approval. AMICOR is not an authorized e-file provider."
        ),
        "irs_certified": False,
        "minnesota_certified": False,
        "filing_ready": False,
    }
