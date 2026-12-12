"""Estimated settlement queries (spec 6.1-6.6, 8.1): load a month, run the engine, shape it.

Amounts always come from ``app.domain.settlement_engine.calculate_settlement``; this module
only loads data and applies authorization, filtering and pagination.

Every request runs a fixed number of queries regardless of data size (no N+1): dealers
with grade names, products, pharma companies, special rates, events overlapping the month
and the month's prescriptions are each loaded with one statement.
"""

from dataclasses import dataclass

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.actors import Actor
from app.domain.enums import LineStatus
from app.domain.months import confirmable_at, month_date_range
from app.domain.settlement_engine import (
    DealerInput,
    EventInput,
    PharmaInput,
    PrescriptionInput,
    ProductInput,
    SettlementInput,
    SettlementResult,
    SpecialRateInput,
    calculate_settlement,
)
from app.errors import ForbiddenError, NotFoundError
from app.models import (
    Dealer,
    DealerGrade,
    Event,
    PharmaCompany,
    Prescription,
    Product,
    SpecialRate,
)
from app.schemas import (
    DealerSettlementRow,
    DealerSettlementSummary,
    DealerSettlementTotals,
    ManagerSettlementRow,
    ManagerSettlementSummary,
    ManagerSettlementTotals,
    SettlementLineItem,
    SettlementLinesPage,
    format_rate_bp,
)


@dataclass(frozen=True, slots=True)
class _MonthData:
    dealers: dict[int, tuple[Dealer, str]]  # dealer id -> (dealer, grade name)
    products: dict[int, Product]
    pharmas: dict[int, PharmaCompany]
    prescriptions: dict[int, Prescription]
    result: SettlementResult


def _calculate_month(session: Session, month: str, dealer_id: int | None) -> _MonthData:
    """Load ``month`` (optionally one dealer only) and run the calculation engine.

    Restricting to one dealer does not change that dealer's amounts: minimum thresholds
    and withholding are evaluated per dealer (spec 6.4, 6.5).
    """
    start, end = month_date_range(month)

    dealer_query = (
        select(Dealer, DealerGrade.name)
        .join(DealerGrade, Dealer.grade_id == DealerGrade.id)
        .order_by(Dealer.id)
    )
    prescription_query = select(Prescription).where(
        or_(
            and_(Prescription.prescription_date >= start, Prescription.prescription_date < end),
            and_(Prescription.submitted_date >= start, Prescription.submitted_date < end),
        )
    )
    if dealer_id is not None:
        dealer_query = dealer_query.where(Dealer.id == dealer_id)
        prescription_query = prescription_query.where(Prescription.dealer_id == dealer_id)

    dealers = {
        dealer.id: (dealer, grade_name) for dealer, grade_name in session.execute(dealer_query)
    }
    products = {p.id: p for p in session.scalars(select(Product))}
    pharmas = {p.id: p for p in session.scalars(select(PharmaCompany))}
    special_rates = session.scalars(select(SpecialRate)).all()
    events = session.scalars(
        select(Event).where(Event.start_month <= month, Event.end_month >= month)
    ).all()
    prescriptions = {p.id: p for p in session.scalars(prescription_query)}

    result = calculate_settlement(
        SettlementInput(
            month=month,
            dealers=tuple(
                DealerInput(id=d.id, dealer_type=d.dealer_type, grade_id=d.grade_id)
                for d, _ in dealers.values()
            ),
            products=tuple(
                ProductInput(id=p.id, pharma_id=p.pharma_id, base_rate_bp=p.base_rate_bp)
                for p in products.values()
            ),
            pharmas=tuple(
                PharmaInput(
                    id=p.id,
                    company_rate_bp=p.company_rate_bp,
                    min_payout_amount=p.min_payout_amount,
                )
                for p in pharmas.values()
            ),
            special_rates=tuple(
                SpecialRateInput(pharma_id=s.pharma_id, grade_id=s.grade_id, rate_bp=s.rate_bp)
                for s in special_rates
            ),
            events=tuple(
                EventInput(
                    id=e.id,
                    pharma_id=e.pharma_id,
                    product_id=e.product_id,
                    start_month=e.start_month,
                    end_month=e.end_month,
                    bonus_rate_bp=e.bonus_rate_bp,
                )
                for e in events
            ),
            prescriptions=tuple(
                PrescriptionInput(
                    id=p.id,
                    dealer_id=p.dealer_id,
                    product_id=p.product_id,
                    prescription_date=p.prescription_date,
                    submitted_date=p.submitted_date,
                    quantity=p.quantity,
                    unit_price=p.unit_price,
                    approval_status=p.approval_status,
                )
                for p in prescriptions.values()
            ),
        )
    )
    return _MonthData(
        dealers=dealers,
        products=products,
        pharmas=pharmas,
        prescriptions=prescriptions,
        result=result,
    )


def get_settlement_summary(
    session: Session, actor: Actor, month: str
) -> ManagerSettlementSummary | DealerSettlementSummary:
    """Monthly summary: every dealer for a manager, only the actor's own row for a dealer.

    Confirmation (snapshot, Clock-based ``can_confirm``) is issue #6; until then every
    month is an estimate and ``can_confirm`` is always false.
    """
    data = _calculate_month(session, month, None if actor.is_manager else actor.id)
    common = {
        "month": month,
        "is_final": False,
        "confirmable_at": confirmable_at(month),
        "confirmed_at": None,
        "can_confirm": False,
    }
    totals = data.result.totals

    if not actor.is_manager:
        return DealerSettlementSummary(
            **common,
            rows=[
                DealerSettlementRow(
                    dealer_id=r.dealer_id,
                    dealer_name=data.dealers[r.dealer_id][0].name,
                    dealer_type=r.dealer_type,
                    grade_name=data.dealers[r.dealer_id][1],
                    prescription_total=r.prescription_total,
                    gross_payout=r.gross_payout,
                    income_tax=r.income_tax,
                    local_tax=r.local_tax,
                    net_payout=r.net_payout,
                )
                for r in data.result.dealers
            ],
            totals=DealerSettlementTotals(
                prescription_total=totals.prescription_total,
                gross_payout=totals.gross_payout,
                income_tax=totals.income_tax,
                local_tax=totals.local_tax,
                net_payout=totals.net_payout,
            ),
        )

    return ManagerSettlementSummary(
        **common,
        rows=[
            ManagerSettlementRow(
                dealer_id=r.dealer_id,
                dealer_name=data.dealers[r.dealer_id][0].name,
                dealer_type=r.dealer_type,
                grade_name=data.dealers[r.dealer_id][1],
                prescription_total=r.prescription_total,
                gross_payout=r.gross_payout,
                income_tax=r.income_tax,
                local_tax=r.local_tax,
                net_payout=r.net_payout,
                company_revenue=r.company_revenue,
            )
            for r in data.result.dealers
        ],
        totals=ManagerSettlementTotals(
            prescription_total=totals.prescription_total,
            gross_payout=totals.gross_payout,
            income_tax=totals.income_tax,
            local_tax=totals.local_tax,
            net_payout=totals.net_payout,
            company_revenue=totals.company_revenue,
        ),
    )


def _authorized_dealer_id(actor: Actor, dealer_id: int | None) -> int | None:
    """Dealer whose lines may be returned; ``None`` means every dealer (manager only)."""
    if actor.is_manager:
        return dealer_id
    # A dealer sees only their own lines. Any other id is 403, whether or not it exists,
    # so dealers cannot probe which dealer ids exist.
    if dealer_id is not None and dealer_id != actor.id:
        raise ForbiddenError
    return actor.id


def get_settlement_lines(
    session: Session,
    actor: Actor,
    *,
    month: str,
    dealer_id: int | None,
    status: LineStatus | None,
    page: int,
    size: int,
) -> SettlementLinesPage:
    """Prescription lines of ``month`` (spec 6.1) ordered by prescription month, dealer, id."""
    target = _authorized_dealer_id(actor, dealer_id)
    data = _calculate_month(session, month, target)
    if target is not None and target not in data.dealers:
        raise NotFoundError("요청한 딜러를 찾을 수 없습니다.")

    # The engine already orders lines by (prescription month, dealer id, line id).
    lines = [r for r in data.result.lines if status is None or r.status is status]
    offset = (page - 1) * size
    items: list[SettlementLineItem] = []
    for r in lines[offset : offset + size]:
        prescription = data.prescriptions[r.prescription_id]
        items.append(
            SettlementLineItem(
                prescription_id=r.prescription_id,
                dealer_id=r.dealer_id,
                dealer_name=data.dealers[r.dealer_id][0].name,
                pharma_id=r.pharma_id,
                pharma_name=data.pharmas[r.pharma_id].name,
                product_id=r.product_id,
                product_name=data.products[r.product_id].name,
                hospital_name=prescription.hospital_name,
                prescription_date=prescription.prescription_date,
                submitted_date=prescription.submitted_date,
                prescription_month=r.prescription_month,
                submitted_month=r.submitted_month,
                quantity=prescription.quantity,
                unit_price=prescription.unit_price,
                prescription_amount=r.prescription_amount,
                applied_rate=format_rate_bp(r.applied_rate_bp),
                payout=r.payout,
                status=r.status,
            )
        )
    return SettlementLinesPage(
        month=month, is_final=False, page=page, size=size, total=len(lines), items=items
    )
