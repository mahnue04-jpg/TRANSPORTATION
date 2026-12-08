"""Regression: TEST Stripe client accepts hosted packages without a local ZIP."""
import tempfile
import unittest
from pathlib import Path
from flow import Settings, StripeGateway, CheckoutError

class CloudGatewayValidation(unittest.TestCase):
    def test_hosted_package_placeholder(self):
        with tempfile.TemporaryDirectory() as directory:
            config = Settings(
                secret_key="sk_test_fake_key_for_tests",
                webhook_secret="whsec_fake_test_secret",
                price_id="price_test_123", db_path=Path(directory)/"orders.sqlite",
                package_path=Path(directory)/"not-local.zip",
                success_url="https://example.com/success",
                cancel_url="https://example.com/cancel",
            )
            self.assertIs(StripeGateway(config, cloud=True).config, config)
            with self.assertRaises(CheckoutError):
                StripeGateway(config)
