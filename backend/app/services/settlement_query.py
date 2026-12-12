"""Settlement queries (spec 6.1-6.7, 8.1): estimated months and confirmed snapshots.

- Unconfirmed month: load the month, run ``calculate_settlement`` and shape the result
  (``is_final = false``). Amounts always come from the engine.
- Confirmed month (a ``settlements`` row exists): return the stored snapshot
  (``is_final = true``) so later master or prescription changes never alter it
  (invariant 5).

Authorization (#5) is identical for both: dealers see only their own data and never
``company_revenue``.

Every request runs a fixed number of queries regardless of data size (no N+1): each
table needed is loaded with one statement.
"""

from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.actors import Actor
from app.domain.enums import LineStatus
from app.domain.months import KST, confirmable_at, month_date_range, month_of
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
    Settlement,
    SettlementDealerResult,
    SettlementLineResult,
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
class MonthData:
    dealers: dict[int, tuple[Dealer, str]]  # dealer id -> (dealer, grade name)
    products: dict[int, Product]
    pharmas: dict[int, PharmaCompany]
    prescriptions: dict[int, Prescription]
    result: SettlementResult


def calculate_month(session: Session, month: str, dealer_id: int | None) -> MonthData:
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
    return MonthData(
        dealers=dealers,
        products=products,
        pharmas=pharmas,
        prescriptions=prescriptions,
        result=result,
    )


# --- snapshot helpers ---------------------------------------------------------------


def find_settlement(session: Session, month: str) -> Settlement | None:
    """The confirmation of ``month``, or ``None`` while it is still an estimate."""
    return session.scalar(select(Settlement).where(Settlement.month == month))


def to_db_datetime(value: datetime) -> datetime:
    """Aware datetime -> naive UTC for storage (SQLite keeps no offset)."""
    return value.astimezone(UTC).replace(tzinfo=None)


def from_db_datetime(value: datetime) -> datetime:
    """Stored datetime (naive UTC on SQLite) -> aware KST for responses."""
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(KST)


def _can_confirm(actor: Actor, month: str, settlement: Settlement | None, now: datetime) -> bool:
    """Manager, month not yet confirmed and its confirmable time reached (spec 6.7)."""
    return actor.is_manager and settlement is None and now >= confirmable_at(month)


# --- GET /api/settlements -----------------------------------------------------------


def _shape_summary(
    actor: Actor,
    *,
    month: str,
    settlement: Settlement | None,
    now: datetime,
    rows: list[ManagerSettlementRow],
) -> ManagerSettlementSummary | DealerSettlementSummary:
    """Build the response; dealer responses are built without any company revenue field."""
    common = {
        "month": month,
        "is_final": settlement is not None,
        "confirmable_at": confirmable_at(month),
        "confirmed_at": None if settlement is None else from_db_datetime(settlement.confirmed_at),
        "can_confirm": _can_confirm(actor, month, settlement, now),
    }
    totals = {
        key: sum(getattr(row, key) for row in rows)
        for key in ("prescription_total", "gross_payout", "income_tax", "local_tax", "net_payout")
    }
    if not actor.is_manager:
        return DealerSettlementSummary(
            **common,
            rows=[
                DealerSettlementRow(**row.model_dump(exclude={"company_revenue"})) for row in rows
            ],
            totals=DealerSettlementTotals(**totals),
        )
    return ManagerSettlementSummary(
        **common,
        rows=rows,
        totals=ManagerSettlementTotals(
            **totals, company_revenue=sum(row.company_revenue for row in rows)
        ),
    )


def _estimated_rows(
    session: Session, month: str, dealer_id: int | None
) -> list[ManagerSettlementRow]:
    data = calculate_month(session, month, dealer_id)
    return [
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
    ]


def _snapshot_rows(
    session: Session, settlement: Settlement, dealer_id: int | None
) -> list[ManagerSettlementRow]:
    query = (
        select(SettlementDealerResult)
        .where(SettlementDealerResult.settlement_id == settlement.id)
        .order_by(SettlementDealerResult.dealer_id)
    )
    if dealer_id is not None:
        query = query.where(SettlementDealerResult.dealer_id == dealer_id)
    return [
        ManagerSettlementRow(
            dealer_id=r.dealer_id,
            dealer_name=r.dealer_name,
            dealer_type=r.dealer_type,
            grade_name=r.grade_name,
            prescription_total=r.prescription_total,
            gross_payout=r.gross_payout,
            income_tax=r.income_tax,
            local_tax=r.local_tax,
            net_payout=r.net_payout,
            company_revenue=r.company_revenue,
        )
        for r in session.scalars(query)
    ]


def get_settlement_summary(
    session: Session, actor: Actor, month: str, now: datetime
) -> ManagerSettlementSummary | DealerSettlementSummary:
    """Monthly summary: every dealer for a manager, only the actor's own row for a dealer.

    A confirmed month returns its snapshot; a dealer added after the confirmation has no
    row in it.
    """
    dealer_id = None if actor.is_manager else actor.id
    settlement = find_settlement(session, month)
    rows = (
        _estimated_rows(session, month, dealer_id)
        if settlement is None
        else _snapshot_rows(session, settlement, dealer_id)
    )
    return _shape_summary(actor, month=month, settlement=settlement, now=now, rows=rows)


def authorized_dealer_id(actor: Actor, dealer_id: int | None) -> int | None:
    """Dealer whose lines may be returned; ``None`` means every dealer (manager only)."""
    if actor.is_manager:
        return dealer_id
    # A dealer sees only their own lines. Any other id is 403, whether or not it exists,
    # so dealers cannot probe which dealer ids exist.
    if dealer_id is not None and dealer_id != actor.id:
        raise ForbiddenError
    return actor.id


def _snapshot_lines(
    session: Session, settlement: Settlement, dealer_id: int | None, status: LineStatus | None
) -> list[SettlementLineItem]:
    query = select(SettlementLineResult).where(SettlementLineResult.settlement_id == settlement.id)
    if dealer_id is not None:
        query = query.where(SettlementLineResult.dealer_id == dealer_id)
    if status is not None:
        query = query.where(SettlementLineResult.status == status)
    items = [
        SettlementLineItem(
            prescription_id=r.prescription_id,
            dealer_id=r.dealer_id,
            dealer_name=r.dealer_name,
            pharma_id=r.pharma_id,
            pharma_name=r.pharma_name,
            product_id=r.product_id,
            product_name=r.product_name,
            hospital_name=r.hospital_name,
            prescription_date=r.prescription_date,
            submitted_date=r.submitted_date,
            prescription_month=month_of(r.prescription_date),
            submitted_month=month_of(r.submitted_date),
            quantity=r.quantity,
            unit_price=r.unit_price,
            prescription_amount=r.prescription_amount,
            applied_rate=format_rate_bp(r.applied_rate_bp),
            payout=r.payout,
            status=r.status,
        )
        for r in session.scalars(query)
    ]
    # Same order as the engine: prescription month, dealer id, line id.
    items.sort(key=lambda i: (i.prescription_month, i.dealer_id, i.prescription_id))
    return items


def _estimated_lines(
    session: Session, month: str, dealer_id: int | None, status: LineStatus | None
) -> list[SettlementLineItem]:
    data = calculate_month(session, month, dealer_id)
    if dealer_id is not None and dealer_id not in data.dealers:
        raise NotFoundError("요청한 딜러를 찾을 수 없습니다.")
    items: list[SettlementLineItem] = []
    # The engine already orders lines by (prescription month, dealer id, line id).
    for r in data.result.lines:
        if status is not None and r.status is not status:
            continue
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
    return items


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
    """Prescription lines of ``month`` (spec 6.1) ordered by prescription month, dealer, id.

    A confirmed month returns its snapshot lines (``is_final = true``).
    """
    target = authorized_dealer_id(actor, dealer_id)
    settlement = find_settlement(session, month)
    if settlement is None:
        lines = _estimated_lines(session, month, target, status)
    else:
        if target is not None and session.get(Dealer, target) is None:
            raise NotFoundError("요청한 딜러를 찾을 수 없습니다.")
        lines = _snapshot_lines(session, settlement, target, status)
    offset = (page - 1) * size
    return SettlementLinesPage(
        month=month,
        is_final=settlement is not None,
        page=page,
        size=size,
        total=len(lines),
        items=lines[offset : offset + size],
    )
