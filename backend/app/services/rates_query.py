"""Commission rate table of a month (spec 6.2, 6.3, 6.8, 8 ``GET /api/rates``).

One row per (dealer, product), ordered by dealer id, pharma id, product id. Rates use the
calculation engine's own rule functions (``resolve_rate``, ``max_event_bonus``), so the
applied rate shown here is exactly the rate the settlement engine applies.

A fixed number of queries per request (no N+1): optional pharma existence check, dealers
with grade names, products with their pharma, special rates and the month's events. Only
the requested page of the dealer x product grid is materialized.
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.actors import Actor
from app.domain.settlement_engine import (
    DealerInput,
    EventInput,
    ProductInput,
    SpecialRateInput,
    max_event_bonus,
    resolve_rate,
)
from app.errors import NotFoundError
from app.models import Dealer, DealerGrade, Event, PharmaCompany, Product, SpecialRate
from app.schemas import (
    DealerRateItem,
    DealerRatesPage,
    ManagerRateItem,
    ManagerRatesPage,
    PharmaCompanyResponse,
    format_rate_bp,
)
from app.services.settlement_query import authorized_dealer_id


def get_rates(
    session: Session,
    actor: Actor,
    *,
    month: str,
    pharma_id: int | None,
    dealer_id: int | None,
    page: int,
    size: int,
) -> ManagerRatesPage | DealerRatesPage:
    """Rates of ``month``: all dealers for a manager (with company rate), own rows for a dealer.

    A dealer naming another dealer gets 403; an unknown pharma or (manager) dealer filter 404.
    """
    target = authorized_dealer_id(actor, dealer_id)
    if pharma_id is not None and session.get(PharmaCompany, pharma_id) is None:
        raise NotFoundError("요청한 제약사를 찾을 수 없습니다.")

    dealer_query = (
        select(Dealer.id, Dealer.name, Dealer.dealer_type, Dealer.grade_id, DealerGrade.name)
        .join(DealerGrade, Dealer.grade_id == DealerGrade.id)
        .order_by(Dealer.id)
    )
    if target is not None:
        dealer_query = dealer_query.where(Dealer.id == target)
    dealers = session.execute(dealer_query).all()
    if target is not None and not dealers:
        raise NotFoundError("요청한 딜러를 찾을 수 없습니다.")

    product_query = (
        select(Product, PharmaCompany.name, PharmaCompany.company_rate_bp)
        .join(PharmaCompany, Product.pharma_id == PharmaCompany.id)
        .order_by(Product.pharma_id, Product.id)
    )
    special_query = select(SpecialRate)
    event_query = select(Event).where(Event.start_month <= month, Event.end_month >= month)
    if pharma_id is not None:
        product_query = product_query.where(Product.pharma_id == pharma_id)
        special_query = special_query.where(SpecialRate.pharma_id == pharma_id)
        event_query = event_query.where(Event.pharma_id == pharma_id)
    products = session.execute(product_query).all()
    special_rates = tuple(
        SpecialRateInput(pharma_id=s.pharma_id, grade_id=s.grade_id, rate_bp=s.rate_bp)
        for s in session.scalars(special_query)
    )
    events = tuple(
        EventInput(
            id=e.id,
            pharma_id=e.pharma_id,
            product_id=e.product_id,
            start_month=e.start_month,
            end_month=e.end_month,
            bonus_rate_bp=e.bonus_rate_bp,
        )
        for e in session.scalars(event_query)
    )

    total = len(dealers) * len(products)
    offset = (page - 1) * size
    manager_items: list[ManagerRateItem] = []
    for index in range(offset, min(total, offset + size)):
        dealer_row = dealers[index // len(products)]
        product, pharma_name, company_rate_bp = products[index % len(products)]
        product_input = ProductInput(
            id=product.id, pharma_id=product.pharma_id, base_rate_bp=product.base_rate_bp
        )
        breakdown = resolve_rate(
            month=month,
            dealer=DealerInput(id=dealer_row[0], dealer_type=dealer_row[2], grade_id=dealer_row[3]),
            product=product_input,
            special_rates=special_rates,
            events=events,
        )
        manager_items.append(
            ManagerRateItem(
                dealer_id=dealer_row[0],
                dealer_name=dealer_row[1],
                grade_name=dealer_row[4],
                pharma_id=product.pharma_id,
                pharma_name=pharma_name,
                product_id=product.id,
                product_name=product.name,
                base_rate=format_rate_bp(breakdown.base_rate_bp),
                special_rate=format_rate_bp(breakdown.special_rate_bp),
                event_bonus_rate=format_rate_bp(
                    max_event_bonus(month=month, product=product_input, events=events)
                ),
                applied_rate=format_rate_bp(breakdown.applied_rate_bp),
                company_rate=format_rate_bp(company_rate_bp),
            )
        )

    if actor.is_manager:
        return ManagerRatesPage(month=month, page=page, size=size, total=total, items=manager_items)
    return DealerRatesPage(
        month=month,
        page=page,
        size=size,
        total=total,
        items=[
            DealerRateItem(**item.model_dump(exclude={"company_rate"})) for item in manager_items
        ],
    )


def list_pharma_companies(session: Session) -> list[PharmaCompanyResponse]:
    """Pharma filter options: ``{id, name}`` only, ordered by name (then id)."""
    rows = session.execute(
        select(PharmaCompany.id, PharmaCompany.name).order_by(PharmaCompany.name, PharmaCompany.id)
    )
    return [PharmaCompanyResponse(id=pharma_id, name=name) for pharma_id, name in rows]
