"""Explicit request/response schemas of the settlement API (spec 8.1).

Manager and dealer summaries (and rate items) are separate models: the dealer models have
no ``company_revenue`` / ``company_rate`` field at all, so they can never leak into a
dealer response (invariant 8). ``extra="forbid"`` keeps the two shapes mutually exclusive.
"""

from datetime import date, datetime
from typing import Annotated, overload

from pydantic import AfterValidator, BaseModel, ConfigDict

from app.actors import ActorType
from app.domain.enums import DealerType, LineStatus
from app.domain.months import validate_month

# Query parameter type: ``YYYY-MM`` validated by the domain helper (422 on error).
Month = Annotated[str, AfterValidator(validate_month)]

DEFAULT_PAGE_SIZE = 50
MAX_PAGE_SIZE = 100


@overload
def format_rate_bp(rate_bp: int) -> str: ...
@overload
def format_rate_bp(rate_bp: int | None) -> str | None: ...
def format_rate_bp(rate_bp: int | None) -> str | None:
    """Basis points as a percent string with two decimals (1250 -> ``"12.50"``)."""
    if rate_bp is None:
        return None
    return f"{rate_bp // 100}.{rate_bp % 100:02d}"


class _Response(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ActorResponse(_Response):
    type: ActorType
    id: int
    name: str


# --- GET /api/settlements -----------------------------------------------------------


class _SettlementRowBase(_Response):
    dealer_id: int
    dealer_name: str
    dealer_type: DealerType
    grade_name: str
    prescription_total: int
    gross_payout: int
    income_tax: int
    local_tax: int
    net_payout: int


class DealerSettlementRow(_SettlementRowBase):
    """Dealer-actor row: no ``company_revenue`` and no ``can_confirm`` (spec 8.1)."""

    is_final: bool
    confirmed_at: datetime | None


class ManagerSettlementRow(_SettlementRowBase):
    company_revenue: int
    is_final: bool
    confirmed_at: datetime | None
    can_confirm: bool


class DealerSettlementTotals(_Response):
    prescription_total: int
    gross_payout: int
    income_tax: int
    local_tax: int
    net_payout: int


class ManagerSettlementTotals(DealerSettlementTotals):
    company_revenue: int


class _SettlementSummaryBase(_Response):
    month: str
    confirmable_at: datetime
    dealer_count: int
    confirmed_count: int


class DealerSettlementSummary(_SettlementSummaryBase):
    rows: list[DealerSettlementRow]
    totals: DealerSettlementTotals
    confirmed_totals: DealerSettlementTotals


class ManagerSettlementSummary(_SettlementSummaryBase):
    rows: list[ManagerSettlementRow]
    totals: ManagerSettlementTotals
    confirmed_totals: ManagerSettlementTotals


# --- GET /api/settlements/lines -----------------------------------------------------


class SettlementLineItem(_Response):
    prescription_id: int
    dealer_id: int
    dealer_name: str
    pharma_id: int
    pharma_name: str
    product_id: int
    product_name: str
    hospital_name: str
    prescription_date: date
    submitted_date: date
    prescription_month: str
    submitted_month: str
    quantity: int
    unit_price: int
    prescription_amount: int
    applied_rate: str | None
    payout: int
    status: LineStatus
    is_final: bool


class SettlementLinesPage(_Response):
    month: str
    is_final: bool
    page: int
    size: int
    total: int
    items: list[SettlementLineItem]


# --- GET /api/rates -----------------------------------------------------------------


class DealerRateItem(_Response):
    dealer_id: int
    dealer_name: str
    grade_name: str
    pharma_id: int
    pharma_name: str
    product_id: int
    product_name: str
    base_rate: str | None
    special_rate: str | None
    event_bonus_rate: str | None
    applied_rate: str | None


class ManagerRateItem(DealerRateItem):
    company_rate: str


class _RatesPageBase(_Response):
    month: str
    page: int
    size: int
    total: int


class DealerRatesPage(_RatesPageBase):
    items: list[DealerRateItem]


class ManagerRatesPage(_RatesPageBase):
    items: list[ManagerRateItem]


# --- GET /api/pharma-companies ------------------------------------------------------


class PharmaCompanyResponse(_Response):
    id: int
    name: str
