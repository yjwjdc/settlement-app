"""Issue #4: month helpers of the settlement domain (spec 6.0, 6.3, 10)."""

from datetime import date

import pytest

from app.domain.months import is_month_in_range, month_of, validate_month


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (date(2026, 9, 30), "2026-09"),
        (date(2026, 12, 1), "2026-12"),
        (date(2027, 1, 31), "2027-01"),
        (date(999, 5, 1), "0999-05"),
    ],
)
def test_month_of_formats_zero_padded_year_and_month(value: date, expected: str) -> None:
    assert month_of(value) == expected


@pytest.mark.parametrize("month", ["2026-01", "2026-12", "0001-01", "9999-12"])
def test_validate_month_accepts_yyyy_mm(month: str) -> None:
    assert validate_month(month) == month


@pytest.mark.parametrize(
    "month",
    ["2026-13", "2026-00", "2026-1", "26-11", "2026/11", "2026-11-01", "", " 2026-11", "abcd-ef"],
)
def test_validate_month_rejects_malformed_values(month: str) -> None:
    with pytest.raises(ValueError, match="YYYY-MM"):
        validate_month(month)


@pytest.mark.parametrize(
    ("month", "start", "end", "expected"),
    [
        # spec 10: start month = M and end month = M are included
        ("2026-11", "2026-11", "2026-12", True),
        ("2026-11", "2026-10", "2026-11", True),
        ("2026-11", "2026-11", "2026-11", True),
        ("2026-11", "2026-10", "2026-12", True),
        # one month outside the period is excluded
        ("2026-11", "2026-12", "2027-01", False),
        ("2026-11", "2026-09", "2026-10", False),
        # year boundary
        ("2027-01", "2026-12", "2027-01", True),
        ("2026-12", "2026-12", "2027-02", True),
        ("2026-11", "2026-12", "2027-02", False),
    ],
)
def test_is_month_in_range_includes_both_ends(
    month: str, start: str, end: str, expected: bool
) -> None:
    assert is_month_in_range(month, start, end) is expected
