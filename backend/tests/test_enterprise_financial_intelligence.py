"""Enterprise financial intelligence — TEST/LIVE separation, no fabricated totals."""

from __future__ import annotations

from app.core.nova.enterprise_financial_intelligence import (
    build_financial_intelligence_strip,
    build_production_owner_integration,
)


def test_financial_strip_never_fabricates_live_settled():
    strip = build_financial_intelligence_strip(
        organization_id="amicor-org",
        growth_ops={
            "received_at": "2026-12-16T06:30:49+00:00",
            "report": {
                "stripe_live_authorized": True,
                "automatic_outreach_authorized": False,
                "autonomous_runs": 156,
                "genuine_prospects": 8,
            },
        },
    )
    assert strip["fabricated"] is False
    assert strip["live_settled"]["available"] is False
    assert strip["live_settled"]["settled_revenue_usd"] is None
    assert strip["test"]["mode"] == "TEST"
    assert strip["display_policy"]["mix_test_into_live"] is False
    assert strip["operations"]["growth_stripe_live_authorized_echo"] is True
    assert strip["operations"]["enterprise_grants_stripe_live"] is False
    assert strip["operations"]["genuine_prospects"] == 8


def test_production_owner_requires_amicor_code():
    connected = build_production_owner_integration(
        org_scope={
            "resolved": True,
            "matched_code": "AMICOR-DEFAULT",
            "resolution_source": "health_isf_amicor_code",
            "organization_id_present": True,
        },
        synthetic_host=False,
    )
    assert connected["connected"] is True
    assert connected["creates_duplicate_org"] is False

    other = build_production_owner_integration(
        org_scope={"resolved": True, "matched_code": "DEMO-ORG", "organization_id_present": True}
    )
    assert other["connected"] is False
