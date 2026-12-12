from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query
from sqlalchemy.orm import Session

from app.actors import CurrentActor
from app.clock import Clock, get_clock
from app.db import get_session
from app.domain.enums import LineStatus
from app.schemas import (
    DEFAULT_PAGE_SIZE,
    MAX_PAGE_SIZE,
    DealerSettlementSummary,
    ManagerSettlementSummary,
    Month,
    SettlementLinesPage,
)
from app.services.settlement_confirm import confirm_settlement
from app.services.settlement_query import get_settlement_lines, get_settlement_summary

router = APIRouter()

DbSession = Annotated[Session, Depends(get_session)]
CurrentClock = Annotated[Clock, Depends(get_clock)]


@router.get(
    "/settlements",
    response_model=ManagerSettlementSummary | DealerSettlementSummary,
)
def settlement_summary(
    actor: CurrentActor,
    session: DbSession,
    clock: CurrentClock,
    month: Annotated[Month, Query()],
) -> ManagerSettlementSummary | DealerSettlementSummary:
    """Monthly settlement summary. Dealers get only their own row, without company revenue.

    A confirmed month returns its snapshot (``is_final = true``).
    """
    return get_settlement_summary(session, actor, month, clock.now())


@router.get("/settlements/lines", response_model=SettlementLinesPage)
def settlement_lines(
    actor: CurrentActor,
    session: DbSession,
    month: Annotated[Month, Query()],
    dealer_id: Annotated[int | None, Query()] = None,
    status: Annotated[LineStatus | None, Query()] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = DEFAULT_PAGE_SIZE,
) -> SettlementLinesPage:
    """Prescription lines of a month. Dealers may only request their own lines (else 403)."""
    return get_settlement_lines(
        session, actor, month=month, dealer_id=dealer_id, status=status, page=page, size=size
    )


@router.post(
    "/settlements/{month}/confirm",
    status_code=201,
    response_model=ManagerSettlementSummary,
)
def confirm_month(
    actor: CurrentActor,
    session: DbSession,
    clock: CurrentClock,
    month: Annotated[Month, Path()],
) -> ManagerSettlementSummary:
    """Confirm a month (manager only, from the 15th of the next month 00:00 KST, once)."""
    return confirm_settlement(session, actor, month, clock.now())
