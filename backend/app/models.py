"""SQLAlchemy models for the settlement domain (spec section 7).

Conventions:
- Rates are integer basis points (1 bp = 0.01%, 12.5% -> 1250).
- Amounts are integer won.
- Months are ``YYYY-MM`` strings; prescription/submitted months are derived from dates
  and never stored on ``prescriptions``.
"""

from datetime import date, datetime
from enum import StrEnum

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base

NAME_LENGTH = 100


class DealerType(StrEnum):
    EMPLOYEE = "EMPLOYEE"  # 근로소득자: 원천징수 없음
    BUSINESS = "BUSINESS"  # 개인사업자: 3% + 지방소득세


class ApprovalStatus(StrEnum):
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


class LineStatus(StrEnum):
    """Settlement line status (spec 6.1), in priority order."""

    NOT_APPROVED = "NOT_APPROVED"
    OTHER_MONTH = "OTHER_MONTH"
    NO_RATE = "NO_RATE"
    BELOW_MINIMUM = "BELOW_MINIMUM"
    PAID = "PAID"


def month_of(value: date) -> str:
    """Return the ``YYYY-MM`` month of a date."""
    return f"{value.year:04d}-{value.month:02d}"


def _month_format(column: str) -> str:
    """SQL condition: ``column`` is a ``YYYY-MM`` string with month 01-12."""
    return (
        f"length({column}) = 7"
        f" AND {column} GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]'"
        f" AND substr({column}, 6, 2) BETWEEN '01' AND '12'"
    )


def _enum(enum_class: type[StrEnum], name: str) -> Enum:
    # Stored as VARCHAR with a CHECK constraint listing the allowed values.
    return Enum(
        enum_class,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=max(len(member.value) for member in enum_class),
        validate_strings=True,
    )


class Manager(Base):
    __tablename__ = "managers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(NAME_LENGTH))


class DealerGrade(Base):
    __tablename__ = "dealer_grades"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(NAME_LENGTH), unique=True)


class Dealer(Base):
    __tablename__ = "dealers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(NAME_LENGTH))
    dealer_type: Mapped[DealerType] = mapped_column(_enum(DealerType, "dealer_type"))
    grade_id: Mapped[int] = mapped_column(ForeignKey("dealer_grades.id"))


class PharmaCompany(Base):
    __tablename__ = "pharma_companies"
    __table_args__ = (
        CheckConstraint("company_rate_bp >= 0", name="company_rate_bp_non_negative"),
        CheckConstraint("min_payout_amount >= 0", name="min_payout_amount_non_negative"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(NAME_LENGTH))
    company_rate_bp: Mapped[int] = mapped_column(Integer)
    # 0 means "no minimum" (spec 6.4).
    min_payout_amount: Mapped[int] = mapped_column(Integer, default=0)


class Product(Base):
    __tablename__ = "products"
    __table_args__ = (
        UniqueConstraint("pharma_id", "name"),
        # Target of the events (product_id, pharma_id) composite foreign key.
        UniqueConstraint("id", "pharma_id"),
        CheckConstraint(
            "base_rate_bp IS NULL OR base_rate_bp >= 0", name="base_rate_bp_non_negative"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    pharma_id: Mapped[int] = mapped_column(ForeignKey("pharma_companies.id"))
    name: Mapped[str] = mapped_column(String(NAME_LENGTH))
    base_rate_bp: Mapped[int | None] = mapped_column(Integer)


class SpecialRate(Base):
    __tablename__ = "special_rates"
    __table_args__ = (
        UniqueConstraint("pharma_id", "grade_id"),
        CheckConstraint("rate_bp >= 0", name="rate_bp_non_negative"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    pharma_id: Mapped[int] = mapped_column(ForeignKey("pharma_companies.id"))
    grade_id: Mapped[int] = mapped_column(ForeignKey("dealer_grades.id"))
    rate_bp: Mapped[int] = mapped_column(Integer)


class Event(Base):
    __tablename__ = "events"
    __table_args__ = (
        # "Event product belongs to the event pharma": the pair must exist in products.
        # A NULL product_id (pharma-wide event) is not checked (SQL MATCH SIMPLE).
        ForeignKeyConstraint(
            ["product_id", "pharma_id"],
            ["products.id", "products.pharma_id"],
            name="fk_events_product_id_pharma_id_products",
        ),
        CheckConstraint("start_month <= end_month", name="month_range"),
        CheckConstraint(_month_format("start_month"), name="start_month_format"),
        CheckConstraint(_month_format("end_month"), name="end_month_format"),
        CheckConstraint("bonus_rate_bp >= 0", name="bonus_rate_bp_non_negative"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(NAME_LENGTH))
    pharma_id: Mapped[int] = mapped_column(ForeignKey("pharma_companies.id"))
    product_id: Mapped[int | None] = mapped_column(Integer)
    start_month: Mapped[str] = mapped_column(String(7))
    end_month: Mapped[str] = mapped_column(String(7))
    bonus_rate_bp: Mapped[int] = mapped_column(Integer)


class Prescription(Base):
    __tablename__ = "prescriptions"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="quantity_positive"),
        CheckConstraint("unit_price >= 0", name="unit_price_non_negative"),
        CheckConstraint("submitted_date >= prescription_date", name="submitted_after_prescribed"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    dealer_id: Mapped[int] = mapped_column(ForeignKey("dealers.id"), index=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"))
    hospital_name: Mapped[str] = mapped_column(String(NAME_LENGTH))
    prescription_date: Mapped[date] = mapped_column(Date, index=True)
    submitted_date: Mapped[date] = mapped_column(Date, index=True)
    quantity: Mapped[int] = mapped_column(Integer)
    unit_price: Mapped[int] = mapped_column(Integer)
    approval_status: Mapped[ApprovalStatus] = mapped_column(
        _enum(ApprovalStatus, "approval_status")
    )

    @property
    def prescription_month(self) -> str:
        return month_of(self.prescription_date)

    @property
    def submitted_month(self) -> str:
        return month_of(self.submitted_date)


class Settlement(Base):
    __tablename__ = "settlements"
    __table_args__ = (CheckConstraint(_month_format("month"), name="month_format"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    # Unique: a month is confirmed at most once, also under concurrent requests.
    month: Mapped[str] = mapped_column(String(7), unique=True)
    confirmed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    confirmed_by_manager_id: Mapped[int] = mapped_column(ForeignKey("managers.id"))


class SettlementDealerResult(Base):
    """Per-dealer snapshot of a confirmed month (display names copied, spec 7)."""

    __tablename__ = "settlement_dealer_results"
    __table_args__ = (
        UniqueConstraint("settlement_id", "dealer_id"),
        CheckConstraint(
            "prescription_total >= 0 AND gross_payout >= 0 AND income_tax >= 0"
            " AND local_tax >= 0 AND company_revenue >= 0",
            name="amounts_non_negative",
        ),
        CheckConstraint(
            "net_payout = gross_payout - income_tax - local_tax", name="net_payout_formula"
        ),
        CheckConstraint(
            "dealer_type = 'BUSINESS' OR (income_tax = 0 AND local_tax = 0)",
            name="employee_no_tax",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    settlement_id: Mapped[int] = mapped_column(ForeignKey("settlements.id"))
    dealer_id: Mapped[int] = mapped_column(ForeignKey("dealers.id"))
    dealer_name: Mapped[str] = mapped_column(String(NAME_LENGTH))
    dealer_type: Mapped[DealerType] = mapped_column(_enum(DealerType, "dealer_type"))
    grade_name: Mapped[str] = mapped_column(String(NAME_LENGTH))
    prescription_total: Mapped[int] = mapped_column(Integer)
    gross_payout: Mapped[int] = mapped_column(Integer)
    income_tax: Mapped[int] = mapped_column(Integer)
    local_tax: Mapped[int] = mapped_column(Integer)
    net_payout: Mapped[int] = mapped_column(Integer)
    company_revenue: Mapped[int] = mapped_column(Integer)


class SettlementLineResult(Base):
    """Per-line snapshot of a confirmed month.

    Holds every field of the prescription detail modal (dates, names, quantity, price,
    amount, rate, payout, status) so a confirmed month renders identically after any
    later master or prescription change (invariant 5).
    """

    __tablename__ = "settlement_line_results"
    __table_args__ = (
        UniqueConstraint("settlement_id", "prescription_id"),
        CheckConstraint("quantity > 0", name="quantity_positive"),
        CheckConstraint("unit_price >= 0", name="unit_price_non_negative"),
        CheckConstraint(
            "prescription_amount = quantity * unit_price", name="prescription_amount_formula"
        ),
        CheckConstraint("submitted_date >= prescription_date", name="submitted_after_prescribed"),
        CheckConstraint(
            "applied_rate_bp IS NULL OR applied_rate_bp >= 0",
            name="applied_rate_bp_non_negative",
        ),
        CheckConstraint("payout >= 0 AND company_revenue >= 0", name="amounts_non_negative"),
        # Invariant 1: lines that are not PAID never pay out.
        CheckConstraint("status = 'PAID' OR payout = 0", name="payout_only_when_paid"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    settlement_id: Mapped[int] = mapped_column(ForeignKey("settlements.id"))
    prescription_id: Mapped[int] = mapped_column(ForeignKey("prescriptions.id"))
    dealer_id: Mapped[int] = mapped_column(ForeignKey("dealers.id"))
    dealer_name: Mapped[str] = mapped_column(String(NAME_LENGTH))
    pharma_id: Mapped[int] = mapped_column(ForeignKey("pharma_companies.id"))
    pharma_name: Mapped[str] = mapped_column(String(NAME_LENGTH))
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"))
    product_name: Mapped[str] = mapped_column(String(NAME_LENGTH))
    hospital_name: Mapped[str] = mapped_column(String(NAME_LENGTH))
    prescription_date: Mapped[date] = mapped_column(Date)
    submitted_date: Mapped[date] = mapped_column(Date)
    quantity: Mapped[int] = mapped_column(Integer)
    unit_price: Mapped[int] = mapped_column(Integer)
    prescription_amount: Mapped[int] = mapped_column(Integer)
    status: Mapped[LineStatus] = mapped_column(_enum(LineStatus, "line_status"))
    applied_rate_bp: Mapped[int | None] = mapped_column(Integer)
    payout: Mapped[int] = mapped_column(Integer)
    company_revenue: Mapped[int] = mapped_column(Integer)
