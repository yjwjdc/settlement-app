"""Settlement confirmation (spec 6.7, 9 invariants 5-7, 10).

Confirming month ``M`` runs the calculation engine once over the whole month and stores the
result as a snapshot (``settlements`` + ``settlement_dealer_results`` +
``settlement_line_results``, display names included) in a single transaction. Any failure
rolls the whole transaction back, so no partial snapshot is ever left behind.
"""

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.actors import Actor
from app.domain.months import confirmable_at
from app.errors import AlreadyConfirmedError, ConfirmTooEarlyError, ForbiddenError
from app.models import Settlement, SettlementDealerResult, SettlementLineResult
from app.schemas import ManagerSettlementSummary
from app.services.settlement_query import (
    calculate_month,
    get_settlement_summary,
    to_db_datetime,
)


def _is_confirmed(session: Session, month: str) -> bool:
    return session.scalar(select(Settlement.id).where(Settlement.month == month)) is not None


def confirm_settlement(
    session: Session, actor: Actor, month: str, now: datetime
) -> ManagerSettlementSummary:
    """Confirm ``month`` as ``actor`` at ``now`` and return the confirmed summary.

    Raises ForbiddenError (not a manager), AlreadyConfirmedError (month already confirmed,
    including a concurrent request that won the ``settlements.month`` unique index) and
    ConfirmTooEarlyError (``now`` before the 15th of the next month, 00:00 KST).
    """
    if not actor.is_manager:
        raise ForbiddenError("정산 확정 권한이 없습니다.")
    if _is_confirmed(session, month):
        raise AlreadyConfirmedError
    if now < confirmable_at(month):
        raise ConfirmTooEarlyError

    try:
        data = calculate_month(session, month, None)

        settlement = Settlement(
            month=month,
            confirmed_at=to_db_datetime(now),
            confirmed_by_manager_id=actor.id,
        )
        session.add(settlement)
        try:
            session.flush()
        except IntegrityError:
            session.rollback()
            # Another request confirmed the month after our pre-check (unique month).
            if session.scalar(select(Settlement.id).where(Settlement.month == month)) is None:
                raise
            raise AlreadyConfirmedError from None

        session.add_all(
            SettlementDealerResult(
                settlement_id=settlement.id,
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
        )
        session.add_all(
            SettlementLineResult(
                settlement_id=settlement.id,
                prescription_id=r.prescription_id,
                dealer_id=r.dealer_id,
                dealer_name=data.dealers[r.dealer_id][0].name,
                pharma_id=r.pharma_id,
                pharma_name=data.pharmas[r.pharma_id].name,
                product_id=r.product_id,
                product_name=data.products[r.product_id].name,
                hospital_name=data.prescriptions[r.prescription_id].hospital_name,
                prescription_date=data.prescriptions[r.prescription_id].prescription_date,
                submitted_date=data.prescriptions[r.prescription_id].submitted_date,
                quantity=data.prescriptions[r.prescription_id].quantity,
                unit_price=data.prescriptions[r.prescription_id].unit_price,
                prescription_amount=r.prescription_amount,
                status=r.status,
                applied_rate_bp=r.applied_rate_bp,
                payout=r.payout,
                company_revenue=r.company_revenue,
            )
            for r in data.result.lines
        )
        session.commit()
    except BaseException:
        session.rollback()
        raise

    summary = get_settlement_summary(session, actor, month, now)
    # A manager always gets the manager shape; narrow the union for the type checker.
    if not isinstance(summary, ManagerSettlementSummary):
        raise TypeError("manager summary expected")
    return summary
