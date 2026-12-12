"""Issue #6: ``max_event_bonus`` extracted from ``resolve_rate`` and shared with /api/rates."""

import pytest

from app.domain.settlement_engine import EventInput, ProductInput, max_event_bonus

PRODUCT = ProductInput(id=1, pharma_id=10, base_rate_bp=1000)


def _event(
    event_id: int,
    start: str,
    end: str,
    bonus: int,
    pharma_id: int = 10,
    product_id: int | None = None,
) -> EventInput:
    return EventInput(
        id=event_id,
        pharma_id=pharma_id,
        product_id=product_id,
        start_month=start,
        end_month=end,
        bonus_rate_bp=bonus,
    )


def test_no_event_is_none() -> None:
    assert max_event_bonus(month="2026-11", product=PRODUCT, events=()) is None


def test_zero_bonus_event_is_zero_not_none() -> None:
    events = (_event(1, "2026-11", "2026-11", 0),)
    assert max_event_bonus(month="2026-11", product=PRODUCT, events=events) == 0


def test_largest_applicable_bonus_wins() -> None:
    events = (
        _event(1, "2026-10", "2026-11", 100),  # pharma-wide
        _event(2, "2026-11", "2026-11", 300, product_id=1),  # this product
        _event(3, "2026-11", "2026-11", 900, product_id=2),  # other product
        _event(4, "2026-11", "2026-11", 800, pharma_id=11),  # other pharma
        _event(5, "2026-12", "2027-01", 700),  # out of period
    )
    assert max_event_bonus(month="2026-11", product=PRODUCT, events=events) == 300


@pytest.mark.parametrize(
    ("month", "expected"),
    [("2026-09", None), ("2026-10", 200), ("2026-12", 200), ("2027-01", None)],
)
def test_period_is_inclusive_on_both_ends(month: str, expected: int | None) -> None:
    events = (_event(1, "2026-10", "2026-12", 200),)
    assert max_event_bonus(month=month, product=PRODUCT, events=events) == expected
