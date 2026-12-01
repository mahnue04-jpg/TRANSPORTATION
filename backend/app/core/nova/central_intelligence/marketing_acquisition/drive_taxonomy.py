"""Google Drive business document intelligence — taxonomy and access policy.

Does not import Drive contents. Never targets personal or healthcare records.
"""

from __future__ import annotations

from typing import Any

DRIVE_CATEGORIES = (
    ("company_documents", "Company documents"),
    ("professional_portfolio", "Professional portfolio"),
    ("marketing_assets", "Marketing assets"),
    ("proposals", "Proposals"),
    ("contracts", "Contracts"),
    ("customer_assignments", "Customer assignments"),
    ("completed_deliverables", "Completed deliverables"),
    ("financial_reports", "Financial reports"),
    ("product_documentation", "Product documentation"),
)

FORBIDDEN_IMPORTS = (
    "unrelated_personal_files",
    "healthcare_phi_records",
    "patient_transport_clinical_notes",
    "personal_photos_outside_business_brand_assets",
)


def drive_organization_plan() -> dict[str, Any]:
    return {
        "api_connected": False,
        "import_enabled": False,
        "categories": [
            {
                "id": cat_id,
                "label": label,
                "least_privilege": "organization_executive_only",
                "tenant_isolated": True,
            }
            for cat_id, label in DRIVE_CATEGORIES
        ],
        "security": {
            "least_privilege_access": True,
            "secure_document_handling": True,
            "tenant_isolation": True,
            "forbidden_imports": list(FORBIDDEN_IMPORTS),
            "note": (
                "Logical categories are ready for an authorized Drive connector. "
                "No Drive scan or import runs until credentials and owner approval exist."
            ),
        },
        "required_credentials": [
            "GOOGLE_CLIENT_ID",
            "GOOGLE_CLIENT_SECRET",
            "GOOGLE_DRIVE_REFRESH_TOKEN",
            "GOOGLE_DRIVE_FOLDER_ID (business root only)",
        ],
        "owner_approval_required_before_import": True,
    }
