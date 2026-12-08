"""Separate live Stripe and D1 bindings. No shared TEST credentials or tables."""
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, build_opener, HTTPRedirectHandler

from flow import CheckoutError
from staging_runtime import DEFAULT_DATABASE_ID


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def request_json(url, *, method, headers, body=None):
    request = Request(url, data=body, method=method, headers=headers)
    try:
        with build_opener(NoRedirect()).open(request, timeout=15) as response:
            result = json.loads(response.read(1024 * 1024))
        if not isinstance(result, dict):
            raise ValueError()
        return result
    except (OSError, ValueError) as exc:
        raise CheckoutError("A payment or storage provider is unavailable.") from None


@dataclass(frozen=True)
class ProductionSettings:
    stripe_key: str
    signing_secret: str
    tax_registration: str
    d1_account: str
    d1_database: str
    d1_token: str
    origin: str
    package_file: Path
    package_hash: str
    package_version: str

    @classmethod
    def from_env(cls):
        required = (
            "VL_PROD_STRIPE_KEY", "VL_PROD_SIGNING_SECRET", "VL_PROD_TAX_REGISTRATION",
            "VL_PROD_D1_ACCOUNT", "VL_PROD_D1_DATABASE", "VL_PROD_D1_TOKEN",
            "VL_PROD_ORIGIN", "VL_PROD_PACKAGE_FILE", "VL_PROD_PACKAGE_SHA256", "VL_PROD_PACKAGE_VERSION",
        )
        values = [os.getenv(name, "").strip() for name in required]
        if not all(values):
            raise CheckoutError("Production fulfillment configuration is incomplete.")
        values[7] = Path(values[7])
        settings = cls(*values)
        settings.validate()
        return settings

    def validate(self):
        parts = urlsplit(self.origin)
        if (
            not re.fullmatch(r"(?:sk|rk)_live_[A-Za-z0-9_]+", self.stripe_key)
            or not re.fullmatch(r"whsec_[A-Za-z0-9_]+", self.signing_secret)
            or not re.fullmatch(r"taxreg_[A-Za-z0-9]+", self.tax_registration)
            or not re.fullmatch(r"[a-f0-9]{32}", self.d1_account)
            or not re.fullmatch(r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}", self.d1_database)
            or self.d1_database == DEFAULT_DATABASE_ID
            or not self.d1_token
            or parts.scheme != "https" or not parts.hostname
            or parts.username or parts.password or parts.path or parts.query or parts.fragment
            or not self.package_file.is_absolute()
            or not re.fullmatch(r"[a-f0-9]{64}", self.package_hash)
            or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:-[A-Za-z0-9.-]+)?", self.package_version)
        ):
            raise CheckoutError("Production bindings are invalid or point at TEST.")

    def read_package(self):
        try:
            with self.package_file.open("rb") as package:
                data = package.read(30 * 1024 * 1024 + 1)
        except OSError:
            raise CheckoutError("The approved package is unavailable.") from None
        if not data or len(data) > 30 * 1024 * 1024 or hashlib.sha256(data).hexdigest() != self.package_hash:
            raise CheckoutError("The private package failed integrity verification.")
        return data


class LiveStripe:
    def __init__(self, settings):
        self.key = settings.stripe_key

    def request(self, path, *, params=None, idempotency=None):
        method = "POST" if idempotency else "GET"
        headers = {"Authorization": "Bearer " + self.key}
        body = None
        if idempotency:
            headers["Idempotency-Key"] = idempotency
            headers["Content-Type"] = "application/x-www-form-urlencoded"
            body = urlencode(params or {}).encode()
        elif params:
            path += "?" + urlencode(params)
        return request_json("https://api.stripe.com/v1/" + path, method=method, headers=headers, body=body)

    def retrieve(self, session_id):
        if not re.fullmatch(r"cs_live_[A-Za-z0-9_]+", session_id):
            raise CheckoutError("Invalid live Checkout Session.")
        return self.request("checkout/sessions/" + session_id, params={
            "expand[0]": "line_items", "expand[1]": "payment_intent.latest_charge",
        })


class LiveD1:
    def __init__(self, settings):
        self.url = (f"https://api.cloudflare.com/client/v4/accounts/{settings.d1_account}/"
                    f"d1/database/{settings.d1_database}/query")
        self.token = settings.d1_token

    def __call__(self, statement, params):
        value = request_json(
            self.url, method="POST", body=json.dumps({"sql": statement, "params": params}).encode(),
            headers={"Authorization": "Bearer " + self.token, "Content-Type": "application/json"},
        )
        result = value.get("result") or []
        if (value.get("success") is not True or len(result) != 1
            or result[0].get("success") is not True or not isinstance(result[0].get("results"), list)):
            raise CheckoutError("The production order store is unavailable.")
        return result[0]["results"]
