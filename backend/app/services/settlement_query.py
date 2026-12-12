"""Settlement queries (spec 6.1-6.7, 8.1): live estimates mixed with per-dealer snapshots.

Confirmation is per (month, dealer) (spec 6.7, change 3):

- A confirmed dealer (a ``settlements`` row exists for (month, dealer)) is shown from its
  stored snapshot (``is_final = true``), so later master or prescription changes never
  alter it (invariant 5).
- Every other dealer is calculated live by the engine (``is_final = false``).

Authorization (#5) is identical for both: dealers see only their own data and never
``company_revenue`` or ``can_confirm``.

Every request runs a fixed number of queries regardless of data size (no N+1): each
table needed is loaded with one statement.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.actors import Actor
from app.domain.enums import DealerType, LineStatus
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
    DealerSettlementSummary,
    DealerSettlementTotals,
    ManagerSettlementRow,
    ManagerSettlementSummary,
    ManagerSettlementTotals,
    SettlementLineItem,
    SettlementLinesPage,
    format_rate_bp,
)

AMOUNT_FIELDS = ("prescription_total", "gross_payout", "income_tax", "local_tax", "net_payout")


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


# --- datetime helpers ---------------------------------------------------------------


def to_db_datetime(value: datetime) -> datetime:
    """Aware datetime -> naive UTC for storage (SQLite keeps no offset)."""
    return value.astimezone(UTC).replace(tzinfo=None)


def from_db_datetime(value: datetime) -> datetime:
    """Stored datetime (naive UTC on SQLite) -> aware KST for responses."""
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(KST)


# --- GET /api/settlements -----------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Row:
    """One summary row before authorization shaping; ``confirmed_at`` None = estimate."""

    dealer_id: int
    dealer_name: str
    dealer_type: DealerType
    grade_name: str
    prescription_total: int
    gross_payout: int
    income_tax: int
    local_tax: int
    net_payout: int
    company_revenue: int
    confirmed_at: datetime | None


def _confirmed_rows(
    session: Session, month: str, dealer_id: int | None
) -> dict[int, tuple[Settlement, SettlementDealerResult | None]]:
    """Confirmed dealers of ``month`` (optionally one dealer) with their snapshot row."""
    query = (
        select(Settlement, SettlementDealerResult)
        .outerjoin(
            SettlementDealerResult,
            and_(
                SettlementDealerResult.settlement_id == Settlement.id,
                SettlementDealerResult.dealer_id == Settlement.dealer_id,
            ),
        )
        .where(Settlement.month == month)
    )
    if dealer_id is not None:
        query = query.where(Settlement.dealer_id == dealer_id)
    return {
        settlement.dealer_id: (settlement, result) for settlement, result in session.execute(query)
    }


def _summary_rows(session: Session, month: str, dealer_id: int | None) -> list[_Row]:
    """Every dealer (or one): snapshot values when confirmed, live engine values otherwise."""
    confirmed = _confirmed_rows(session, month, dealer_id)
    data = calculate_month(session, month, dealer_id)
    rows: list[_Row] = []
    for r in data.result.dealers:
        settlement, snapshot = confirmed.get(r.dealer_id, (None, None))
        confirmed_at = None if settlement is None else settlement.confirmed_at
        if snapshot is not None:
            rows.append(
                _Row(
                    dealer_id=snapshot.dealer_id,
                    dealer_name=snapshot.dealer_name,
                    dealer_type=snapshot.dealer_type,
                    grade_name=snapshot.grade_name,
                    prescription_total=snapshot.prescription_total,
                    gross_payout=snapshot.gross_payout,
                    income_tax=snapshot.income_tax,
                    local_tax=snapshot.local_tax,
                    net_payout=snapshot.net_payout,
                    company_revenue=snapshot.company_revenue,
                    confirmed_at=confirmed_at,
                )
            )
            continue
        # Live values. A confirmation always writes its snapshot row in the same
        # transaction, so a confirmed dealer without one only exists in corrupted data.
        rows.append(
            _Row(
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
                confirmed_at=confirmed_at,
            )
        )
    return rows


def _sum(rows: Iterable[_Row], field: str) -> int:
    return sum(getattr(row, field) for row in rows)


def _shape_summary(
    actor: Actor, *, month: str, now: datetime, rows: list[_Row]
) -> ManagerSettlementSummary | DealerSettlementSummary:
    """Build the response; dealer responses have no company revenue nor can_confirm."""
    confirmable = confirmable_at(month)
    final_rows = [row for row in rows if row.confirmed_at is not None]
    common = {
        "month": month,
        "confirmable_at": confirmable,
        "dealer_count": len(rows),
        "confirmed_count": len(final_rows),
    }

    def status(row: _Row) -> dict[str, object]:
        if row.confirmed_at is None:
            return {"is_final": False, "confirmed_at": None}
        return {"is_final": True, "confirmed_at": from_db_datetime(row.confirmed_at)}

    def amounts(row: _Row) -> dict[str, object]:
        return {
            "dealer_id": row.dealer_id,
            "dealer_name": row.dealer_name,
            "dealer_type": row.dealer_type,
            "grade_name": row.grade_name,
            **{field: getattr(row, field) for field in AMOUNT_FIELDS},
        }

    def totals(selected: list[_Row]) -> dict[str, int]:
        return {field: _sum(selected, field) for field in AMOUNT_FIELDS}

    if not actor.is_manager:
        return DealerSettlementSummary.model_validate(
            {
                **common,
                "rows": [{**amounts(row), **status(row)} for row in rows],
                "totals": DealerSettlementTotals(**totals(rows)),
                "confirmed_totals": DealerSettlementTotals(**totals(final_rows)),
            }
        )
    time_reached = now >= confirmable
    return ManagerSettlementSummary.model_validate(
        {
            **common,
            "rows": [
                ManagerSettlementRow.model_validate(
                    {
                        **amounts(row),
                        "company_revenue": row.company_revenue,
                        **status(row),
                        "can_confirm": time_reached and row.confirmed_at is None,
                    }
                )
                for row in rows
            ],
            "totals": ManagerSettlementTotals(
                **totals(rows), company_revenue=_sum(rows, "company_revenue")
            ),
            "confirmed_totals": ManagerSettlementTotals(
                **totals(final_rows), company_revenue=_sum(final_rows, "company_revenue")
            ),
        }
    )


def get_settlement_summary(
    session: Session, actor: Actor, month: str, now: datetime
) -> ManagerSettlementSummary | DealerSettlementSummary:
    """Monthly summary: every dealer for a manager, only the actor's own row for a dealer.

    Confirmed dealers come from their snapshot, the others are calculated live.
    """
    dealer_id = None if actor.is_manager else actor.id
    rows = _summary_rows(session, month, dealer_id)
    return _shape_summary(actor, month=month, now=now, rows=rows)


# --- GET /api/settlements/lines -----------------------------------------------------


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
    session: Session, month: str, dealer_id: int | None, status: LineStatus | None
) -> list[SettlementLineItem]:
    """Snapshot lines of every confirmed dealer of ``month`` (optionally one dealer)."""
    query = (
        select(SettlementLineResult)
        .join(Settlement, SettlementLineResult.settlement_id == Settlement.id)
        .where(Settlement.month == month)
    )
    if dealer_id is not None:
        query = query.where(Settlement.dealer_id == dealer_id)
    if status is not None:
        query = query.where(SettlementLineResult.status == status)
    return [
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
            is_final=True,
        )
        for r in session.scalars(query)
    ]


def _live_lines(
    data: MonthData, confirmed: set[int], status: LineStatus | None
) -> list[SettlementLineItem]:
    """Engine lines of dealers that are not confirmed (their snapshot replaces them)."""
    items: list[SettlementLineItem] = []
    for r in data.result.lines:
        if r.dealer_id in confirmed:
            continue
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
                is_final=False,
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

    Lines of confirmed dealers come from their snapshot (item ``is_final = true``), the
    others are calculated live. The top-level ``is_final`` is the requested dealer's state,
    or, without a dealer, true only when every dealer is confirmed (spec 8.1).
    """
    target = authorized_dealer_id(actor, dealer_id)
    confirmed_query = select(Settlement.dealer_id).where(Settlement.month == month)
    if target is not None:
        confirmed_query = confirmed_query.where(Settlement.dealer_id == target)
    confirmed = set(session.scalars(confirmed_query))

    data = calculate_month(session, month, target)
    if target is not None and target not in data.dealers:
        raise NotFoundError("요청한 딜러를 찾을 수 없습니다.")
    if target is not None:
        is_final = target in confirmed
    else:
        is_final = bool(data.dealers) and confirmed >= set(data.dealers)

    lines = _live_lines(data, confirmed, status)
    if confirmed:
        lines += _snapshot_lines(session, month, target, status)
    # Same order as the engine: prescription month, dealer id, line id.
    lines.sort(key=lambda i: (i.prescription_month, i.dealer_id, i.prescription_id))

    offset = (page - 1) * size
    return SettlementLinesPage(
        month=month,
        is_final=is_final,
        page=page,
        size=size,
        total=len(lines),
        items=lines[offset : offset + size],
    )
