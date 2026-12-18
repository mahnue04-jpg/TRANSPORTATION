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
    board = ((data.get("agents") or {}).get("seven_agent_board") or {})
    sales = data.get("sales_pipeline") if isinstance(data.get("sales_pipeline"), dict) else {}
    checkout = data.get("checkout_readiness") if isinstance(data.get("checkout_readiness"), dict) else {}
    from app.core.nova.commercial_revenue.batch2 import financial_report, payment_readiness

    readiness = payment_readiness()
    finance = financial_report(db, organization_id)
    return {
        "product_id": "amicor_commercial_revenue",
        "payment_mode": readiness.get("payment_mode"),
        "webhook_secret_configured": bool(readiness.get("webhook_secret_configured")),
        "net_cents": finance.get("net_cents", 0),
        "expenses_cents": finance.get("expenses_cents", 0),
        "connected": True,
        "source": "nova.commercial_revenue + existing Growth, MoneyMaker, Operations, Work & Revenue, Creative Studio",
        "commercial_first": bool(pipeline.get("commercial_first")),
        "private_sector_count": pipeline.get("private_sector_count", 0),
        "sales_opportunity_count": len(sales.get("opportunities") or []),
        "open_follow_ups": sales.get("open_follow_ups", 0),
        "quote_count": sales.get("quote_count", 0),
        "fulfillment_count": sales.get("fulfillment_count", 0),
        "seven_agent_present_count": board.get("present_count", 0),
        "seven_agent_connected_count": board.get("connected_count", 0),
        "receptionist_runtime_present": bool(board.get("receptionist_runtime_present")),
        "creative_studio_coordinated": bool(board.get("creative_studio_coordinated")),
        "checkout_live_charges_placed": bool(checkout.get("live_charges_placed")),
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
