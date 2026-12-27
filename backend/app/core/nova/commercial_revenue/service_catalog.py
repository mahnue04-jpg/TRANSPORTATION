"""Commercial service catalog with deliverables, turnaround, and acceptance.

Proposed prices stay owner-gated. LIVE sales remain disabled.
"""

from __future__ import annotations

from typing import Any

from app.core.nova.commercial_revenue.catalog import customer_offers

SERVICE_DETAILS = {
    "proposed_website_assessment_29": {
        "deliverables": [
            "Written findings for one public website",
            "Prioritized fix list",
            "Owner-reviewed summary",
        ],
        "turnaround": "3 business days after scope confirmation",
        "estimated_execution_cost_cents": 0,
        "quality_checks": [
            "Findings cite observed pages only",
            "No fabricated traffic or ranking claims",
            "Human review before delivery",
        ],
        "acceptance_criteria": [
            "Buyer confirms the assessed URL",
            "Deliverable lists findings and recommended next steps",
            "No LIVE charge until separately authorized",
        ],
    },
    "proposed_spreadsheet_services_49": {
        "deliverables": [
            "Cleaned spreadsheet or CSV",
            "Change log",
            "List of duplicates or missing values",
        ],
        "turnaround": "4 business days after approved source files",
        "estimated_execution_cost_cents": 0,
        "quality_checks": [
            "Source columns preserved or mapped",
            "Changes listed for owner review",
            "No unsupported financial conclusions",
        ],
        "acceptance_criteria": [
            "Buyer provides the source file and desired output",
            "Output matches the agreed columns",
            "Owner accepts the cleaned file",
        ],
    },
    "proposed_workflow_assessment_99": {
        "deliverables": [
            "Current-state workflow map",
            "Gap list",
            "Prioritized improvement plan",
        ],
        "turnaround": "5 business days after intake",
        "estimated_execution_cost_cents": 0,
        "quality_checks": [
            "Scope limited to described process",
            "Recommendations separated from implementation",
            "Human review before delivery",
        ],
        "acceptance_criteria": [
            "Buyer states the process and outcome",
            "Assessment includes map, gaps, and next steps",
            "Implementation is quoted separately",
        ],
    },
    "proposed_custom_quotation": {
        "deliverables": ["Scoped quotation after owner review"],
        "turnaround": "Quoted after scope confirmation",
        "estimated_execution_cost_cents": 0,
        "quality_checks": [
            "Price disclosed before work starts",
            "No application fee",
            "LIVE sales stay disabled",
        ],
        "acceptance_criteria": [
            "Buyer need and deadline recorded",
            "Owner approves the quotation",
            "Customer acceptance requires inbound consent",
        ],
    },
}


def commercial_service_catalog() -> dict[str, Any]:
    services = []
    for offer in customer_offers():
        detail = SERVICE_DETAILS.get(str(offer["offer_id"]), {})
        services.append(
            {
                **offer,
                "deliverables": list(detail.get("deliverables") or [offer["name"]]),
                "turnaround": detail.get("turnaround") or "Confirmed during owner review",
                "estimated_execution_cost_cents": int(detail.get("estimated_execution_cost_cents") or 0),
                "quality_checks": list(detail.get("quality_checks") or ["Owner review before delivery"]),
                "acceptance_criteria": list(
                    detail.get("acceptance_criteria") or ["Buyer confirms scope before work starts"]
                ),
                "live_sales_enabled": False,
                "proposed_price": bool(offer.get("proposed")),
            }
        )
    return {
        "fabricated": False,
        "live_sales_enabled": False,
        "automatic_outreach": False,
        "services": services,
        "proposed_offers": [
            row
            for row in services
            if row["offer_id"]
            in {
                "proposed_website_assessment_29",
                "proposed_spreadsheet_services_49",
                "proposed_workflow_assessment_99",
                "proposed_custom_quotation",
            }
        ],
    }
