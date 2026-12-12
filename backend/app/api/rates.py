from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.actors import CurrentActor
from app.db import get_session
from app.schemas import (
    DEFAULT_PAGE_SIZE,
    MAX_PAGE_SIZE,
    DealerRatesPage,
    ManagerRatesPage,
    Month,
    PharmaCompanyResponse,
)
from app.services.rates_query import get_rates, list_pharma_companies

router = APIRouter()

DbSession = Annotated[Session, Depends(get_session)]


@router.get("/rates", response_model=ManagerRatesPage | DealerRatesPage)
def rates(
    actor: CurrentActor,
    session: DbSession,
    month: Annotated[Month, Query()],
    pharma_id: Annotated[int | None, Query()] = None,
    dealer_id: Annotated[int | None, Query()] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = DEFAULT_PAGE_SIZE,
) -> ManagerRatesPage | DealerRatesPage:
    """Rates per (dealer, product) of a month. Dealers get own rows without company rate."""
    return get_rates(
        session,
        actor,
        month=month,
        pharma_id=pharma_id,
        dealer_id=dealer_id,
        page=page,
        size=size,
    )


@router.get("/pharma-companies", response_model=list[PharmaCompanyResponse])
def pharma_companies(actor: CurrentActor, session: DbSession) -> list[PharmaCompanyResponse]:
    """Pharma filter options ``[{id, name}]`` ordered by name. Requires actor headers."""
    return list_pharma_companies(session)
