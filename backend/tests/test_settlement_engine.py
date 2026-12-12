"""Issue #4: pure settlement calculation engine (spec 6.1-6.6, 9 invariants 1-4, 10, 15).

Fixture world used by most tests (selected month ``M = 2026-11``):

- Pharma 1: company rate 40.00%, no minimum. Pharma 2: company rate 33.33%, no minimum.
- Products: 11 (pharma 1, base 10.00%), 12 (pharma 1, no base rate),
  21 (pharma 2, base 5.00%), 22 (pharma 2, no base rate)
- Dealers: 1 BUSINESS grade 1, 2 EMPLOYEE grade 2, 3 BUSINESS grade 2 (no lines)
"""

import ast
import subprocess
import sys
from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest

from app.domain.enums import ApprovalStatus, DealerType, LineStatus
from app.domain.settlement_engine import (
    DealerInput,
    EventInput,
    LineResult,
    PharmaInput,
    PrescriptionInput,
    ProductInput,
    SettlementInput,
    SettlementResult,
    SpecialRateInput,
    calculate_settlement,
    resolve_rate,
)

BACKEND_DIR = Path(__file__).resolve().parent.parent
DOMAIN_DIR = BACKEND_DIR / "app" / "domain"

M = "2026-11"
IN_M = date(2026, 11, 10)
OCT = date(2026, 10, 20)
DEC = date(2026, 12, 3)

APPROVED = ApprovalStatus.APPROVED
PENDING = ApprovalStatus.PENDING
REJECTED = ApprovalStatus.REJECTED

PHARMAS = (
    PharmaInput(id=1, company_rate_bp=4000, min_payout_amount=0),
    PharmaInput(id=2, company_rate_bp=3333, min_payout_amount=0),
)
PRODUCTS = (
    ProductInput(id=11, pharma_id=1, base_rate_bp=1000),
    ProductInput(id=12, pharma_id=1, base_rate_bp=None),
    ProductInput(id=21, pharma_id=2, base_rate_bp=500),
    ProductInput(id=22, pharma_id=2, base_rate_bp=None),
)
DEALERS = (
    DealerInput(id=1, dealer_type=DealerType.BUSINESS, grade_id=1),
    DealerInput(id=2, dealer_type=DealerType.EMPLOYEE, grade_id=2),
    DealerInput(id=3, dealer_type=DealerType.BUSINESS, grade_id=2),
)


def rx(
    line_id: int,
    *,
    dealer: int = 1,
    product: int = 11,
    prescribed: date = IN_M,
    submitted: date | None = None,
    quantity: int = 1,
    unit_price: int = 10_000,
    status: ApprovalStatus = APPROVED,
) -> PrescriptionInput:
    return PrescriptionInput(
        id=line_id,
        dealer_id=dealer,
        product_id=product,
        prescription_date=prescribed,
        submitted_date=submitted if submitted is not None else prescribed,
        quantity=quantity,
        unit_price=unit_price,
        approval_status=status,
    )


def calc(
    prescriptions: list[PrescriptionInput],
    *,
    month: str = M,
    pharmas: tuple[PharmaInput, ...] = PHARMAS,
    products: tuple[ProductInput, ...] = PRODUCTS,
    dealers: tuple[DealerInput, ...] = DEALERS,
    special_rates: tuple[SpecialRateInput, ...] = (),
    events: tuple[EventInput, ...] = (),
) -> SettlementResult:
    return calculate_settlement(
        SettlementInput(
            month=month,
            dealers=dealers,
            products=products,
            pharmas=pharmas,
            special_rates=special_rates,
            events=events,
            prescriptions=tuple(prescriptions),
        )
    )


def with_minimum(pharma_id: int, minimum: int) -> tuple[PharmaInput, ...]:
    return tuple(replace(p, min_payout_amount=minimum) if p.id == pharma_id else p for p in PHARMAS)


def line_of(result: SettlementResult, line_id: int) -> LineResult:
    matches = [line for line in result.lines if line.prescription_id == line_id]
    assert len(matches) == 1
    return matches[0]


def event(
    event_id: int,
    *,
    pharma: int = 1,
    product: int | None = None,
    start: str = M,
    end: str = M,
    bonus: int = 200,
) -> EventInput:
    return EventInput(
        id=event_id,
        pharma_id=pharma,
        product_id=product,
        start_month=start,
        end_month=end,
        bonus_rate_bp=bonus,
    )


# --- AC1: status priority (spec 6.1) ----------------------------------------------


@pytest.mark.parametrize(
    ("line", "minimum", "expected"),
    [
        # 1 NOT_APPROVED wins over every later condition
        (rx(1, status=PENDING, prescribed=OCT, submitted=IN_M, product=12), 10**9, "NOT_APPROVED"),
        (rx(1, status=REJECTED, prescribed=OCT, submitted=IN_M), 0, "NOT_APPROVED"),
        (rx(1, status=PENDING, product=12), 10**9, "NOT_APPROVED"),
        (rx(1, status=REJECTED), 0, "NOT_APPROVED"),
        (rx(1, status=PENDING), 10**9, "NOT_APPROVED"),
        # 2 OTHER_MONTH wins over NO_RATE / BELOW_MINIMUM
        (rx(1, prescribed=OCT, submitted=IN_M, product=12), 10**9, "OTHER_MONTH"),
        (rx(1, prescribed=OCT, submitted=IN_M), 10**9, "OTHER_MONTH"),
        (rx(1, prescribed=OCT, submitted=IN_M), 0, "OTHER_MONTH"),
        # 3 NO_RATE wins over BELOW_MINIMUM
        (rx(1, product=12), 10**9, "NO_RATE"),
        (rx(1, product=12), 0, "NO_RATE"),
        # 4 BELOW_MINIMUM
        (rx(1), 10**9, "BELOW_MINIMUM"),
        # 5 PAID
        (rx(1), 0, "PAID"),
    ],
)
def test_status_is_first_matching_condition_in_priority_order(
    line: PrescriptionInput, minimum: int, expected: str
) -> None:
    result = calc([line], pharmas=with_minimum(1, minimum))

    assert line_of(result, 1).status == LineStatus(expected)


@pytest.mark.parametrize("status", [LineStatus.NOT_APPROVED, LineStatus.OTHER_MONTH])
def test_not_approved_and_other_month_lines_have_no_rate_and_zero_amounts(
    status: LineStatus,
) -> None:
    line = (
        rx(1, status=PENDING)
        if status is LineStatus.NOT_APPROVED
        else rx(1, prescribed=OCT, submitted=IN_M)
    )
    result = calc([line], events=(event(1, start="2026-10", end="2026-11"),))
    got = line_of(result, 1)

    assert got.status is status
    assert got.applied_rate_bp is None
    assert got.payout == 0
    assert got.company_revenue == 0
    assert got.prescription_amount == 10_000


# --- line set selection (spec 6.1, AC13) ------------------------------------------


def test_line_set_is_prescription_month_m_plus_submitted_month_m_from_other_months() -> None:
    result = calc(
        [
            rx(1, prescribed=IN_M),  # prescription month M
            rx(2, prescribed=IN_M, submitted=DEC),  # prescribed in M, submitted later
            rx(3, prescribed=OCT, submitted=IN_M),  # submitted in M, other prescription month
            rx(4, prescribed=OCT, submitted=OCT),  # neither -> ignored
            rx(5, prescribed=DEC, submitted=DEC),  # neither -> ignored
            rx(6, prescribed=OCT, submitted=DEC),  # neither -> ignored
        ]
    )

    assert [line.prescription_id for line in result.lines] == [3, 1, 2]
    assert line_of(result, 1).status is LineStatus.PAID
    assert line_of(result, 2).status is LineStatus.PAID
    assert line_of(result, 3).status is LineStatus.OTHER_MONTH


def test_late_submitted_line_counts_in_its_prescription_month_only() -> None:
    late = rx(1, prescribed=IN_M, submitted=DEC, unit_price=50_000)

    november = calc([late], month="2026-11")
    december = calc([late], month="2026-12")

    assert line_of(november, 1).status is LineStatus.PAID
    assert line_of(november, 1).payout == 5_000
    assert november.dealers[0].gross_payout == 5_000
    assert line_of(december, 1).status is LineStatus.OTHER_MONTH
    assert line_of(december, 1).payout == 0
    assert december.dealers[0].gross_payout == 0
    assert december.dealers[0].prescription_total == 0
    assert december.dealers[0].company_revenue == 0


def test_other_month_lines_are_excluded_from_every_dealer_total() -> None:
    result = calc([rx(1, prescribed=OCT, submitted=IN_M, unit_price=999_999)])
    dealer = result.dealers[0]

    assert line_of(result, 1).status is LineStatus.OTHER_MONTH
    assert (
        dealer.prescription_total,
        dealer.gross_payout,
        dealer.income_tax,
        dealer.local_tax,
        dealer.net_payout,
        dealer.company_revenue,
    ) == (0, 0, 0, 0, 0, 0)


def test_line_result_carries_ids_and_months_for_snapshot_and_query() -> None:
    result = calc(
        [rx(7, dealer=2, product=21, prescribed=IN_M, submitted=DEC, quantity=3, unit_price=1_000)]
    )
    got = line_of(result, 7)

    assert (got.dealer_id, got.pharma_id, got.product_id) == (2, 2, 21)
    assert (got.prescription_month, got.submitted_month) == ("2026-11", "2026-12")
    assert got.prescription_amount == 3_000


# --- AC2: special rate vs base rate (spec 6.2) ------------------------------------


@pytest.mark.parametrize(
    ("product", "special_rates", "expected_status", "expected_rate"),
    [
        # special rate (pharma 1, grade 1) overrides the base rate
        (11, (SpecialRateInput(pharma_id=1, grade_id=1, rate_bp=1800),), "PAID", 1800),
        # special rate lower than base still wins
        (11, (SpecialRateInput(pharma_id=1, grade_id=1, rate_bp=300),), "PAID", 300),
        # special rate applies to products without a base rate
        (12, (SpecialRateInput(pharma_id=1, grade_id=1, rate_bp=1800),), "PAID", 1800),
        # base rate only
        (11, (), "PAID", 1000),
        # special rate of another grade / another pharma does not apply
        (11, (SpecialRateInput(pharma_id=1, grade_id=2, rate_bp=1800),), "PAID", 1000),
        (11, (SpecialRateInput(pharma_id=2, grade_id=1, rate_bp=1800),), "PAID", 1000),
        # neither special nor base rate -> NO_RATE
        (12, (), "NO_RATE", None),
        (12, (SpecialRateInput(pharma_id=1, grade_id=2, rate_bp=1800),), "NO_RATE", None),
    ],
)
def test_special_rate_overrides_base_rate_and_missing_both_is_no_rate(
    product: int,
    special_rates: tuple[SpecialRateInput, ...],
    expected_status: str,
    expected_rate: int | None,
) -> None:
    result = calc([rx(1, product=product, unit_price=10_000)], special_rates=special_rates)
    got = line_of(result, 1)

    assert got.status == LineStatus(expected_status)
    assert got.applied_rate_bp == expected_rate
    expected_payout = 0 if expected_rate is None else 10_000 * expected_rate // 10_000
    assert got.payout == expected_payout


def test_no_rate_ignores_matching_events() -> None:
    events = (event(1, product=12, bonus=500), event(2, bonus=300))
    result = calc([rx(1, product=12)], events=events)
    got = line_of(result, 1)

    assert got.status is LineStatus.NO_RATE
    assert got.applied_rate_bp is None
    assert got.payout == 0


def test_special_rate_zero_percent_is_paid_with_zero_payout() -> None:
    result = calc(
        [rx(1, unit_price=10_000)],
        special_rates=(SpecialRateInput(pharma_id=1, grade_id=1, rate_bp=0),),
    )
    got = line_of(result, 1)

    assert got.status is LineStatus.PAID
    assert got.applied_rate_bp == 0
    assert got.payout == 0


def test_zero_unit_price_is_paid_with_zero_payout() -> None:
    result = calc([rx(1, unit_price=0)])
    got = line_of(result, 1)

    assert got.status is LineStatus.PAID
    assert got.prescription_amount == 0
    assert got.applied_rate_bp == 1000
    assert got.payout == 0
    assert got.company_revenue == 0


# --- AC3: events (spec 6.3, 10) ---------------------------------------------------


@pytest.mark.parametrize(
    ("events", "expected_rate"),
    [
        ((event(1, start="2026-11", end="2027-01", bonus=200),), 1200),  # start = M
        ((event(1, start="2026-09", end="2026-11", bonus=200),), 1200),  # end = M
        ((event(1, start="2026-11", end="2026-11", bonus=200),), 1200),  # start = end = M
        ((event(1, start="2026-12", end="2027-01", bonus=200),), 1000),  # starts M+1
        ((event(1, start="2026-09", end="2026-10", bonus=200),), 1000),  # ended M-1
        ((event(1, pharma=2, bonus=200),), 1000),  # other pharma
        ((event(1, product=12, bonus=200),), 1000),  # other product of the same pharma
        ((event(1, product=11, bonus=200),), 1200),  # product-specific event
        # product event + pharma event -> only the larger single bonus
        ((event(1, bonus=200), event(2, product=11, bonus=500)), 1500),
        ((event(1, bonus=700), event(2, product=11, bonus=500)), 1700),
        # several pharma-wide events -> max, never summed
        ((event(1, bonus=200), event(2, bonus=300), event(3, bonus=100)), 1300),
        # out-of-period larger event does not win
        ((event(1, bonus=200), event(2, start="2026-12", end="2026-12", bonus=900)), 1200),
        # 0%p event is harmless
        ((event(1, bonus=0),), 1000),
    ],
)
def test_event_bonus_is_single_max_within_inclusive_period(
    events: tuple[EventInput, ...], expected_rate: int
) -> None:
    result = calc([rx(1, product=11, unit_price=10_000)], events=events)
    got = line_of(result, 1)

    assert got.status is LineStatus.PAID
    assert got.applied_rate_bp == expected_rate
    assert got.payout == 10_000 * expected_rate // 10_000


def test_event_bonus_is_added_on_top_of_special_rate() -> None:
    result = calc(
        [rx(1, unit_price=10_000)],
        special_rates=(SpecialRateInput(pharma_id=1, grade_id=1, rate_bp=1800),),
        events=(event(1, bonus=250),),
    )

    assert line_of(result, 1).applied_rate_bp == 2050
    assert line_of(result, 1).payout == 2_050


def test_event_period_is_judged_against_selected_month_across_year_boundary() -> None:
    january = date(2027, 1, 5)
    result = calc(
        [rx(1, prescribed=january, unit_price=10_000)],
        month="2027-01",
        events=(event(1, start="2026-12", end="2027-01", bonus=300),),
    )

    assert line_of(result, 1).applied_rate_bp == 1300


# --- AC4: per-line flooring then sum (spec 6.2, invariant 2) -----------------------


def test_payout_is_floored_per_line_before_summing() -> None:
    # 999 * 12.50% = 124.875 -> 124 per line; two lines -> 248 (floor of the sum would be 249)
    result = calc(
        [rx(1, unit_price=999), rx(2, unit_price=999)],
        special_rates=(SpecialRateInput(pharma_id=1, grade_id=1, rate_bp=1250),),
    )

    assert line_of(result, 1).payout == 124
    assert line_of(result, 2).payout == 124
    assert result.dealers[0].gross_payout == 248
    assert (999 + 999) * 1250 // 10_000 == 249  # the value we must NOT produce


@pytest.mark.parametrize(
    ("quantity", "unit_price", "rate_bp", "expected"),
    [
        (1, 1, 9999, 0),
        (3, 3333, 1, 0),  # 9999 * 0.01% = 0.9999
        (7, 1_234, 1_234, 1_065),  # 8638 * 12.34% = 1065.9292
        (1, 10_000, 1, 1),
        (123, 456_789, 2_345, 13_175_393),  # 56,185,047 * 23.45% = 13,175,393.5215
    ],
)
def test_line_payout_uses_integer_floor(
    quantity: int, unit_price: int, rate_bp: int, expected: int
) -> None:
    result = calc(
        [rx(1, quantity=quantity, unit_price=unit_price)],
        special_rates=(SpecialRateInput(pharma_id=1, grade_id=1, rate_bp=rate_bp),),
    )

    assert line_of(result, 1).payout == expected


def test_large_amounts_stay_exact() -> None:
    amount = 10**15 + 7
    result = calc(
        [rx(1, quantity=1, unit_price=amount)],
        special_rates=(SpecialRateInput(pharma_id=1, grade_id=1, rate_bp=3333),),
    )

    assert line_of(result, 1).payout == amount * 3333 // 10_000
    assert line_of(result, 1).company_revenue == amount * 4000 // 10_000


# --- AC5: minimum payout threshold (spec 6.4) -------------------------------------


@pytest.mark.parametrize(
    ("minimum", "expected"),
    [
        (30_000, "PAID"),  # total == minimum -> paid
        (30_001, "BELOW_MINIMUM"),  # total == minimum - 1 -> below
        (29_999, "PAID"),
        (0, "PAID"),  # 0 means no threshold
    ],
)
def test_minimum_threshold_boundary(minimum: int, expected: str) -> None:
    result = calc(
        [rx(1, unit_price=10_000), rx(2, unit_price=20_000)],
        pharmas=with_minimum(1, minimum),
    )

    for line_id in (1, 2):
        assert line_of(result, line_id).status == LineStatus(expected)
    expected_gross = 3_000 if expected == "PAID" else 0
    assert result.dealers[0].gross_payout == expected_gross


def test_below_minimum_lines_keep_rate_but_pay_zero() -> None:
    result = calc(
        [rx(1, unit_price=10_000)],
        pharmas=with_minimum(1, 10_001),
        events=(event(1, bonus=200),),
    )
    got = line_of(result, 1)

    assert got.status is LineStatus.BELOW_MINIMUM
    assert got.applied_rate_bp == 1200
    assert got.payout == 0
    # company revenue is independent of the threshold (spec 6.6)
    assert got.company_revenue == 4_000


def test_no_rate_lines_count_toward_minimum_total_and_stay_no_rate() -> None:
    # rated 60,000 + no-rate 40,000 = 100,000 == minimum -> rated line is paid
    result = calc(
        [rx(1, product=11, unit_price=60_000), rx(2, product=12, unit_price=40_000)],
        pharmas=with_minimum(1, 100_000),
    )

    assert line_of(result, 1).status is LineStatus.PAID
    assert line_of(result, 1).payout == 6_000
    assert line_of(result, 2).status is LineStatus.NO_RATE


def test_no_rate_lines_stay_no_rate_when_group_is_below_minimum() -> None:
    result = calc(
        [rx(1, product=11, unit_price=60_000), rx(2, product=12, unit_price=39_999)],
        pharmas=with_minimum(1, 100_000),
    )

    assert line_of(result, 1).status is LineStatus.BELOW_MINIMUM
    assert line_of(result, 2).status is LineStatus.NO_RATE


@pytest.mark.parametrize(
    "excluded",
    [
        rx(9, unit_price=50_000, status=PENDING),
        rx(9, unit_price=50_000, status=REJECTED),
        rx(9, unit_price=50_000, prescribed=OCT, submitted=IN_M),
        rx(9, unit_price=50_000, dealer=2),  # other dealer, same pharma
        rx(9, unit_price=50_000, product=21),  # same dealer, other pharma
    ],
)
def test_minimum_total_counts_only_approved_month_m_lines_of_same_dealer_and_pharma(
    excluded: PrescriptionInput,
) -> None:
    result = calc([rx(1, unit_price=60_000), excluded], pharmas=with_minimum(1, 100_000))

    assert line_of(result, 1).status is LineStatus.BELOW_MINIMUM


def test_minimum_is_evaluated_per_dealer_and_pharma_group() -> None:
    pharmas = (
        PharmaInput(id=1, company_rate_bp=4000, min_payout_amount=50_000),
        PharmaInput(id=2, company_rate_bp=3333, min_payout_amount=50_000),
    )
    result = calc(
        [
            rx(1, dealer=1, product=11, unit_price=50_000),  # dealer 1 / pharma 1: 50,000
            rx(2, dealer=1, product=21, unit_price=49_999),  # dealer 1 / pharma 2: below
            rx(3, dealer=2, product=11, unit_price=49_999),  # dealer 2 / pharma 1: below
            rx(4, dealer=2, product=21, unit_price=30_000),  # dealer 2 / pharma 2: 30k+20k
            rx(5, dealer=2, product=22, unit_price=20_000),  # NO_RATE counted
        ],
        pharmas=pharmas,
    )

    assert line_of(result, 1).status is LineStatus.PAID
    assert line_of(result, 2).status is LineStatus.BELOW_MINIMUM
    assert line_of(result, 3).status is LineStatus.BELOW_MINIMUM
    assert line_of(result, 4).status is LineStatus.PAID
    assert line_of(result, 5).status is LineStatus.NO_RATE


# --- AC6: withholding tax (spec 6.5) ----------------------------------------------


@pytest.mark.parametrize(
    ("gross_source_amount", "gross", "income_tax", "local_tax", "net"),
    [
        # rate 100.00% so gross == amount
        (123_456, 123_456, 3_703, 370, 119_383),  # 3703.68 -> 3703, 370.3 -> 370
        (33, 33, 0, 0, 33),  # 0.99 -> 0
        (34, 34, 1, 0, 33),  # 1.02 -> 1, 0.1 -> 0
        (333, 333, 9, 0, 324),  # 9.99 -> 9, 0.9 -> 0
        (334, 334, 10, 1, 323),
        (1_000_000, 1_000_000, 30_000, 3_000, 967_000),
        (0, 0, 0, 0, 0),
    ],
)
def test_business_dealer_withholding_is_floored(
    gross_source_amount: int, gross: int, income_tax: int, local_tax: int, net: int
) -> None:
    result = calc(
        [rx(1, dealer=1, unit_price=gross_source_amount)],
        special_rates=(SpecialRateInput(pharma_id=1, grade_id=1, rate_bp=10_000),),
    )
    dealer = result.dealers[0]

    assert dealer.dealer_id == 1
    assert dealer.dealer_type is DealerType.BUSINESS
    assert (dealer.gross_payout, dealer.income_tax, dealer.local_tax, dealer.net_payout) == (
        gross,
        income_tax,
        local_tax,
        net,
    )


def test_employee_dealer_has_no_withholding() -> None:
    result = calc(
        [rx(1, dealer=2, unit_price=123_456)],
        special_rates=(SpecialRateInput(pharma_id=1, grade_id=2, rate_bp=10_000),),
    )
    dealer = next(d for d in result.dealers if d.dealer_id == 2)

    assert dealer.dealer_type is DealerType.EMPLOYEE
    assert (dealer.gross_payout, dealer.income_tax, dealer.local_tax, dealer.net_payout) == (
        123_456,
        0,
        0,
        123_456,
    )


def test_withholding_is_applied_to_the_dealer_sum_not_per_line() -> None:
    # 50 + 50 -> gross 100 -> income tax 3 (taxing per line would give 1 + 1 = 2)
    result = calc(
        [rx(1, unit_price=50), rx(2, unit_price=50)],
        special_rates=(SpecialRateInput(pharma_id=1, grade_id=1, rate_bp=10_000),),
    )

    assert result.dealers[0].income_tax == 3


# --- company revenue (spec 6.6) ---------------------------------------------------


def test_company_revenue_covers_approved_month_m_lines_regardless_of_rate_or_minimum() -> None:
    result = calc(
        [
            rx(1, product=11, unit_price=999),  # PAID         -> 999 * 40% = 399.6 -> 399
            rx(2, product=12, unit_price=1_001),  # NO_RATE    -> 400.4 -> 400
            rx(3, product=21, unit_price=999),  # pharma 2 (33.33%) -> 332.9667 -> 332
            rx(4, product=11, unit_price=5_000, status=PENDING),  # 0
            rx(5, product=11, unit_price=5_000, prescribed=OCT, submitted=IN_M),  # 0
        ],
        pharmas=(
            PharmaInput(id=1, company_rate_bp=4000, min_payout_amount=0),
            PharmaInput(id=2, company_rate_bp=3333, min_payout_amount=10**9),  # BELOW_MINIMUM
        ),
    )

    assert line_of(result, 3).status is LineStatus.BELOW_MINIMUM
    assert [line_of(result, i).company_revenue for i in (1, 2, 3, 4, 5)] == [399, 400, 332, 0, 0]
    assert result.dealers[0].company_revenue == 399 + 400 + 332
    assert result.totals.company_revenue == 399 + 400 + 332


# --- dealer rows, prescription total, totals, ordering -----------------------------


def test_prescription_total_is_approved_month_m_amount_including_unpaid_statuses() -> None:
    result = calc(
        [
            rx(1, product=11, unit_price=10_000),  # PAID
            rx(2, product=12, unit_price=20_000),  # NO_RATE
            rx(3, product=21, unit_price=40_000),  # BELOW_MINIMUM
            rx(4, product=11, unit_price=80_000, status=PENDING),
            rx(5, product=11, unit_price=160_000, prescribed=OCT, submitted=IN_M),
        ],
        pharmas=(PHARMAS[0], replace(PHARMAS[1], min_payout_amount=10**9)),
    )

    assert result.dealers[0].prescription_total == 70_000


def test_dealers_without_lines_get_zero_rows_sorted_by_id() -> None:
    result = calc(
        [rx(1, dealer=2, unit_price=10_000)], dealers=(DEALERS[2], DEALERS[0], DEALERS[1])
    )

    assert [d.dealer_id for d in result.dealers] == [1, 2, 3]
    for dealer_id in (1, 3):
        row = next(d for d in result.dealers if d.dealer_id == dealer_id)
        assert row.dealer_type is DealerType.BUSINESS
        assert (
            row.prescription_total,
            row.gross_payout,
            row.income_tax,
            row.local_tax,
            row.net_payout,
            row.company_revenue,
        ) == (0, 0, 0, 0, 0, 0)


def test_empty_month_returns_zero_rows_and_zero_totals() -> None:
    result = calc([rx(1, prescribed=OCT)], month="2027-03")

    assert result.month == "2027-03"
    assert result.lines == ()
    assert len(result.dealers) == len(DEALERS)
    assert all(d.gross_payout == 0 and d.net_payout == 0 for d in result.dealers)
    totals = result.totals
    assert (
        totals.prescription_total,
        totals.gross_payout,
        totals.income_tax,
        totals.local_tax,
        totals.net_payout,
        totals.company_revenue,
    ) == (0, 0, 0, 0, 0, 0)


def test_lines_are_ordered_by_prescription_month_dealer_and_id() -> None:
    result = calc(
        [
            rx(30, dealer=2),
            rx(10, dealer=2),
            rx(20, dealer=1),
            rx(5, dealer=2, prescribed=OCT, submitted=IN_M),
            rx(40, dealer=1, prescribed=OCT, submitted=IN_M),
        ]
    )

    assert [line.prescription_id for line in result.lines] == [40, 5, 20, 10, 30]


def test_result_is_independent_of_input_order() -> None:
    lines = [
        rx(1, dealer=1, unit_price=12_345),
        rx(2, dealer=2, product=21, unit_price=67_890),
        rx(3, dealer=1, product=12, unit_price=5_000),
        rx(4, dealer=2, prescribed=OCT, submitted=IN_M),
    ]
    events = (event(1, bonus=100), event(2, product=11, bonus=300))

    forward = calc(lines, events=events)
    backward = calc(
        list(reversed(lines)), events=tuple(reversed(events)), dealers=tuple(reversed(DEALERS))
    )

    assert forward == backward


def test_totals_are_sums_of_dealer_rows() -> None:
    result = calc(
        [
            rx(1, dealer=1, unit_price=123_456),
            rx(2, dealer=2, unit_price=654_321),
            rx(3, dealer=1, product=21, unit_price=77_777),
        ],
        events=(event(1, bonus=150),),
    )
    totals = result.totals

    for field in (
        "prescription_total",
        "gross_payout",
        "income_tax",
        "local_tax",
        "net_payout",
        "company_revenue",
    ):
        assert getattr(totals, field) == sum(getattr(d, field) for d in result.dealers), field


# --- invariants 1-4 (spec 9) on a mixed scenario ----------------------------------


def _mixed_scenario() -> SettlementResult:
    return calc(
        [
            rx(1, dealer=1, product=11, quantity=3, unit_price=33_333),
            rx(2, dealer=1, product=22, quantity=2, unit_price=10_000),
            rx(3, dealer=1, product=21, quantity=1, unit_price=12_345),
            rx(4, dealer=1, product=11, status=PENDING),
            rx(5, dealer=2, product=11, quantity=7, unit_price=9_999),
            rx(6, dealer=2, product=21, quantity=1, unit_price=999),
            rx(7, dealer=2, product=22, prescribed=OCT, submitted=IN_M),
            rx(8, dealer=2, product=21, status=REJECTED),
        ],
        pharmas=(PHARMAS[0], replace(PHARMAS[1], min_payout_amount=5_000)),
        special_rates=(SpecialRateInput(pharma_id=1, grade_id=1, rate_bp=1_234),),
        events=(event(1, bonus=111), event(2, pharma=2, product=21, bonus=222)),
    )


def test_mixed_scenario_produces_every_status() -> None:
    statuses = {line.status for line in _mixed_scenario().lines}

    assert statuses == set(LineStatus)


def test_invariant_1_non_paid_lines_pay_zero() -> None:
    for line in _mixed_scenario().lines:
        if line.status is not LineStatus.PAID:
            assert line.payout == 0, line


def test_invariant_2_paid_payout_is_integer_floor_of_amount_times_rate() -> None:
    for line in _mixed_scenario().lines:
        if line.status is LineStatus.PAID:
            assert line.applied_rate_bp is not None
            assert line.payout == line.prescription_amount * line.applied_rate_bp // 10_000
            assert isinstance(line.payout, int)


def test_invariant_3_gross_is_sum_of_paid_line_payouts() -> None:
    result = _mixed_scenario()

    for dealer in result.dealers:
        paid = [
            line.payout
            for line in result.lines
            if line.dealer_id == dealer.dealer_id and line.status is LineStatus.PAID
        ]
        assert dealer.gross_payout == sum(paid)
    assert result.dealers[0].gross_payout > 0
    assert result.dealers[1].gross_payout > 0


def test_invariant_4_net_is_gross_minus_taxes_and_employees_pay_no_tax() -> None:
    for dealer in _mixed_scenario().dealers:
        assert dealer.net_payout == dealer.gross_payout - dealer.income_tax - dealer.local_tax
        if dealer.dealer_type is DealerType.EMPLOYEE:
            assert (dealer.income_tax, dealer.local_tax) == (0, 0)
        else:
            assert dealer.income_tax == dealer.gross_payout * 3 // 100
            assert dealer.local_tax == dealer.income_tax // 10


def test_mixed_scenario_expected_values() -> None:
    result = _mixed_scenario()

    # line 1: 99,999 * (12.34% + 1.11%) = 13,449.8655 -> 13,449
    assert (line_of(result, 1).status, line_of(result, 1).applied_rate_bp) == (
        LineStatus.PAID,
        1_345,
    )
    assert line_of(result, 1).payout == 13_449
    assert line_of(result, 2).status is LineStatus.NO_RATE
    # line 3: dealer 1 / pharma 2 total 12,345 >= 5,000 -> 12,345 * 7.22% = 891.309 -> 891
    assert (line_of(result, 3).status, line_of(result, 3).payout) == (LineStatus.PAID, 891)
    assert line_of(result, 4).status is LineStatus.NOT_APPROVED
    # line 5: grade 2 -> base 10% + 1.11% = 11.11%; 69,993 * 11.11% = 7776.2223 -> 7,776
    assert (line_of(result, 5).applied_rate_bp, line_of(result, 5).payout) == (1_111, 7_776)
    # line 6: dealer 2 / pharma 2 approved M total = 999 < 5,000
    assert line_of(result, 6).status is LineStatus.BELOW_MINIMUM
    assert line_of(result, 7).status is LineStatus.OTHER_MONTH
    assert line_of(result, 8).status is LineStatus.NOT_APPROVED

    d1, d2, d3 = result.dealers
    assert (d1.prescription_total, d1.gross_payout, d1.income_tax, d1.local_tax, d1.net_payout) == (
        132_344,
        14_340,
        430,
        43,
        13_867,
    )
    assert (d2.prescription_total, d2.gross_payout, d2.net_payout) == (70_992, 7_776, 7_776)
    assert d3.gross_payout == 0


# --- rate resolution helper (shared with the rate query in #5) -------------------


def test_resolve_rate_reports_components_and_applied_rate() -> None:
    breakdown = resolve_rate(
        month=M,
        dealer=DEALERS[0],
        product=PRODUCTS[0],
        special_rates=(SpecialRateInput(pharma_id=1, grade_id=1, rate_bp=1800),),
        events=(event(1, bonus=200), event(2, product=11, bonus=300)),
    )

    assert breakdown.base_rate_bp == 1000
    assert breakdown.special_rate_bp == 1800
    assert breakdown.event_bonus_bp == 300
    assert breakdown.applied_rate_bp == 2100


def test_resolve_rate_without_any_rate_has_no_applied_rate() -> None:
    breakdown = resolve_rate(
        month=M,
        dealer=DEALERS[0],
        product=PRODUCTS[1],
        special_rates=(),
        events=(event(1, bonus=200),),
    )

    assert breakdown.base_rate_bp is None
    assert breakdown.special_rate_bp is None
    assert breakdown.event_bonus_bp == 200
    assert breakdown.applied_rate_bp is None


def test_resolve_rate_without_events_has_zero_bonus() -> None:
    breakdown = resolve_rate(
        month=M, dealer=DEALERS[1], product=PRODUCTS[2], special_rates=(), events=()
    )

    assert (breakdown.event_bonus_bp, breakdown.applied_rate_bp) == (0, 500)


# --- input validation -------------------------------------------------------------


@pytest.mark.parametrize("month", ["2026-13", "2026-1", "202611", ""])
def test_invalid_month_is_rejected(month: str) -> None:
    with pytest.raises(ValueError, match="YYYY-MM"):
        calc([], month=month)


@pytest.mark.parametrize(
    "line",
    [rx(1, dealer=99), rx(1, product=99)],
)
def test_line_referencing_unknown_master_data_is_rejected(line: PrescriptionInput) -> None:
    with pytest.raises(ValueError, match="unknown"):
        calc([line])


def test_line_of_unknown_pharma_is_rejected() -> None:
    with pytest.raises(ValueError, match="unknown"):
        calc([rx(1)], pharmas=(PHARMAS[1],))


def test_unknown_references_on_ignored_lines_do_not_matter() -> None:
    result = calc([rx(1, dealer=99, prescribed=OCT, submitted=OCT)])

    assert result.lines == ()


# --- purity: no DB / HTTP dependency, no floating point ---------------------------


def test_engine_does_not_import_sqlalchemy_or_fastapi() -> None:
    code = (
        "import sys\n"
        "import app.domain.settlement_engine, app.domain.months, app.domain.enums\n"
        "bad = sorted(m for m in sys.modules if m.split('.')[0] in "
        "{'sqlalchemy', 'fastapi', 'starlette', 'pydantic', 'alembic'} "
        "or m in {'app.models', 'app.db', 'app.main'})\n"
        "print(','.join(bad))\n"
    )
    completed = subprocess.run(  # noqa: S603 - fixed interpreter and code
        [sys.executable, "-c", code],
        cwd=BACKEND_DIR,
        capture_output=True,
        text=True,
        check=True,
    )

    assert completed.stdout.strip() == ""


@pytest.mark.parametrize("path", sorted(DOMAIN_DIR.glob("*.py")), ids=lambda p: p.name)
def test_domain_code_has_no_floating_point_or_true_division(path: Path) -> None:
    tree = ast.parse(path.read_text(encoding="utf-8"))

    for node in ast.walk(tree):
        assert not (isinstance(node, ast.Constant) and isinstance(node.value, float)), path
        if isinstance(node, ast.BinOp | ast.AugAssign):
            assert not isinstance(node.op, ast.Div | ast.Pow), (path, node.lineno)
        if isinstance(node, ast.Name):
            assert node.id not in {"float", "Decimal", "round"}, (path, node.lineno)
        if isinstance(node, ast.Attribute):
            assert node.attr not in {"floor", "ceil"}, (path, node.lineno)


def test_domain_package_has_modules_to_check() -> None:
    names = {p.name for p in DOMAIN_DIR.glob("*.py")}

    assert {"settlement_engine.py", "months.py", "enums.py"} <= names
