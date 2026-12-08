import copy
import unittest
from sandbox_policy import (
    BASE_CENTS,
    SKU,
    VARIANTS,
    PolicyError,
    checkout_fields,
    is_test_stripe_secret,
    validate_paid,
)

class SandboxPolicyTests(unittest.TestCase):
    def fixture(self, use="business"):
        v = VARIANTS[use]
        tax = 352 if BASE_CENTS == 3900 else 1796
        return dict(id="cs_test_fixture", livemode=False, mode="payment", status="complete",
            payment_status="paid", currency="usd", client_reference_id="order1",
            metadata=dict(sku=SKU, order_id="order1", customer_use=use),
            customer_details=dict(email="buyer@example.test", address=dict(country="US", state="MN", postal_code="55411")),
            automatic_tax=dict(enabled=True, status="complete"),
            line_items=dict(has_more=False, data=[dict(quantity=1, amount_subtotal=BASE_CENTS,
                amount_tax=tax, amount_total=BASE_CENTS+tax, price=dict(id=v.price, product=v.product,
                livemode=False, currency="usd", type="one_time", tax_behavior="exclusive", unit_amount=BASE_CENTS))]),
            total_details=dict(amount_tax=tax, amount_discount=0, amount_shipping=0),
            amount_subtotal=BASE_CENTS, amount_total=BASE_CENTS+tax)
    def check(self, session, use="business", **kw):
        return validate_paid(session, use=use, order_id="order1", email="buyer@example.test",
                             session_id="cs_test_fixture", **kw)
    def test_valid_variants(self):
        for use in VARIANTS:
            with self.subTest(use=use):
                s=self.fixture(use)
                self.assertEqual(self.check(s,use)["total"],s["amount_total"])
                fields=checkout_fields(use,"order1","sk_test_fixture")
                self.assertEqual(fields["line_items[0][price]"],VARIANTS[use].price)
                self.assertEqual(fields["automatic_tax[enabled]"],"true")
                self.assertEqual(fields["billing_address_collection"],"required")
                self.assertEqual(fields["payment_intent_data[metadata][order_id]"],"order1")
                self.assertEqual(fields["payment_intent_data[metadata][sku]"],SKU)
                self.assertEqual(fields["payment_intent_data[metadata][customer_use]"],use)
    def test_unknown_variant(self):
        with self.assertRaises(PolicyError):
            checkout_fields("other","order1","sk_test_fixture")
    def test_live_key(self):
        with self.assertRaises(PolicyError):
            checkout_fields("business","order1","sk_live_fixture")
        with self.assertRaises(PolicyError):
            checkout_fields("business","order1","rk_live_fixture")
    def test_restricted_test_key_accepted(self):
        self.assertTrue(is_test_stripe_secret("sk_test_fixture"))
        self.assertTrue(is_test_stripe_secret("rk_test_fixture_key"))
        self.assertFalse(is_test_stripe_secret("sk_live_fixture"))
        self.assertFalse(is_test_stripe_secret("rk_live_fixture"))
        self.assertFalse(is_test_stripe_secret("rk_test_"))  # too short
        fields = checkout_fields("personal", "order1", "rk_test_fixture_key")
        self.assertEqual(fields["line_items[0][price]"], VARIANTS["personal"].price)
        self.assertEqual(fields["metadata[customer_use]"], "personal")
        self.assertEqual(fields["automatic_tax[enabled]"], "true")
    def test_personal_and_business_paid_sessions(self):
        for use in ("personal", "business"):
            with self.subTest(use=use):
                result = self.check(self.fixture(use), use=use)
                self.assertEqual(result["customer_use"], use)
                self.assertEqual(result["subtotal"], BASE_CENTS)
                self.assertGreater(result["tax"], 0)
                self.assertEqual(result["total"], BASE_CENTS + result["tax"])
    def test_invalid_session_fields(self):
        mutations=[
            ("live",lambda s:s.update(livemode=True)),
            ("unpaid",lambda s:s.update(payment_status="unpaid")),
            ("incomplete",lambda s:s.update(status="open")),
            ("wrong currency",lambda s:s.update(currency="eur")),
            ("wrong order",lambda s:s.update(client_reference_id="other")),
            ("wrong email",lambda s:s["customer_details"].update(email="other@example.test")),
            ("wrong state",lambda s:s["customer_details"]["address"].update(state="WI")),
            ("wrong country",lambda s:s["customer_details"]["address"].update(country="CA")),
            ("missing postal",lambda s:s["customer_details"]["address"].pop("postal_code")),
            ("tax disabled",lambda s:s["automatic_tax"].update(enabled=False)),
            ("tax incomplete",lambda s:s["automatic_tax"].update(status="failed")),
            ("wrong SKU",lambda s:s["metadata"].update(sku="other")),
            ("wrong use",lambda s:s["metadata"].update(customer_use="personal")),
            ("wrong price",lambda s:s["line_items"]["data"][0]["price"].update(id=VARIANTS["personal"].price)),
            ("wrong product",lambda s:s["line_items"]["data"][0]["price"].update(product="prod_other")),
            ("live price",lambda s:s["line_items"]["data"][0]["price"].update(livemode=True)),
            ("recurring",lambda s:s["line_items"]["data"][0]["price"].update(type="recurring")),
            ("inclusive",lambda s:s["line_items"]["data"][0]["price"].update(tax_behavior="inclusive")),
            ("wrong unit amount",lambda s:s["line_items"]["data"][0]["price"].update(unit_amount=1)),
            ("quantity",lambda s:s["line_items"]["data"][0].update(quantity=2)),
            ("extra page",lambda s:s["line_items"].update(has_more=True)),
            ("extra line",lambda s:s["line_items"]["data"].append(copy.deepcopy(s["line_items"]["data"][0]))),
            ("discount",lambda s:s["total_details"].update(amount_discount=1)),
            ("shipping",lambda s:s["total_details"].update(amount_shipping=1)),
            ("negative tax",lambda s:s["total_details"].update(amount_tax=-1)),
            ("subtotal mismatch",lambda s:s.update(amount_subtotal=1)),
            ("total mismatch",lambda s:s.update(amount_total=1)),
            ("line tax mismatch",lambda s:s["line_items"]["data"][0].update(amount_tax=1)),
        ]
        for name,mutate in mutations:
            with self.subTest(name=name):
                s=self.fixture()
                mutate(s)
                with self.assertRaises(PolicyError):
                    self.check(s)
    def test_zero_tax_requires_explicit_exception(self):
        s=self.fixture()
        s["total_details"]["amount_tax"]=0
        s["amount_total"]=BASE_CENTS
        s["line_items"]["data"][0].update(amount_tax=0,amount_total=BASE_CENTS)
        with self.assertRaises(PolicyError):
            self.check(s)
        self.assertEqual(self.check(s,allow_zero_tax=True)["tax"],0)

if __name__ == "__main__":
    unittest.main()
