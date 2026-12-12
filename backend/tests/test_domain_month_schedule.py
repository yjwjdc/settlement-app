"""Issue #5: month date range and confirmable time helpers (spec 6.0, 6.7, 10)."""

from datetime import date, datetime, timedelta

import pytest

from app.domain.months import KST, confirmable_at, month_date_range


@pytest.mark.parametrize(
    ("month", "start", "end"),
    [
        ("2026-11", date(2026, 11, 1), date(2026, 12, 1)),
        ("2026-12", date(2026, 12, 1), date(2027, 1, 1)),
        ("2028-02", date(2028, 2, 1), date(2028, 3, 1)),
    ],
)
def test_month_date_range_is_half_open(month: str, start: date, end: date) -> None:
    assert month_date_range(month) == (start, end)


@pytest.mark.parametrize(
    ("month", "expected"),
    [
        ("2026-11", datetime(2026, 12, 15, tzinfo=KST)),
        ("2026-12", datetime(2027, 1, 15, tzinfo=KST)),
    ],
)
def test_confirmable_at_is_next_month_15th_midnight_kst(month: str, expected: datetime) -> None:
    result = confirmable_at(month)

    assert result == expected
    assert result.utcoffset() == timedelta(hours=9)
    assert result.isoformat() == expected.isoformat()


@pytest.mark.parametrize("month", ["2026-13", "bad", ""])
def test_invalid_month_raises(month: str) -> None:
    with pytest.raises(ValueError, match="month"):
        month_date_range(month)
    with pytest.raises(ValueError, match="month"):
        confirmable_at(month)
