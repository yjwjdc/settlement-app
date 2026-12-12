"""``YYYY-MM`` month helpers (spec 6.0, 6.3).

Zero-padded ``YYYY-MM`` strings sort chronologically, so plain string comparison is used
for ordering and period checks.
"""

import re
from datetime import date

_MONTH_PATTERN = re.compile(r"[0-9]{4}-(0[1-9]|1[0-2])")


def month_of(value: date) -> str:
    """Return the ``YYYY-MM`` month of a date."""
    return f"{value.year:04d}-{value.month:02d}"


def validate_month(month: str) -> str:
    """Return ``month`` unchanged if it is a valid ``YYYY-MM`` string, else raise ValueError."""
    if not _MONTH_PATTERN.fullmatch(month):
        raise ValueError(f"month must be YYYY-MM with month 01-12, got {month!r}")
    return month


def is_month_in_range(month: str, start_month: str, end_month: str) -> bool:
    """True when ``start_month <= month <= end_month`` (both ends inclusive)."""
    return start_month <= month <= end_month
