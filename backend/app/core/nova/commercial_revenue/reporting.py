"""Enterprise Dashboard strip for commercial-first coordination."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.core.nova.commercial_revenue.coordinator import snapshot


def build_enterprise_strip(db: Session, organization_id: str) -> dict[str, Any]:
    data = snapshot(db, organization_id)
    revenue = data.get("revenue") if isinstance(data.get("revenue"), dict) else {}
    pipeline = data.get("pipeline") if isinstance(data.get("pipeline"), dict) else {}
    performance = data.get("past_performance") if isinstance(data.get("past_performance"), dict) else {}
    government = ((data.get("agents") or {}).get("government_monitor") or {})
    return {
        "product_id": "amicor_commercial_revenue",
        "connected": True,
        "source": "nova.commercial_revenue + existing Growth, MoneyMaker, Operations, Work & Revenue",
        "commercial_first": bool(pipeline.get("commercial_first")),
        "private_sector_count": pipeline.get("private_sector_count", 0),
        "government_monitoring_preserved": bool(government.get("preserved")),
        "government_fetch_performed": bool(government.get("fetch_performed")),
        "actual_revenue_cents": revenue.get("actual_revenue_cents", 0),
        "test_revenue_cents": revenue.get("test_revenue_cents", 0),
        "simulated_revenue_cents": revenue.get("simulated_revenue_cents", 0),
        "verified_past_performance_count": performance.get("verified_count", 0),
        "public_past_performance_claimed": False,
        "stripe_live_authorized": False,
        "automatic_outreach_authorized": False,
        "fabricated": False,
        "mix_test_into_actual": False,
        "mix_simulated_into_actual": False,
    }
