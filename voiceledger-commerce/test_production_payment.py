"""Local launch policy regression checks. No Stripe requests or live charges."""
from copy import deepcopy
from datetime import datetime, timezone
import unittest

from flow import CheckoutError, validate_webhook
from production_payment import (
    CATALOG, capture_parameters, checkout_fields, read_live_event, verify_fulfillment,
)
from sandbox_policy import BASE_CENTS, SKU, PolicyError
from test_flow import signed_event
import test_sandbox_policy as sandbox


class ProductionPaymentTests(unittest.TestCase):
    def setUp(self):
        self.before = datetime(2027, 1, 1, 5, 59, 59, tzinfo=timezone.utc)
        self.start = datetime(2027, 1, 1, 6, tzinfo=timezone.utc)
        self.registration = {
            "livemode": True, "status": "active", "country": "US",
            "active_from": int(self.start.timestamp()), "expires_at": None,
            "country_options": {"us": {"state": "MN", "type": "state_sales_tax"}},
        }
        self.order = {
            "order_id": "9a" * 16, "session_id": "cs_live_fixture",
            "email": "buyer@example.test", "customer_use": "business",
        }
        variant = CATALOG["business"]
        self.product = {"id": variant.product, "tax_code": variant.tax_code, "livemode": True, "active": True}
        self.price = {
            "id": variant.price, "product": variant.product, "livemode": True, "active": True,
            "type": "one_time", "unit_amount": BASE_CENTS, "currency": "usd", "tax_behavior": "exclusive",
        }

    def launch(self, **overrides):
        return {
            "now": self.start, "registration": self.registration, "enabled": True,
            **overrides,
        }

    def session(self):
        session = sandbox.SandboxPolicyTests().fixture()
        ref = self.order["order_id"]
        meta = {"order_id": ref, "customer_use": self.order["customer_use"], "sku": SKU}
        session.update(
            id=self.order["session_id"], livemode=True, client_reference_id=ref,
            metadata=meta.copy(), payment_status="unpaid",
            payment_intent={
                "id": "pi_fixture", "livemode": True, "amount": session["amount_total"],
                "amount_received": 0, "amount_capturable": session["amount_total"],
                "status": "requires_capture", "currency": "usd", "capture_method": "manual",
                "metadata": meta.copy(),
            },
        )
        session["line_items"]["data"][0]["price"] = self.price.copy()
        return session

    def test_checkout_rejects_pre_registration_and_inactive_catalog(self):
        for mutation in (
            {"now": self.before},
            {"enabled": False},
            {"registration": {}},
            {"registration": {**self.registration, "status": "scheduled"}},
            {"registration": {**self.registration, "livemode": False}},
            {"registration": {**self.registration, "expires_at": int(self.start.timestamp())}},
            {"registration": {**self.registration, "country_options": {"us": {"state": "WI"}}}},
        ):
            with self.subTest(mutation=mutation), self.assertRaises(PolicyError):
                checkout_fields(self.order, price=self.price, product=self.product, **self.launch(**mutation))
        for price, product in (
            ({**self.price, "active": False}, self.product),
            (self.price, {**self.product, "active": False}),
            (self.price, {**self.product, "tax_code": "txcd_00000000"}),
            ({**self.price, "unit_amount": 1}, self.product),
        ):
            with self.subTest(price=price, product=product), self.assertRaises(PolicyError):
                checkout_fields(self.order, price=price, product=product, **self.launch())

    def test_approved_business_and_personal_checkout_use_card_authorization_and_tax(self):
        for use, variant in CATALOG.items():
            with self.subTest(use=use):
                fields = checkout_fields(
                    {**self.order, "customer_use": use},
                    price={**self.price, "id": variant.price, "product": variant.product},
                    product={**self.product, "id": variant.product, "tax_code": variant.tax_code},
                    **self.launch(),
                )
                self.assertEqual(fields["line_items[0][price]"], variant.price)
                self.assertEqual(fields["payment_intent_data[capture_method]"], "manual")
                self.assertEqual(fields["payment_method_types[0]"], "card")
                self.assertEqual(fields["automatic_tax[enabled]"], "true")
                self.assertEqual(fields["adaptive_pricing[enabled]"], "false")

    def test_capture_rejects_wrong_jurisdiction_tax_order_and_amount(self):
        session = self.session()
        self.assertEqual(capture_parameters(session, self.order, **self.launch()),
                         ("pi_fixture", {"amount_to_capture": session["amount_total"]}))
        mutations = (
            lambda s: s.update(livemode=False),
            lambda s: s.update(payment_status="no_payment_required"),
            lambda s: s["customer_details"]["address"].update(state="WI"),
            lambda s: s["total_details"].update(amount_tax=0),
            lambda s: s["automatic_tax"].update(status="failed"),
            lambda s: s["payment_intent"].update(amount_capturable=200),
            lambda s: s["payment_intent"]["metadata"].update(order_id="other"),
            lambda s: s["payment_intent"].update(capture_method="automatic"),
        )
        for index, change in enumerate(mutations):
            copy = deepcopy(session)
            change(copy)
            with self.subTest(index=index), self.assertRaises(PolicyError):
                capture_parameters(copy, self.order, **self.launch())

    def test_only_full_verified_capture_grants_delivery(self):
        session = self.session()
        with self.assertRaises(PolicyError):
            verify_fulfillment(session, self.order)
        amount = session["amount_total"]
        session["payment_status"] = "paid"
        session["payment_intent"].update(
            status="succeeded", amount_received=amount, amount_capturable=0,
            latest_charge={
                "id": "ch_fixture", "currency": "usd", "amount": amount, "amount_captured": amount,
                "payment_intent": "pi_fixture", "status": "succeeded", "paid": True,
                "livemode": True, "captured": True, "refunded": False, "amount_refunded": 0,
                "disputed": False,
            },
        )
        self.assertEqual(verify_fulfillment(session, self.order)["total"], amount)
        for change in ({"refunded": True}, {"amount_refunded": 1}, {"disputed": True},
                       {"amount_captured": amount - 1}, {"livemode": False}, {"payment_intent": "pi_other"}):
            copy = deepcopy(session)
            copy["payment_intent"]["latest_charge"].update(change)
            with self.subTest(change=change), self.assertRaises(PolicyError):
                verify_fulfillment(copy, self.order)

    def test_webhook_test_and_live_modes_do_not_cross(self):
        secret = "whsec_fixture"
        stamp = int(self.start.timestamp())
        live = signed_event(secret, ts=stamp, livemode=True)
        test = signed_event(secret, ts=stamp, livemode=False)
        self.assertTrue(read_live_event(*live, secret, now=stamp)["livemode"])
        with self.assertRaises(CheckoutError):
            read_live_event(*test, secret, now=stamp)
        with self.assertRaises(CheckoutError):
            validate_webhook(*live, secret, now=stamp)
        with self.assertRaises(CheckoutError):
            read_live_event(*live, "whsec_incorrect", now=stamp)
