"""QA tests for Issue #4 (settlement engine): requirement-based gap coverage.

Spec: docs/specs/settlement.md 6.0-6.6, 9 (invariants 1-4), 10, 15 (AC1-AC6, AC13).
The randomized test uses a fixed seed (SEED) so failures are reproducible.
"""

import random
from datetime import date

import pytest

from app.domain.enums import ApprovalStatus, DealerType, LineStatus
from app.domain.settlement_engine import (
    DealerInput,
    EventInput,
    PharmaInput,
    PrescriptionInput,
    ProductInput,
    SettlementInput,
    SpecialRateInput,
    calculate_settlement,
)

SEED = 20261212
APPROVED = ApprovalStatus.APPROVED
PENDING = ApprovalStatus.PENDING
REJECTED = ApprovalStatus.REJECTED
BUSINESS = DealerType.BUSINESS
EMPLOYEE = DealerType.EMPLOYEE


def rx(
    line_id: int,
    *,
    dealer: int,
    product: int,
    prescribed: date,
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


def build(
    month: str,
    *,
    dealers: tuple[DealerInput, ...],
    products: tuple[ProductInput, ...],
    pharmas: tuple[PharmaInput, ...],
    prescriptions: tuple[PrescriptionInput, ...],
    special_rates: tuple[SpecialRateInput, ...] = (),
    events: tuple[EventInput, ...] = (),
) -> SettlementInput:
    return SettlementInput(
        month=month,
        dealers=dealers,
        products=products,
        pharmas=pharmas,
        special_rates=special_rates,
        events=events,
        prescriptions=prescriptions,
    )


# --- combined realistic scenario (hand-computed from the spec) -----------------------


def test_combined_realistic_scenario_hand_computed() -> None:
    pharmas = (
        PharmaInput(id=1, company_rate_bp=4000, min_payout_amount=50_000),
        PharmaInput(id=2, company_rate_bp=2500, min_payout_amount=0),
    )
    products = (
        ProductInput(id=11, pharma_id=1, base_rate_bp=1000),
        ProductInput(id=12, pharma_id=1, base_rate_bp=None),
        ProductInput(id=21, pharma_id=2, base_rate_bp=500),
    )
    dealers = (
        DealerInput(id=1, dealer_type=BUSINESS, grade_id=1),
        DealerInput(id=2, dealer_type=EMPLOYEE, grade_id=2),
        DealerInput(id=3, dealer_type=BUSINESS, grade_id=2),
        DealerInput(id=4, dealer_type=BUSINESS, grade_id=1),
    )
    special = (SpecialRateInput(pharma_id=2, grade_id=2, rate_bp=800),)
    events = (
        EventInput(1, 1, None, "2026-11", "2026-11", 200),
        EventInput(2, 1, 11, "2026-10", "2026-12", 500),
        EventInput(3, 2, 21, "2026-11", "2027-02", 100),
    )
    nov, octo, dec = date(2026, 11, 10), date(2026, 10, 20), date(2026, 12, 3)
    prescriptions = (
        rx(1, dealer=1, product=11, prescribed=nov, quantity=3, unit_price=20_000),
        rx(2, dealer=1, product=12, prescribed=nov, quantity=1, unit_price=7_777),
        rx(3, dealer=1, product=21, prescribed=nov, quantity=7, unit_price=1_234),
        rx(4, dealer=2, product=11, prescribed=nov, quantity=1, unit_price=30_000),
        rx(5, dealer=2, product=11, prescribed=nov, quantity=1, unit_price=10_000),
        rx(6, dealer=2, product=21, prescribed=nov, quantity=10, unit_price=999),
        rx(7, dealer=1, product=11, prescribed=octo, submitted=date(2026, 11, 5)),
        rx(8, dealer=3, product=11, prescribed=dec, submitted=date(2026, 11, 30)),
        rx(9, dealer=3, product=11, prescribed=octo, submitted=date(2026, 11, 2), status=PENDING),
        rx(10, dealer=1, product=11, prescribed=nov, status=PENDING),
        rx(11, dealer=1, product=11, prescribed=octo),  # not in the line set at all
    )
    result = calculate_settlement(
        build(
            "2026-11",
            dealers=dealers,
            products=products,
            pharmas=pharmas,
            special_rates=special,
            events=events,
            prescriptions=prescriptions,
        )
    )

    by_id = {r.prescription_id: r for r in result.lines}
    assert set(by_id) == set(range(1, 11))  # line 11 excluded
    expected = {
        # id: (status, applied_rate_bp, payout, company_revenue)
        1: (LineStatus.PAID, 1500, 9000, 24000),
        2: (LineStatus.NO_RATE, None, 0, 3110),
        3: (LineStatus.PAID, 600, 518, 2159),
        4: (LineStatus.BELOW_MINIMUM, 1500, 0, 12000),
        5: (LineStatus.BELOW_MINIMUM, 1500, 0, 4000),
        6: (LineStatus.PAID, 900, 899, 2497),
        7: (LineStatus.OTHER_MONTH, None, 0, 0),
        8: (LineStatus.OTHER_MONTH, None, 0, 0),
        9: (LineStatus.NOT_APPROVED, None, 0, 0),
        10: (LineStatus.NOT_APPROVED, None, 0, 0),
    }
    for line_id, (status, rate, payout, revenue) in expected.items():
        got = by_id[line_id]
        assert (got.status, got.applied_rate_bp, got.payout, got.company_revenue) == (
            status,
            rate,
            payout,
            revenue,
        ), line_id

    rows = {d.dealer_id: d for d in result.dealers}
    assert [d.dealer_id for d in result.dealers] == [1, 2, 3, 4]
    d1, d2 = rows[1], rows[2]
    assert (d1.prescription_total, d1.gross_payout) == (76_415, 9_518)
    assert (d1.income_tax, d1.local_tax, d1.net_payout) == (285, 28, 9_205)
    assert d1.company_revenue == 29_269
    assert (d2.prescription_total, d2.gross_payout) == (49_990, 899)
    assert (d2.income_tax, d2.local_tax, d2.net_payout) == (0, 0, 899)
    assert d2.company_revenue == 18_497
    for empty in (rows[3], rows[4]):
        assert (empty.prescription_total, empty.gross_payout, empty.net_payout) == (0, 0, 0)
        assert empty.company_revenue == 0

    t = result.totals
    assert (t.prescription_total, t.gross_payout) == (126_405, 10_417)
    assert (t.income_tax, t.local_tax, t.net_payout) == (285, 28, 10_104)
    assert t.company_revenue == 47_766


# --- minimum threshold grouping --------------------------------------------------------

MIN_PHARMAS = (
    PharmaInput(id=1, company_rate_bp=1000, min_payout_amount=50_000),
    PharmaInput(id=2, company_rate_bp=1000, min_payout_amount=50_000),
)
MIN_PRODUCTS = (
    ProductInput(id=11, pharma_id=1, base_rate_bp=1000),
    ProductInput(id=21, pharma_id=2, base_rate_bp=1000),
)
MIN_DEALERS = (
    DealerInput(id=1, dealer_type=EMPLOYEE, grade_id=1),
    DealerInput(id=2, dealer_type=EMPLOYEE, grade_id=1),
)
NOV = date(2026, 11, 10)


def _min_run(*lines: PrescriptionInput) -> dict[int, LineStatus]:
    result = calculate_settlement(
        build(
            "2026-11",
            dealers=MIN_DEALERS,
            products=MIN_PRODUCTS,
            pharmas=MIN_PHARMAS,
            prescriptions=lines,
        )
    )
    return {r.prescription_id: r.status for r in result.lines}


def test_minimum_not_pooled_across_pharmas_for_same_dealer() -> None:
    st = _min_run(
        rx(1, dealer=1, product=11, prescribed=NOV, unit_price=30_000),
        rx(2, dealer=1, product=21, prescribed=NOV, unit_price=30_000),
    )
    assert st == {1: LineStatus.BELOW_MINIMUM, 2: LineStatus.BELOW_MINIMUM}


def test_minimum_not_pooled_across_dealers_for_same_pharma() -> None:
    st = _min_run(
        rx(1, dealer=1, product=11, prescribed=NOV, unit_price=30_000),
        rx(2, dealer=2, product=11, prescribed=NOV, unit_price=30_000),
    )
    assert st == {1: LineStatus.BELOW_MINIMUM, 2: LineStatus.BELOW_MINIMUM}


def test_minimum_groups_are_independent_one_pays_one_below() -> None:
    st = _min_run(
        rx(1, dealer=1, product=11, prescribed=NOV, unit_price=50_000),  # == threshold
        rx(2, dealer=1, product=21, prescribed=NOV, unit_price=49_999),  # just under
        rx(3, dealer=2, product=11, prescribed=NOV, unit_price=49_999),
    )
    assert st == {1: LineStatus.PAID, 2: LineStatus.BELOW_MINIMUM, 3: LineStatus.BELOW_MINIMUM}


def test_minimum_ignores_other_month_and_unapproved_amounts() -> None:
    st = _min_run(
        rx(1, dealer=1, product=11, prescribed=NOV, unit_price=30_000),
        rx(2, dealer=1, product=11, prescribed=date(2026, 10, 5), submitted=NOV, unit_price=30_000),
        rx(3, dealer=1, product=11, prescribed=NOV, unit_price=30_000, status=REJECTED),
    )
    assert st[1] is LineStatus.BELOW_MINIMUM
    assert st[2] is LineStatus.OTHER_MONTH
    assert st[3] is LineStatus.NOT_APPROVED


def test_below_minimum_still_contributes_revenue_and_prescription_total() -> None:
    result = calculate_settlement(
        build(
            "2026-11",
            dealers=MIN_DEALERS,
            products=MIN_PRODUCTS,
            pharmas=MIN_PHARMAS,
            prescriptions=(rx(1, dealer=1, product=11, prescribed=NOV, unit_price=30_001),),
        )
    )
    (line,) = result.lines
    assert line.status is LineStatus.BELOW_MINIMUM
    assert line.payout == 0
    assert line.applied_rate_bp == 1000
    assert line.company_revenue == 3000  # 30001 * 10%
    d1 = result.dealers[0]
    assert (d1.prescription_total, d1.gross_payout, d1.company_revenue) == (30_001, 0, 3000)
    assert result.totals.prescription_total == 30_001


def test_unit_price_zero_with_threshold_and_without() -> None:
    zero = rx(1, dealer=1, product=11, prescribed=NOV, unit_price=0)
    assert _min_run(zero) == {1: LineStatus.BELOW_MINIMUM}
    plain = calculate_settlement(
        build(
            "2026-11",
            dealers=MIN_DEALERS,
            products=(ProductInput(id=11, pharma_id=1, base_rate_bp=1000),),
            pharmas=(PharmaInput(id=1, company_rate_bp=1000, min_payout_amount=0),),
            prescriptions=(zero,),
        )
    )
    assert plain.lines[0].status is LineStatus.PAID
    assert plain.lines[0].payout == 0
    assert plain.totals.gross_payout == 0


# --- events --------------------------------------------------------------------------

EV_PHARMAS = (PharmaInput(id=1, company_rate_bp=0, min_payout_amount=0),)
EV_PRODUCTS = (
    ProductInput(id=11, pharma_id=1, base_rate_bp=1000),
    ProductInput(id=12, pharma_id=1, base_rate_bp=1000),
)
EV_DEALERS = (DealerInput(id=1, dealer_type=EMPLOYEE, grade_id=1),)


def _rates(month: str, events: tuple[EventInput, ...], prescribed: date) -> dict[int, int | None]:
    result = calculate_settlement(
        build(
            month,
            dealers=EV_DEALERS,
            products=EV_PRODUCTS,
            pharmas=EV_PHARMAS,
            events=events,
            prescriptions=(
                rx(1, dealer=1, product=11, prescribed=prescribed),
                rx(2, dealer=1, product=12, prescribed=prescribed),
            ),
        )
    )
    return {r.prescription_id: r.applied_rate_bp for r in result.lines}


def test_product_scoped_event_does_not_affect_other_product_of_same_pharma() -> None:
    event = EventInput(1, 1, 11, "2026-11", "2026-11", 300)
    assert _rates("2026-11", (event,), NOV) == {1: 1300, 2: 1000}


def test_pharma_wide_event_applies_to_all_products_of_pharma() -> None:
    event = EventInput(1, 1, None, "2026-11", "2026-11", 300)
    assert _rates("2026-11", (event,), NOV) == {1: 1300, 2: 1300}


def test_event_of_other_pharma_not_applied() -> None:
    event = EventInput(1, 2, None, "2026-11", "2026-11", 300)
    assert _rates("2026-11", (event,), NOV) == {1: 1000, 2: 1000}


def test_largest_event_wins_not_summed() -> None:
    events = (
        EventInput(1, 1, None, "2026-11", "2026-11", 300),
        EventInput(2, 1, 11, "2026-11", "2026-11", 500),
        EventInput(3, 1, None, "2026-11", "2026-11", 100),
    )
    assert _rates("2026-11", events, NOV) == {1: 1500, 2: 1300}


@pytest.mark.parametrize(
    ("month", "applies"),
    [
        ("2026-10", False),
        ("2026-11", True),
        ("2026-12", True),
        ("2027-01", True),
        ("2027-02", True),
        ("2027-03", False),
    ],
)
def test_event_across_year_boundary_inclusive(month: str, applies: bool) -> None:
    event = EventInput(1, 1, None, "2026-11", "2027-02", 250)
    year, mon = int(month[:4]), int(month[5:])
    rates = _rates(month, (event,), date(year, mon, 15))
    assert rates[1] == (1250 if applies else 1000)


# --- other-month lines ----------------------------------------------------------------


def test_other_month_future_and_past_prescription_month() -> None:
    lines = (
        rx(1, dealer=1, product=11, prescribed=date(2026, 12, 20), submitted=date(2026, 11, 28)),
        rx(2, dealer=1, product=11, prescribed=date(2026, 9, 20), submitted=date(2026, 11, 2)),
        rx(3, dealer=1, product=11, prescribed=date(2027, 11, 1), submitted=date(2026, 11, 2)),
    )
    result = calculate_settlement(
        build(
            "2026-11",
            dealers=EV_DEALERS,
            products=EV_PRODUCTS,
            pharmas=(PharmaInput(id=1, company_rate_bp=5000, min_payout_amount=0),),
            prescriptions=lines,
        )
    )
    assert [r.status for r in result.lines] == [LineStatus.OTHER_MONTH] * 3
    # ordered by prescription month
    assert [r.prescription_month for r in result.lines] == ["2026-09", "2026-12", "2027-11"]
    assert all(r.payout == 0 and r.company_revenue == 0 for r in result.lines)
    assert all(r.applied_rate_bp is None for r in result.lines)
    d = result.dealers[0]
    assert (d.prescription_total, d.gross_payout, d.company_revenue) == (0, 0, 0)
    assert result.totals.prescription_total == 0


@pytest.mark.parametrize("status", [PENDING, REJECTED])
def test_not_approved_other_month_line_is_not_approved(status: ApprovalStatus) -> None:
    result = calculate_settlement(
        build(
            "2026-11",
            dealers=EV_DEALERS,
            products=EV_PRODUCTS,
            pharmas=EV_PHARMAS,
            prescriptions=(
                rx(
                    1,
                    dealer=1,
                    product=11,
                    prescribed=date(2026, 10, 3),
                    submitted=NOV,
                    status=status,
                ),
            ),
        )
    )
    assert result.lines[0].status is LineStatus.NOT_APPROVED


def test_dealer_with_only_non_target_lines_gets_zero_row() -> None:
    result = calculate_settlement(
        build(
            "2026-11",
            dealers=EV_DEALERS,
            products=EV_PRODUCTS,
            pharmas=EV_PHARMAS,
            prescriptions=(
                rx(1, dealer=1, product=11, prescribed=date(2026, 10, 3), submitted=NOV),
                rx(2, dealer=1, product=11, prescribed=NOV, status=REJECTED),
                rx(3, dealer=1, product=11, prescribed=date(2026, 9, 1)),  # outside line set
            ),
        )
    )
    assert len(result.lines) == 2
    d = result.dealers[0]
    assert (d.prescription_total, d.gross_payout, d.income_tax, d.net_payout) == (0, 0, 0, 0)
    assert d.company_revenue == 0


# --- large amounts / integer only -----------------------------------------------------


def test_large_amounts_exact_integer_arithmetic() -> None:
    qty, price = 10**9, 10**9  # ~1e18 amount, beyond float precision
    result = calculate_settlement(
        build(
            "2026-11",
            dealers=(DealerInput(id=1, dealer_type=BUSINESS, grade_id=1),),
            products=(ProductInput(id=11, pharma_id=1, base_rate_bp=1234),),
            pharmas=(PharmaInput(id=1, company_rate_bp=3333, min_payout_amount=0),),
            prescriptions=(
                rx(1, dealer=1, product=11, prescribed=NOV, quantity=qty, unit_price=price + 1),
            ),
        )
    )
    amount = qty * (price + 1)
    gross = amount * 1234 // 10_000
    tax = gross * 3 // 100
    local = tax // 10
    (line,) = result.lines
    assert line.prescription_amount == amount
    assert line.payout == gross
    assert line.company_revenue == amount * 3333 // 10_000
    d = result.dealers[0]
    assert (d.gross_payout, d.income_tax, d.local_tax) == (gross, tax, local)
    assert d.net_payout == gross - tax - local
    for value in (line.payout, d.gross_payout, d.net_payout, result.totals.net_payout):
        assert type(value) is int


# --- invalid months ---------------------------------------------------------------------


@pytest.mark.parametrize(
    "bad",
    [
        "",
        "2026",
        "2026-1",
        "2026-13",
        "2026-00",
        "26-11",
        "2026/11",
        "2026-11-01",
        " 2026-11",
        "2026-11\n",
        "abcd-ef",
    ],
)
def test_invalid_month_raises_value_error(bad: str) -> None:
    with pytest.raises(ValueError):
        calculate_settlement(build(bad, dealers=(), products=(), pharmas=(), prescriptions=()))


# --- randomized property-style invariants (seeded) ------------------------------------


def _random_world(rng: random.Random) -> SettlementInput:
    pharmas = tuple(
        PharmaInput(
            id=i,
            company_rate_bp=rng.randrange(0, 10_001, 37),
            min_payout_amount=rng.choice([0, 0, 20_000, 100_000]),
        )
        for i in range(1, 4)
    )
    products = tuple(
        ProductInput(
            id=pid,
            pharma_id=1 + (pid % 3),
            base_rate_bp=rng.choice([None, rng.randrange(0, 3000)]),
        )
        for pid in range(1, 9)
    )
    dealers = tuple(
        DealerInput(
            id=i, dealer_type=rng.choice([BUSINESS, EMPLOYEE]), grade_id=rng.randrange(1, 3)
        )
        for i in range(1, 7)
    )
    special = tuple(
        SpecialRateInput(pharma_id=p, grade_id=g, rate_bp=rng.randrange(0, 3000))
        for p in range(1, 4)
        for g in range(1, 3)
        if rng.random() < 0.4
    )
    months = ["2026-09", "2026-10", "2026-11", "2026-12", "2027-01"]
    events = tuple(
        EventInput(
            id=i,
            pharma_id=rng.randrange(1, 4),
            product_id=rng.choice([None, rng.randrange(1, 9)]),
            start_month=(s := rng.choice(months[:3])),
            end_month=max(s, rng.choice(months)),
            bonus_rate_bp=rng.randrange(0, 800),
        )
        for i in range(1, 5)
    )
    prescriptions = []
    for i in range(1, 121):
        pm = rng.choice(months)
        sm = rng.choice([pm, pm, "2026-11"])
        prescriptions.append(
            rx(
                i,
                dealer=rng.randrange(1, 7),
                product=rng.randrange(1, 9),
                prescribed=date(int(pm[:4]), int(pm[5:]), rng.randrange(1, 29)),
                submitted=date(int(sm[:4]), int(sm[5:]), rng.randrange(1, 29)),
                quantity=rng.randrange(0, 50),
                unit_price=rng.randrange(0, 5000),
                status=rng.choice([APPROVED, APPROVED, APPROVED, PENDING, REJECTED]),
            )
        )
    return build(
        "2026-11",
        dealers=dealers,
        products=products,
        pharmas=pharmas,
        special_rates=special,
        events=events,
        prescriptions=tuple(prescriptions),
    )


@pytest.mark.parametrize("offset", range(25))
def test_randomized_invariants(offset: int) -> None:
    data = _random_world(random.Random(SEED + offset))  # noqa: S311 - seeded test data, not crypto
    result = calculate_settlement(data)
    dealer_types = {d.id: d.dealer_type for d in data.dealers}
    pharma_by_product = {p.id: p.pharma_id for p in data.products}
    company = {p.id: p.company_rate_bp for p in data.pharmas}

    # line set: exactly prescription month M or submitted month M
    expected_ids = {
        p.id
        for p in data.prescriptions
        if "2026-11" in (f"{p.prescription_date:%Y-%m}", f"{p.submitted_date:%Y-%m}")
    }
    assert {r.prescription_id for r in result.lines} == expected_ids
    assert result.lines == tuple(
        sorted(result.lines, key=lambda r: (r.prescription_month, r.dealer_id, r.prescription_id))
    )

    for r in result.lines:
        assert r.prescription_amount >= 0
        if r.status is not LineStatus.PAID:
            assert r.payout == 0
        else:
            assert r.applied_rate_bp is not None
            assert r.payout == r.prescription_amount * r.applied_rate_bp // 10_000
        counted = r.status not in (LineStatus.NOT_APPROVED, LineStatus.OTHER_MONTH)
        rate = company[pharma_by_product[r.product_id]]
        assert r.company_revenue == (r.prescription_amount * rate // 10_000 if counted else 0)
        if r.status in (LineStatus.NOT_APPROVED, LineStatus.OTHER_MONTH, LineStatus.NO_RATE):
            assert r.applied_rate_bp is None

    for d in result.dealers:
        own = [r for r in result.lines if r.dealer_id == d.dealer_id]
        gross = sum(r.payout for r in own if r.status is LineStatus.PAID)
        assert d.gross_payout == gross
        assert d.prescription_total == sum(
            r.prescription_amount
            for r in own
            if r.status not in (LineStatus.NOT_APPROVED, LineStatus.OTHER_MONTH)
        )
        assert d.company_revenue == sum(r.company_revenue for r in own)
        if dealer_types[d.dealer_id] is EMPLOYEE:
            assert (d.income_tax, d.local_tax) == (0, 0)
        else:
            assert d.income_tax == gross * 3 // 100
            assert d.local_tax == d.income_tax // 10
        assert d.net_payout == d.gross_payout - d.income_tax - d.local_tax

    t = result.totals
    assert t.gross_payout == sum(d.gross_payout for d in result.dealers)
    assert t.net_payout == t.gross_payout - t.income_tax - t.local_tax
    assert t.company_revenue == sum(r.company_revenue for r in result.lines)
    assert t.prescription_total == sum(d.prescription_total for d in result.dealers)

    # minimum threshold recomputed independently
    pharma_min = {p.id: p.min_payout_amount for p in data.pharmas}
    groups: dict[tuple[int, int], int] = {}
    for r in result.lines:
        if r.status not in (LineStatus.NOT_APPROVED, LineStatus.OTHER_MONTH):
            key = (r.dealer_id, r.pharma_id)
            groups[key] = groups.get(key, 0) + r.prescription_amount
    for r in result.lines:
        if r.status in (LineStatus.PAID, LineStatus.BELOW_MINIMUM):
            below = groups[(r.dealer_id, r.pharma_id)] < pharma_min[r.pharma_id]
            assert (r.status is LineStatus.BELOW_MINIMUM) == below
