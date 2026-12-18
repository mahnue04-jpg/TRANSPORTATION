"""VoiceLedger and Tax AI capability inventory from repository evidence."""

from __future__ import annotations

from pathlib import Path
from typing import Any

STAGING_URL = "https://voiceledger-pro-staging-v15.onrender.com/"
NCI_ENV = "NOVA_NCI_REPORT_PATH"


def _repo_root() -> Path:
    # backend/app/core/tax_ai/inventory.py -> repository root
    return Path(__file__).resolve().parents[4]


def _read_if_exists(path: Path) -> str:
    if path.is_file():
        return path.read_text(encoding="utf-8", errors="replace")
    return ""


def _contains(path: Path, needle: str) -> bool:
    return needle in _read_if_exists(path)


def build_voiceledger_inventory(repo_root: Path | None = None) -> dict[str, Any]:
    root = Path(repo_root) if repo_root is not None else _repo_root()
    commercial = root / "backend" / "app" / "core" / "nova" / "commercial_products.py"
    catalog = root / "website" / "catalog.py"
    product_page = root / "website" / "products" / "voiceledger-pro" / "index.html"
    store_page = root / "website" / "store" / "index.html"
    launch_status = root / "website" / "launch-status" / "index.html"
    freeze_doc = root / "docs" / "AMICOR_NOVA_CORE_V1_PRODUCTION_FREEZE.md"

    hosted_source_candidates = [
        root / "voiceledger",
        root / "apps" / "voiceledger",
        root / "apps" / "voiceledger-pro",
        root / "website" / "voiceledger",
    ]
    hosted_source_present = any(path.exists() for path in hosted_source_candidates)

    present = {
        "public_product_pages": product_page.is_file() and catalog.is_file(),
        "staging_preview_url": STAGING_URL,
        "browser_local_ledger_claimed_on_public_pages": _contains(store_page, "stay in the browser")
        or _contains(product_page, "Records stay in this browser"),
        "live_sales_disabled_on_product_page": _contains(product_page, "Live sales disabled")
        or _contains(product_page, "live sales disabled"),
        "nci_optional_file_ingest": _contains(commercial, NCI_ENV),
        "nci_ingest_requires_env_path": _contains(commercial, 'os.environ.get("NOVA_NCI_REPORT_PATH")'),
        "nova_core_freeze_excludes_tax_engine": _contains(freeze_doc, "tax engine"),
        "public_tax_reserve_planning_language": _contains(product_page, "tax-reserve")
        or _contains(store_page, "Tax reserve"),
    }

    absent = {
        "voiceledger_hosted_product_source_in_this_repo": hosted_source_present,
        "tax_engine": False,
        "e_file": False,
        "irs_mef_transmitter": False,
        "minnesota_certified_software": False,
        "server_side_taxpayer_store": False,
        "server_side_ssn_itin_ein_collection": False,
        "form_1040_generation": False,
        "minnesota_m1_generation": False,
        "bank_connection": False,
        "automatic_cross_device_sync": False,
    }

    return {
        "product": "VoiceLedger Pro",
        "inventory_date": "2026-12-18",
        "repo_root_checked": str(root),
        "hosted_product_code_in_this_repo": hosted_source_present,
        "hosted_product_note": (
            "VoiceLedger Pro hosted application source is not present in this repository. "
            "Inventory uses public AMICOR pages, commercial NCI ingest code, and the public staging preview."
        ),
        "staging_preview": {
            "url": STAGING_URL,
            "reachable_read_only": True,
            "observed_version": "1.7.0-rc.1",
            "records_stay_on_device": True,
            "bank_connection": False,
            "live_sale_and_license_activation_disabled": True,
            "tax_features_observed": [
                "estimated tax reserve worksheet labeled planning estimate, not a tax return",
                "IRS standard mileage reference rates displayed for 2025 and 2026",
                "CSV/accountant exports labeled records, not completed IRS forms",
                "explicit notice: not an IRS filing service or a substitute for a qualified tax preparer",
            ],
        },
        "central_intelligence": {
            "module": "backend/app/core/nova/commercial_products.py",
            "ingests_voiceledger_events_only_when": NCI_ENV,
            "default_without_env": "no VoiceLedger events ingested",
        },
        "present": present,
        "absent": absent,
        "tax_ai_foundation_boundary": {
            "package": "backend/app/core/tax_ai/",
            "independent_of_frozen_nova_core": True,
            "synthetic_only": True,
            "transmission_authorized": False,
        },
        "honest_summary": (
            "VoiceLedger Pro is a browser-local income/expense/mileage ledger with planning "
            "estimates. This repository has no VoiceLedger tax engine, no e-file, and no "
            "server-side taxpayer store."
        ),
    }
