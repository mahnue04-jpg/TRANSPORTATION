"""One-customer checkout acceptance while public sales stay closed.

The allowlist is a single exact email. It is active only inside the checkout
request that verified that customer. Readiness and every other account keep
the public sales flag.
"""
from __future__ import annotations

import os
from contextlib import contextmanager
from contextvars import ContextVar

_ACTIVE_EMAIL: ContextVar[str] = ContextVar("operations_acceptance_email", default="")


def acceptance_email() -> str:
    if os.getenv("NOVA_OPERATIONS_ACCEPTANCE_ENABLED") != "true":
        return ""
    email = os.getenv("NOVA_OPERATIONS_ACCEPTANCE_EMAIL", "").strip().casefold()
    if (
        "@" not in email
        or len(email) > 320
        or any(character.isspace() for character in email)
        or email.count("@") != 1
    ):
        return ""
    return email


def acceptance_checkout_active() -> bool:
    allowed = acceptance_email()
    return bool(allowed) and _ACTIVE_EMAIL.get() == allowed


def customer_sales_or_acceptance() -> bool:
    return os.getenv("NOVA_OPERATIONS_CUSTOMER_SALES_ENABLED") == "true" or acceptance_checkout_active()


@contextmanager
def acceptance_checkout_scope(email: str):
    candidate = str(email or "").strip().casefold()
    allowed = acceptance_email()
    token = _ACTIVE_EMAIL.set(candidate if allowed and candidate == allowed else "")
    try:
        yield acceptance_checkout_active()
    finally:
        _ACTIVE_EMAIL.reset(token)
