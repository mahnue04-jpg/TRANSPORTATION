"""Integer-cent money helpers. Tax math never uses floating-point dollars."""

from __future__ import annotations


def dollars_to_cents(amount_dollars: int) -> int:
    if not isinstance(amount_dollars, int):
        raise TypeError("Tax amounts must be integer dollars before conversion to cents")
    return amount_dollars * 100


def cents_to_display(cents: int) -> str:
    sign = "-" if cents < 0 else ""
    absolute = abs(int(cents))
    dollars, remainder = divmod(absolute, 100)
    return f"{sign}{dollars}.{remainder:02d}"


def percent_of_cents(base_cents: int, rate_bps: int) -> int:
    """Return floor(base_cents * rate_bps / 10000) using integers only."""
    if base_cents < 0:
        raise ValueError("Tax base cannot be negative")
    if rate_bps < 0:
        raise ValueError("Tax rate cannot be negative")
    return (int(base_cents) * int(rate_bps)) // 10000
