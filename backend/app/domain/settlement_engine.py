"""Pure monthly settlement calculation (spec 6.1-6.6, invariants 1-4 of section 9).

The engine takes plain, already-loaded master and prescription data and returns
per-line results, per-dealer results and grand totals for a selected month ``M``.
It never touches a database, HTTP request or clock, and uses integer arithmetic only:

- prescription amount = quantity * unit_price
- line payout          = amount * applied_rate_bp // 10000 (floored per line, then summed)
- income tax           = gross * 3 // 100 (BUSINESS only)
- local income tax     = income tax // 10 (BUSINESS only)
- company revenue      = amount * company_rate_bp // 10000

``applied_rate_bp`` of a line result is ``None`` for NOT_APPROVED, OTHER_MONTH and
NO_RATE lines and the resolved rate (base or special + event bonus) for BELOW_MINIMUM
and PAID lines, matching the ``applied_rate`` contract of spec 8.1.
"""

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date

from app.domain.enums import ApprovalStatus, DealerType, LineStatus
from app.domain.months import is_month_in_range, month_of, validate_month

BP_DENOMINATOR = 10_000
INCOME_TAX_PERCENT = 3
LOCAL_TAX_DIVISOR = 10  # local income tax = 10% of income tax


# --- inputs -----------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class DealerInput:
    id: int
    dealer_type: DealerType
    grade_id: int


@dataclass(frozen=True, slots=True)
class PharmaInput:
    id: int
    company_rate_bp: int
    min_payout_amount: int  # 0 means no threshold


@dataclass(frozen=True, slots=True)
class ProductInput:
    id: int
    pharma_id: int
    base_rate_bp: int | None


@dataclass(frozen=True, slots=True)
class SpecialRateInput:
    pharma_id: int
    grade_id: int
    rate_bp: int


@dataclass(frozen=True, slots=True)
class EventInput:
    id: int
    pharma_id: int
    product_id: int | None  # None: every product of the pharma
    start_month: str
    end_month: str
    bonus_rate_bp: int


@dataclass(frozen=True, slots=True)
class PrescriptionInput:
    id: int
    dealer_id: int
    product_id: int
    prescription_date: date
    submitted_date: date
    quantity: int
    unit_price: int
    approval_status: ApprovalStatus


@dataclass(frozen=True, slots=True)
class SettlementInput:
    """Everything needed to settle month ``month``.

    ``dealers`` should contain every dealer that must appear in the summary (dealers
    without lines get a 0-won row). ``prescriptions`` may contain any lines; only the
    lines of the month's line set (spec 6.1) are used, so callers may pre-filter.
    """

    month: str
    dealers: tuple[DealerInput, ...]
    products: tuple[ProductInput, ...]
    pharmas: tuple[PharmaInput, ...]
    special_rates: tuple[SpecialRateInput, ...]
    events: tuple[EventInput, ...]
    prescriptions: tuple[PrescriptionInput, ...]


# --- outputs ----------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class RateBreakdown:
    """Rate components of one (dealer, product) pair for a month (spec 6.2, 6.3, 6.8)."""

    base_rate_bp: int | None
    special_rate_bp: int | None
    event_bonus_bp: int  # largest matching event bonus, 0 when none
    applied_rate_bp: int | None  # None when neither special nor base rate exists


@dataclass(frozen=True, slots=True)
class LineResult:
    prescription_id: int
    dealer_id: int
    pharma_id: int
    product_id: int
    prescription_month: str
    submitted_month: str
    prescription_amount: int
    status: LineStatus
    applied_rate_bp: int | None
    payout: int
    company_revenue: int


@dataclass(frozen=True, slots=True)
class DealerResult:
    dealer_id: int
    dealer_type: DealerType
    prescription_total: int  # APPROVED and prescription_month == M
    gross_payout: int
    income_tax: int
    local_tax: int
    net_payout: int
    company_revenue: int


@dataclass(frozen=True, slots=True)
class SettlementTotals:
    prescription_total: int
    gross_payout: int
    income_tax: int
    local_tax: int
    net_payout: int
    company_revenue: int


@dataclass(frozen=True, slots=True)
class SettlementResult:
    month: str
    lines: tuple[LineResult, ...]  # ordered by prescription month, dealer id, line id
    dealers: tuple[DealerResult, ...]  # ordered by dealer id
    totals: SettlementTotals


# --- rate resolution --------------------------------------------------------------


def max_event_bonus(
    *, month: str, product: ProductInput, events: Iterable[EventInput]
) -> int | None:
    """Largest bonus of the events applicable to ``product`` in ``month`` (spec 6.3).

    An event applies when it belongs to the product's pharma, targets every product of
    that pharma or this product, and its period (both ends inclusive) contains ``month``.
    Returns ``None`` when no event applies.
    """
    return max(
        (
            e.bonus_rate_bp
            for e in events
            if e.pharma_id == product.pharma_id
            and (e.product_id is None or e.product_id == product.id)
            and is_month_in_range(month, e.start_month, e.end_month)
        ),
        default=None,
    )


def resolve_rate(
    *,
    month: str,
    dealer: DealerInput,
    product: ProductInput,
    special_rates: Iterable[SpecialRateInput],
    events: Iterable[EventInput],
) -> RateBreakdown:
    """Resolve the rate of ``dealer`` selling ``product`` in ``month``.

    Special rate of (pharma, dealer grade) overrides the base rate. The single largest
    bonus among events of the product's pharma (pharma-wide or for this product) whose
    period contains ``month`` is added. Without special and base rate there is no
    applied rate and the bonus is not applied.
    """
    special = next(
        (
            s.rate_bp
            for s in special_rates
            if s.pharma_id == product.pharma_id and s.grade_id == dealer.grade_id
        ),
        None,
    )
    bonus = max_event_bonus(month=month, product=product, events=events)
    bonus_bp = 0 if bonus is None else bonus
    rate = special if special is not None else product.base_rate_bp
    return RateBreakdown(
        base_rate_bp=product.base_rate_bp,
        special_rate_bp=special,
        event_bonus_bp=bonus_bp,
        applied_rate_bp=None if rate is None else rate + bonus_bp,
    )


# --- settlement -------------------------------------------------------------------


def _amount_at_rate(amount: int, rate_bp: int) -> int:
    return amount * rate_bp // BP_DENOMINATOR


def _withholding(dealer_type: DealerType, gross: int) -> tuple[int, int]:
    if dealer_type == DealerType.EMPLOYEE:
        return 0, 0
    income_tax = gross * INCOME_TAX_PERCENT // 100
    return income_tax, income_tax // LOCAL_TAX_DIVISOR


def _lookup[T](items: dict[int, T], key: int, kind: str, line_id: int) -> T:
    try:
        return items[key]
    except KeyError:
        raise ValueError(f"prescription {line_id} references unknown {kind} {key}") from None


@dataclass(frozen=True, slots=True)
class _Candidate:
    line: PrescriptionInput
    pharma: PharmaInput
    prescription_month: str
    submitted_month: str
    amount: int
    status: LineStatus | None  # None until the minimum threshold is evaluated
    applied_rate_bp: int | None


def calculate_settlement(data: SettlementInput) -> SettlementResult:
    """Calculate the settlement of ``data.month`` (spec 6.1-6.6).

    Raises ValueError for a malformed month or a selected line that references an
    unknown dealer, product or pharma.
    """
    month = validate_month(data.month)
    dealers = {d.id: d for d in data.dealers}
    products = {p.id: p for p in data.products}
    pharmas = {p.id: p for p in data.pharmas}

    # Line set (6.1): prescription month M, plus submitted month M from other months.
    candidates: list[_Candidate] = []
    for line in data.prescriptions:
        prescription_month = month_of(line.prescription_date)
        submitted_month = month_of(line.submitted_date)
        if month not in (prescription_month, submitted_month):
            continue
        dealer = _lookup(dealers, line.dealer_id, "dealer", line.id)
        product = _lookup(products, line.product_id, "product", line.id)
        pharma = _lookup(pharmas, product.pharma_id, "pharma", line.id)

        status: LineStatus | None = None
        rate: int | None = None
        if line.approval_status != ApprovalStatus.APPROVED:
            status = LineStatus.NOT_APPROVED
        elif prescription_month != month:
            status = LineStatus.OTHER_MONTH
        else:
            rate = resolve_rate(
                month=month,
                dealer=dealer,
                product=product,
                special_rates=data.special_rates,
                events=data.events,
            ).applied_rate_bp
            if rate is None:
                status = LineStatus.NO_RATE
        candidates.append(
            _Candidate(
                line=line,
                pharma=pharma,
                prescription_month=prescription_month,
                submitted_month=submitted_month,
                amount=line.quantity * line.unit_price,
                status=status,
                applied_rate_bp=rate,
            )
        )

    # Minimum threshold (6.4): approved month-M amount per (dealer, pharma), NO_RATE included.
    group_totals: dict[tuple[int, int], int] = defaultdict(int)
    for c in candidates:
        if c.status is None or c.status is LineStatus.NO_RATE:
            group_totals[(c.line.dealer_id, c.pharma.id)] += c.amount

    lines: list[LineResult] = []
    for c in candidates:
        status = c.status
        if status is None:
            below = group_totals[(c.line.dealer_id, c.pharma.id)] < c.pharma.min_payout_amount
            status = LineStatus.BELOW_MINIMUM if below else LineStatus.PAID
        counted = status not in (LineStatus.NOT_APPROVED, LineStatus.OTHER_MONTH)
        payout = (
            _amount_at_rate(c.amount, c.applied_rate_bp)
            if status is LineStatus.PAID and c.applied_rate_bp is not None
            else 0
        )
        lines.append(
            LineResult(
                prescription_id=c.line.id,
                dealer_id=c.line.dealer_id,
                pharma_id=c.pharma.id,
                product_id=c.line.product_id,
                prescription_month=c.prescription_month,
                submitted_month=c.submitted_month,
                prescription_amount=c.amount,
                status=status,
                applied_rate_bp=c.applied_rate_bp,
                payout=payout,
                company_revenue=(
                    _amount_at_rate(c.amount, c.pharma.company_rate_bp) if counted else 0
                ),
            )
        )
    lines.sort(key=lambda r: (r.prescription_month, r.dealer_id, r.prescription_id))

    # Dealer rows (6.5, 6.6) including 0-won rows for dealers without lines.
    prescription_totals: dict[int, int] = defaultdict(int)
    gross_payouts: dict[int, int] = defaultdict(int)
    revenues: dict[int, int] = defaultdict(int)
    for r in lines:
        if r.status in (LineStatus.NOT_APPROVED, LineStatus.OTHER_MONTH):
            continue
        prescription_totals[r.dealer_id] += r.prescription_amount
        gross_payouts[r.dealer_id] += r.payout
        revenues[r.dealer_id] += r.company_revenue

    dealer_results: list[DealerResult] = []
    for dealer in sorted(dealers.values(), key=lambda d: d.id):
        gross = gross_payouts[dealer.id]
        income_tax, local_tax = _withholding(dealer.dealer_type, gross)
        dealer_results.append(
            DealerResult(
                dealer_id=dealer.id,
                dealer_type=dealer.dealer_type,
                prescription_total=prescription_totals[dealer.id],
                gross_payout=gross,
                income_tax=income_tax,
                local_tax=local_tax,
                net_payout=gross - income_tax - local_tax,
                company_revenue=revenues[dealer.id],
            )
        )

    totals = SettlementTotals(
        prescription_total=sum(d.prescription_total for d in dealer_results),
        gross_payout=sum(d.gross_payout for d in dealer_results),
        income_tax=sum(d.income_tax for d in dealer_results),
        local_tax=sum(d.local_tax for d in dealer_results),
        net_payout=sum(d.net_payout for d in dealer_results),
        company_revenue=sum(d.company_revenue for d in dealer_results),
    )
    return SettlementResult(
        month=month,
        lines=tuple(lines),
        dealers=tuple(dealer_results),
        totals=totals,
    )
