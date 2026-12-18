"""Cited IRS and Minnesota software-certification findings."""

from __future__ import annotations

from typing import Any

RESEARCH_FINDINGS: dict[str, Any] = {
    "as_of": "2026-12-18",
    "certification_claimed": False,
    "filing_ready_claimed": False,
    "amicor_authorized_efile_provider_claimed": False,
    "loi_or_efile_application_submitted": False,
    "irs": [
        {
            "source": "IRS Publication 3112 (Rev. 11-2026), IRS e-File Application and Participation",
            "url": "https://www.irs.gov/pub/irs-pdf/p3112.pdf",
            "findings": [
                "Authorized IRS e-file Provider roles include ERO, Intermediate Service Provider, Transmitter, Software Developer, and Online Provider.",
                "A Software Developer develops software that formats electronic return information according to IRS e-file specifications and/or transmits electronic return information directly to the IRS.",
                "Software Developers must pass acceptance or assurance testing.",
                "A Transmitter sends electronic return data directly to the IRS and must have software and computers that interface with the IRS.",
                "EROs may transmit themselves or contract with an accepted third-party transmitter.",
                "Online Provider is a secondary role and requires another provider option such as Software Developer, Transmitter, or Intermediate Service Provider.",
            ],
        },
        {
            "source": "IRS Publication 4163 (Rev. 12-2025), MeF Information for Authorized IRS e-file Providers for Business Returns, Processing Year 2026",
            "url": "https://www.irs.gov/pub/irs-pdf/p4163.pdf",
            "findings": [
                "Software Developers must pass the Assurance Testing System (ATS).",
                "If software development is the only IRS e-file role, principals and responsible officials need not pass a suitability check; if the Software Developer also performs other provider functions, suitability applies.",
            ],
        },
        {
            "source": "IRS Publication 4164 (Rev. 12-2025), MeF Guide for Software Developers and Transmitters, Processing Year 2026",
            "url": "https://www.irs.gov/pub/irs-pdf/p4164.pdf",
            "findings": [
                "Publication 4164 is the Processing Year 2026 MeF guide for Software Developers and Transmitters.",
            ],
        },
        {
            "source": "IRS Publication 1436 (Rev. 10-2026), ATS Guidelines for MeF Individual Tax Returns for Tax Year 2026",
            "url": "https://www.irs.gov/pub/irs-pdf/p1436.pdf",
            "findings": [
                "Software Developer ETIN stays in Test status and is not moved to Production.",
                "A Software Identification Number is required per product and tax year.",
                "Application-to-Application (A2A) requires System ID registration.",
                "ATS for Tax Year 2026 opened October 13, 2026.",
            ],
        },
        {
            "source": "IRS Publication 5078 (Rev. 12-2025), ATS Guidelines for MeF Business Submissions, Processing Year 2026",
            "url": "https://www.irs.gov/pub/irs-pdf/p5078.pdf",
            "findings": [
                "Each Software Developer must pass testing for each form type and tax year supported.",
                "If a Software Developer intends to transmit production submissions, they must register as both Software Developer and Transmitter.",
            ],
        },
        {
            "source": "IRS MeF user guides and publications index",
            "url": "https://www.irs.gov/e-file-providers/modernized-e-file-mef-user-guides-and-publications",
            "findings": [
                "Official index lists Publications 3112, 4163, 4164, 1436, and 5078 for MeF providers.",
            ],
        },
    ],
    "minnesota": [
        {
            "source": "Minnesota Department of Revenue, Software Providers (updated July 15, 2026)",
            "url": "https://www.revenue.state.mn.us/software-providers",
            "findings": [
                "Minnesota must certify software used to prepare Minnesota tax forms before transmitting electronic or substitute forms.",
                "Tax year 2026 Letter of Intent was due no later than October 30, 2026; late submissions are not accepted.",
                "As of December 18, 2026, the TY2026 LOI window has closed. The next cycle is a regulatory dependency.",
                "After LOI approval: substitute forms approval; e-file ATS scenarios on SES; fraud leads standards.",
            ],
        },
        {
            "source": "Minnesota Department of Revenue, Electronic Scenario Requirements",
            "url": "https://www.revenue.state.mn.us/electronic-scenario-requirements",
            "findings": [
                "Minnesota does not allow software products to register for electronic filing only.",
                "Products that register for electronic filing must also pass substitute forms testing.",
            ],
        },
        {
            "source": "Minnesota 2026 Income Tax Letter of Intent language",
            "url": "https://www.revenue.state.mn.us/sites/default/files/2026-07/2026-loi-final.pdf",
            "findings": [
                "Software providers must obtain an ETIN by becoming an IRS Authorized e-File Provider.",
                "An LOI is required for each product.",
                "This foundation did not submit an LOI.",
            ],
        },
    ],
    "calculator_figures": [
        {
            "source": "IRS Rev. Proc. 2025-32",
            "url": "https://www.irs.gov/pub/irs-drop/rp-25-32.pdf",
            "findings": [
                "2026 standard deduction for unmarried individuals: $16,100.",
                "2026 Table 3 unmarried-individual rate schedule verified, including $12,400 / $50,400 / $105,700 / $201,775 / $256,225 / $640,600 thresholds.",
            ],
        }
    ],
}


def load_research_findings() -> dict[str, Any]:
    return dict(RESEARCH_FINDINGS)
