from app.core.nova.central_product_catalog import (
    build_product_directory,
    voiceledger_checkout_evidence,
)


def test_directory_defaults_to_disabled_health_and_separate_commercial_flags():
    payload = build_product_directory(enable_health_checks=False)
    assert payload["schema_version"] == 1
    assert payload["mock_metrics_as_live"] is False
    assert payload["least_privilege_product_integration"] is True
    assert payload["voiceledger_offline_financial_privacy"] is True
    ids = {row["id"] for row in payload["products"]}
    assert {"voiceledger-personal", "voiceledger-business", "nova-operations-agent", "cfss-budget-copilot"} <= ids
    personal = next(row for row in payload["products"] if row["id"] == "voiceledger-personal")
    assert personal["commercial_sales_enabled"] is False
    assert "sales disabled" in personal["commercial_availability"]
    assert personal["connection_health"] == "CHECK_DISABLED"
    assert personal["offline_financial_privacy"] is True
    assert personal["financial_payload_requested"] is False
    assert personal["commercial_independent_of_connection_health"] is True
    wealth = next(row for row in payload["products"] if row["id"] == "wealth-intelligence")
    assert wealth["connection_health"] == "NOT_APPLICABLE"


def test_health_probe_uses_allowlist_and_can_fail_closed():
    def ok(url):
        assert url.startswith("https://")
        return "REACHABLE"

    payload = build_product_directory(enable_health_checks=True, fetcher=ok)
    personal = next(row for row in payload["products"] if row["id"] == "voiceledger-personal")
    assert personal["connection_health"] == "REACHABLE"
    assert personal["health_checked_at"]

    def boom(url):
        raise TimeoutError("offline")

    failed = build_product_directory(enable_health_checks=True, fetcher=boom)
    personal = next(row for row in failed["products"] if row["id"] == "voiceledger-personal")
    assert personal["connection_health"] == "UNREACHABLE"
    assert personal["commercial_sales_enabled"] is False


def test_voiceledger_sales_follow_checkout_evidence(monkeypatch):
    monkeypatch.delenv("NOVA_VOICELEDGER_CHECKOUT_EVIDENCE", raising=False)
    assert voiceledger_checkout_evidence() == "unknown"
    unknown = build_product_directory(enable_health_checks=False)
    personal = next(row for row in unknown["products"] if row["id"] == "voiceledger-personal")
    assert personal["commercial_sales_enabled"] is False
    assert "checkout evidence: unknown" in personal["commercial_availability"]

    monkeypatch.setenv("NOVA_VOICELEDGER_CHECKOUT_EVIDENCE", "verified")
    verified = build_product_directory(enable_health_checks=False)
    personal_v = next(row for row in verified["products"] if row["id"] == "voiceledger-personal")
    assert personal_v["commercial_sales_enabled"] is True
    assert "verified" in personal_v["notes"]

    monkeypatch.setenv("NOVA_VOICELEDGER_CHECKOUT_EVIDENCE", "absent")
    absent = build_product_directory(enable_health_checks=False)
    business = next(row for row in absent["products"] if row["id"] == "voiceledger-business")
    assert business["commercial_sales_enabled"] is False
    assert "checkout evidence: absent" in business["commercial_availability"]
