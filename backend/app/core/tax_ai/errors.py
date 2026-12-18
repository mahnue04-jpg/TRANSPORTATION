"""Explicit Tax AI errors. Unsupported work fails closed."""

from __future__ import annotations


class TaxCalculationError(ValueError):
    """Base error for deterministic tax calculations."""


class UnsupportedFormError(TaxCalculationError):
    """Raised when a form, filing status, or tax year is not implemented."""

    def __init__(self, form_id: str, *, tax_year: int | None = None, reason: str = "") -> None:
        self.form_id = form_id
        self.tax_year = tax_year
        detail = f"Unsupported tax form or computation: {form_id}"
        if tax_year is not None:
            detail += f" (tax year {tax_year})"
        if reason:
            detail += f". {reason}"
        super().__init__(detail)


class UnverifiedTableError(TaxCalculationError):
    """Raised when a required tax-year table is missing official verification."""

    def __init__(self, table_id: str, reason: str = "unverified_table") -> None:
        self.table_id = table_id
        self.blocker = "unverified_table"
        super().__init__(f"Tax table {table_id} is blocked: {reason}")


class IdentifierRejected(ValueError):
    """Raised when a taxpayer identifier is not an allowed synthetic value."""


class TransmissionRefused(RuntimeError):
    """Raised whenever a caller attempts to transmit a tax return."""
