from app.core.nova.central_stripe_snapshot import build_stripe_snapshot


def test_disabled_and_unconfigured_keep_unknown_not_zero():
    disabled = build_stripe_snapshot(enabled=False)
    assert disabled["status"] == "DISABLED"
    assert disabled["orders_unknown"] is True
    assert disabled["orders_count"] is None
    assert disabled["verified_revenue_cents"] is None
    bad = build_stripe_snapshot(enabled=True, key="sk_test_not_restricted")
    assert bad["status"] == "CONFIGURATION_REQUIRED"


def test_empty_configured_snapshot_is_explicit_zero_in_test_mode():
    snap = build_stripe_snapshot(
        enabled=True, key="rk_test_" + ("a" * 20), expected_livemode=False, allow_live_read=False,
    )
    assert snap["status"] == "ZERO"
    assert snap["mode"] == "test"
    assert snap["orders_count"] == 0
    assert snap["orders_unknown"] is False
    assert snap["verified_revenue_cents"] is None


def test_live_requires_explicit_allow_and_never_mixes_modes():
    denied = build_stripe_snapshot(
        enabled=True, key="rk_live_" + ("b" * 20), expected_livemode=True, allow_live_read=False,
    )
    assert denied["status"] == "CONFIGURATION_REQUIRED"
    mismatched = build_stripe_snapshot(
        enabled=True, key="rk_test_" + ("c" * 20), expected_livemode=True, allow_live_read=True,
    )
    assert mismatched["status"] == "CONFIGURATION_REQUIRED"


def test_deduplicates_ids_and_keeps_verified_revenue_unset():
    def fetcher(key, resource, identifier):
        if resource == "charges":
            return {
                "object": "charge", "id": identifier, "livemode": False, "currency": "usd",
                "amount": 4900, "amount_captured": 4900, "amount_refunded": 0,
                "paid": True, "captured": True, "disputed": False, "status": "succeeded",
            }
        if resource == "subscriptions":
            return {"object": "subscription", "id": identifier, "livemode": False}
        if resource == "customers":
            return {"object": "customer", "id": identifier, "livemode": False}
        raise AssertionError(resource)

    snap = build_stripe_snapshot(
        enabled=True, key="rk_test_" + ("d" * 20), expected_livemode=False,
        charge_ids=["ch_abc", "ch_abc", "ch_def"],
        subscription_ids=["sub_one"],
        customer_ids=["cus_one"],
        fetcher=fetcher,
    )
    assert snap["status"] == "OBSERVED"
    assert snap["mode"] == "test"
    assert snap["orders_count"] == 2
    assert snap["duplicate_ids_suppressed"] == 1
    assert snap["customers_unknown"] is False
    assert snap["verified_revenue_cents"] is None
    assert snap["payment_writes_authorized"] is False
