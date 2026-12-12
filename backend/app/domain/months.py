"""``YYYY-MM`` month helpers (spec 6.0, 6.3).

Zero-padded ``YYYY-MM`` strings sort chronologically, so plain string comparison is used
for ordering and period checks.
"""

import re
from datetime import date, datetime, timedelta, timezone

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


# Korea Standard Time. Korea observes no daylight saving time, so a fixed +09:00 offset
# equals Asia/Seoul and avoids depending on the OS time zone database (absent on Windows).
KST = timezone(timedelta(hours=9), "KST")

# Day of the following month on which a month's settlement becomes confirmable (spec 6.7).
CONFIRMABLE_DAY = 15


def _next_month_first_day(year: int, month: int) -> date:
    return date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)


def month_date_range(month: str) -> tuple[date, date]:
    """Half-open date range ``[first day of month, first day of next month)``."""
    validate_month(month)
    year, month_number = int(month[:4]), int(month[5:])
    return date(year, month_number, 1), _next_month_first_day(year, month_number)


def confirmable_at(month: str) -> datetime:
    """When ``month`` becomes confirmable: the 15th of the next month, 00:00 KST (spec 6.7)."""
    _, next_first = month_date_range(month)
    return datetime(next_first.year, next_first.month, CONFIRMABLE_DAY, tzinfo=KST)
