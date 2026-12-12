"""Explicit request/response schemas of the settlement API (spec 8.1).

Manager and dealer summaries are separate models: the dealer models have no
``company_revenue`` field at all, so it can never leak into a dealer response
(invariant 8). ``extra="forbid"`` keeps the two shapes mutually exclusive.
"""

from datetime import date, datetime
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict

from app.actors import ActorType
from app.domain.enums import DealerType, LineStatus
from app.domain.months import validate_month

# Query parameter type: ``YYYY-MM`` validated by the domain helper (422 on error).
Month = Annotated[str, AfterValidator(validate_month)]

DEFAULT_PAGE_SIZE = 50
MAX_PAGE_SIZE = 100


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


class DealerSettlementRow(_Response):
    dealer_id: int
    dealer_name: str
    dealer_type: DealerType
    grade_name: str
    prescription_total: int
    gross_payout: int
    income_tax: int
    local_tax: int
    net_payout: int


class ManagerSettlementRow(DealerSettlementRow):
    company_revenue: int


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
    is_final: bool
    confirmable_at: datetime
    confirmed_at: datetime | None
    can_confirm: bool


class DealerSettlementSummary(_SettlementSummaryBase):
    rows: list[DealerSettlementRow]
    totals: DealerSettlementTotals


class ManagerSettlementSummary(_SettlementSummaryBase):
    rows: list[ManagerSettlementRow]
    totals: ManagerSettlementTotals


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


class SettlementLinesPage(_Response):
    month: str
    is_final: bool
    page: int
    size: int
    total: int
    items: list[SettlementLineItem]
