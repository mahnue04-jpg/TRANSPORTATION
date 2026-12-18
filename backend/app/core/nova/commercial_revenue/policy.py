"""December 18 commercial-first ranking policy.

Private-sector contracts and paying customers rank ahead of other work.
Government procurement monitoring stays enabled and is never dropped.
"""

from __future__ import annotations

from typing import Any

DIRECTIVE = "2026-12-18-commercial-first"
TARGET_DATE = "2026-12-31"

PRIORITY = {
    "paying_private_customer": 10,
    "private_proposal": 20,
    "private_qualified": 30,
    "private_discovered": 40,
    "private_work_opportunity": 50,
    "government_monitoring": 80,
    "simulated_or_test": 90,
}

GOVERNMENT_SOURCE_TOKENS = (
    "sam.gov",
    "sam_gov",
    "government",
    "mn_osp",
    "minnesota",
    "procurement",
    "public_rfp",
)


def is_government_source(*, source: str = "", source_type: str = "", title: str = "") -> bool:
    blob = f"{source} {source_type} {title}".lower()
    return any(token in blob for token in GOVERNMENT_SOURCE_TOKENS)


def classify_lane(payment_mode: str | None) -> str:
    mode = str(payment_mode or "").strip().upper()
    if mode in {"LIVE", "LIVE_SETTLED"}:
        return "ACTUAL"
    if mode in {"TEST"}:
        return "TEST"
    if mode in {"LIVE_BLOCKED"}:
        return "BLOCKED_LIVE"
    return "SIMULATED"


def rank_work_item(item: dict[str, Any]) -> dict[str, Any]:
    sector = str(item.get("sector") or "")
    stage = str(item.get("stage") or "")
    lane = str(item.get("revenue_lane") or "")
    if sector == "government" or item.get("monitoring_only"):
        priority = PRIORITY["government_monitoring"]
        bucket = "government_monitoring"
    elif lane in {"SIMULATED", "TEST"} and stage in {"paid", "fulfilled"}:
        priority = PRIORITY["simulated_or_test"]
        bucket = "simulated_or_test"
    elif stage in {"authorized", "paid", "fulfilled"} and sector == "private_sector":
        priority = PRIORITY["paying_private_customer"]
        bucket = "paying_private_customer"
    elif stage in {"offer_prepared", "proposal"}:
        priority = PRIORITY["private_proposal"]
        bucket = "private_proposal"
    elif stage == "qualified":
        priority = PRIORITY["private_qualified"]
        bucket = "private_qualified"
    elif sector == "private_sector" and item.get("source_product") == "work_revenue":
        priority = PRIORITY["private_work_opportunity"]
        bucket = "private_work_opportunity"
    else:
        priority = PRIORITY["private_discovered"]
        bucket = "private_discovered"
    return {**item, "priority": priority, "priority_bucket": bucket}


def rank_pipeline(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    ranked = [rank_work_item(item) for item in items]
    ranked.sort(key=lambda row: (int(row["priority"]), str(row.get("title") or "")))
    return ranked


def directive_policy() -> dict[str, Any]:
    return {
        "directive": DIRECTIVE,
        "target_date": TARGET_DATE,
        "commercial_first": True,
        "prioritize_private_sector": True,
        "prioritize_paying_customers": True,
        "government_procurement_monitoring_preserved": True,
        "automatic_outreach_authorized": False,
        "stripe_live_authorized": False,
        "paid_api_calls": False,
        "public_past_performance_claimed": False,
        "mix_simulated_into_actual": False,
        "mix_test_into_actual": False,
        "priority_order": [
            "paying_private_customer",
            "private_proposal",
            "private_qualified",
            "private_discovered",
            "private_work_opportunity",
            "government_monitoring",
            "simulated_or_test",
        ],
    }
