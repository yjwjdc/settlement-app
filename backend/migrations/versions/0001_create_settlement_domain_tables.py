"""Create settlement domain tables (spec section 7).

Revision ID: 0001
Revises:
Create Date: 2026-12-12 09:23:00.058437

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0001"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "dealer_grades",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_dealer_grades")),
        sa.UniqueConstraint("name", name=op.f("uq_dealer_grades_name")),
    )
    op.create_table(
        "managers",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_managers")),
    )
    op.create_table(
        "pharma_companies",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("company_rate_bp", sa.Integer(), nullable=False),
        sa.Column("min_payout_amount", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "company_rate_bp >= 0", name=op.f("ck_pharma_companies_company_rate_bp_non_negative")
        ),
        sa.CheckConstraint(
            "min_payout_amount >= 0",
            name=op.f("ck_pharma_companies_min_payout_amount_non_negative"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_pharma_companies")),
    )
    op.create_table(
        "dealers",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column(
            "dealer_type",
            sa.Enum(
                "EMPLOYEE",
                "BUSINESS",
                name="dealer_type",
                native_enum=False,
                create_constraint=True,
            ),
            nullable=False,
        ),
        sa.Column("grade_id", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["grade_id"], ["dealer_grades.id"], name=op.f("fk_dealers_grade_id_dealer_grades")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_dealers")),
    )
    op.create_table(
        "products",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("pharma_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("base_rate_bp", sa.Integer(), nullable=True),
        sa.CheckConstraint(
            "base_rate_bp IS NULL OR base_rate_bp >= 0",
            name=op.f("ck_products_base_rate_bp_non_negative"),
        ),
        sa.ForeignKeyConstraint(
            ["pharma_id"],
            ["pharma_companies.id"],
            name=op.f("fk_products_pharma_id_pharma_companies"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_products")),
        sa.UniqueConstraint("id", "pharma_id", name=op.f("uq_products_id_pharma_id")),
        sa.UniqueConstraint("pharma_id", "name", name=op.f("uq_products_pharma_id_name")),
    )
    op.create_table(
        "settlements",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("month", sa.String(length=7), nullable=False),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("confirmed_by_manager_id", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "length(month) = 7"
            " AND month GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]'"
            " AND substr(month, 6, 2) BETWEEN '01' AND '12'",
            name=op.f("ck_settlements_month_format"),
        ),
        sa.ForeignKeyConstraint(
            ["confirmed_by_manager_id"],
            ["managers.id"],
            name=op.f("fk_settlements_confirmed_by_manager_id_managers"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_settlements")),
        sa.UniqueConstraint("month", name=op.f("uq_settlements_month")),
    )
    op.create_table(
        "special_rates",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("pharma_id", sa.Integer(), nullable=False),
        sa.Column("grade_id", sa.Integer(), nullable=False),
        sa.Column("rate_bp", sa.Integer(), nullable=False),
        sa.CheckConstraint("rate_bp >= 0", name=op.f("ck_special_rates_rate_bp_non_negative")),
        sa.ForeignKeyConstraint(
            ["grade_id"], ["dealer_grades.id"], name=op.f("fk_special_rates_grade_id_dealer_grades")
        ),
        sa.ForeignKeyConstraint(
            ["pharma_id"],
            ["pharma_companies.id"],
            name=op.f("fk_special_rates_pharma_id_pharma_companies"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_special_rates")),
        sa.UniqueConstraint(
            "pharma_id", "grade_id", name=op.f("uq_special_rates_pharma_id_grade_id")
        ),
    )
    op.create_table(
        "events",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("pharma_id", sa.Integer(), nullable=False),
        sa.Column("product_id", sa.Integer(), nullable=True),
        sa.Column("start_month", sa.String(length=7), nullable=False),
        sa.Column("end_month", sa.String(length=7), nullable=False),
        sa.Column("bonus_rate_bp", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "length(end_month) = 7"
            " AND end_month GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]'"
            " AND substr(end_month, 6, 2) BETWEEN '01' AND '12'",
            name=op.f("ck_events_end_month_format"),
        ),
        sa.CheckConstraint(
            "length(start_month) = 7"
            " AND start_month GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]'"
            " AND substr(start_month, 6, 2) BETWEEN '01' AND '12'",
            name=op.f("ck_events_start_month_format"),
        ),
        sa.CheckConstraint("bonus_rate_bp >= 0", name=op.f("ck_events_bonus_rate_bp_non_negative")),
        sa.CheckConstraint("start_month <= end_month", name=op.f("ck_events_month_range")),
        sa.ForeignKeyConstraint(
            ["pharma_id"],
            ["pharma_companies.id"],
            name=op.f("fk_events_pharma_id_pharma_companies"),
        ),
        sa.ForeignKeyConstraint(
            ["product_id", "pharma_id"],
            ["products.id", "products.pharma_id"],
            name="fk_events_product_id_pharma_id_products",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_events")),
    )
    op.create_table(
        "prescriptions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("dealer_id", sa.Integer(), nullable=False),
        sa.Column("product_id", sa.Integer(), nullable=False),
        sa.Column("hospital_name", sa.String(length=100), nullable=False),
        sa.Column("prescription_date", sa.Date(), nullable=False),
        sa.Column("submitted_date", sa.Date(), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("unit_price", sa.Integer(), nullable=False),
        sa.Column(
            "approval_status",
            sa.Enum(
                "PENDING",
                "APPROVED",
                "REJECTED",
                name="approval_status",
                native_enum=False,
                create_constraint=True,
            ),
            nullable=False,
        ),
        sa.CheckConstraint("quantity > 0", name=op.f("ck_prescriptions_quantity_positive")),
        sa.CheckConstraint(
            "submitted_date >= prescription_date",
            name=op.f("ck_prescriptions_submitted_after_prescribed"),
        ),
        sa.CheckConstraint(
            "unit_price >= 0", name=op.f("ck_prescriptions_unit_price_non_negative")
        ),
        sa.ForeignKeyConstraint(
            ["dealer_id"], ["dealers.id"], name=op.f("fk_prescriptions_dealer_id_dealers")
        ),
        sa.ForeignKeyConstraint(
            ["product_id"], ["products.id"], name=op.f("fk_prescriptions_product_id_products")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_prescriptions")),
    )
    with op.batch_alter_table("prescriptions", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_prescriptions_dealer_id"), ["dealer_id"], unique=False)
        batch_op.create_index(
            batch_op.f("ix_prescriptions_prescription_date"), ["prescription_date"], unique=False
        )
        batch_op.create_index(
            batch_op.f("ix_prescriptions_submitted_date"), ["submitted_date"], unique=False
        )

    op.create_table(
        "settlement_dealer_results",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("settlement_id", sa.Integer(), nullable=False),
        sa.Column("dealer_id", sa.Integer(), nullable=False),
        sa.Column("dealer_name", sa.String(length=100), nullable=False),
        sa.Column(
            "dealer_type",
            sa.Enum(
                "EMPLOYEE",
                "BUSINESS",
                name="dealer_type",
                native_enum=False,
                create_constraint=True,
            ),
            nullable=False,
        ),
        sa.Column("grade_name", sa.String(length=100), nullable=False),
        sa.Column("prescription_total", sa.Integer(), nullable=False),
        sa.Column("gross_payout", sa.Integer(), nullable=False),
        sa.Column("income_tax", sa.Integer(), nullable=False),
        sa.Column("local_tax", sa.Integer(), nullable=False),
        sa.Column("net_payout", sa.Integer(), nullable=False),
        sa.Column("company_revenue", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "dealer_type = 'BUSINESS' OR (income_tax = 0 AND local_tax = 0)",
            name=op.f("ck_settlement_dealer_results_employee_no_tax"),
        ),
        sa.CheckConstraint(
            "net_payout = gross_payout - income_tax - local_tax",
            name=op.f("ck_settlement_dealer_results_net_payout_formula"),
        ),
        sa.CheckConstraint(
            "prescription_total >= 0 AND gross_payout >= 0 AND income_tax >= 0"
            " AND local_tax >= 0 AND company_revenue >= 0",
            name=op.f("ck_settlement_dealer_results_amounts_non_negative"),
        ),
        sa.ForeignKeyConstraint(
            ["dealer_id"],
            ["dealers.id"],
            name=op.f("fk_settlement_dealer_results_dealer_id_dealers"),
        ),
        sa.ForeignKeyConstraint(
            ["settlement_id"],
            ["settlements.id"],
            name=op.f("fk_settlement_dealer_results_settlement_id_settlements"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_settlement_dealer_results")),
        sa.UniqueConstraint(
            "settlement_id",
            "dealer_id",
            name=op.f("uq_settlement_dealer_results_settlement_id_dealer_id"),
        ),
    )
    op.create_table(
        "settlement_line_results",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("settlement_id", sa.Integer(), nullable=False),
        sa.Column("prescription_id", sa.Integer(), nullable=False),
        sa.Column("dealer_id", sa.Integer(), nullable=False),
        sa.Column("dealer_name", sa.String(length=100), nullable=False),
        sa.Column("pharma_id", sa.Integer(), nullable=False),
        sa.Column("pharma_name", sa.String(length=100), nullable=False),
        sa.Column("product_id", sa.Integer(), nullable=False),
        sa.Column("product_name", sa.String(length=100), nullable=False),
        sa.Column("hospital_name", sa.String(length=100), nullable=False),
        sa.Column("prescription_date", sa.Date(), nullable=False),
        sa.Column("submitted_date", sa.Date(), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("unit_price", sa.Integer(), nullable=False),
        sa.Column("prescription_amount", sa.Integer(), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "NOT_APPROVED",
                "OTHER_MONTH",
                "NO_RATE",
                "BELOW_MINIMUM",
                "PAID",
                name="line_status",
                native_enum=False,
                create_constraint=True,
            ),
            nullable=False,
        ),
        sa.Column("applied_rate_bp", sa.Integer(), nullable=True),
        sa.Column("payout", sa.Integer(), nullable=False),
        sa.Column("company_revenue", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "status = 'PAID' OR payout = 0",
            name=op.f("ck_settlement_line_results_payout_only_when_paid"),
        ),
        sa.CheckConstraint(
            "applied_rate_bp IS NULL OR applied_rate_bp >= 0",
            name=op.f("ck_settlement_line_results_applied_rate_bp_non_negative"),
        ),
        sa.CheckConstraint(
            "payout >= 0 AND company_revenue >= 0",
            name=op.f("ck_settlement_line_results_amounts_non_negative"),
        ),
        sa.CheckConstraint(
            "prescription_amount = quantity * unit_price",
            name=op.f("ck_settlement_line_results_prescription_amount_formula"),
        ),
        sa.CheckConstraint(
            "quantity > 0", name=op.f("ck_settlement_line_results_quantity_positive")
        ),
        sa.CheckConstraint(
            "submitted_date >= prescription_date",
            name=op.f("ck_settlement_line_results_submitted_after_prescribed"),
        ),
        sa.CheckConstraint(
            "unit_price >= 0", name=op.f("ck_settlement_line_results_unit_price_non_negative")
        ),
        sa.ForeignKeyConstraint(
            ["dealer_id"], ["dealers.id"], name=op.f("fk_settlement_line_results_dealer_id_dealers")
        ),
        sa.ForeignKeyConstraint(
            ["pharma_id"],
            ["pharma_companies.id"],
            name=op.f("fk_settlement_line_results_pharma_id_pharma_companies"),
        ),
        sa.ForeignKeyConstraint(
            ["prescription_id"],
            ["prescriptions.id"],
            name=op.f("fk_settlement_line_results_prescription_id_prescriptions"),
        ),
        sa.ForeignKeyConstraint(
            ["product_id"],
            ["products.id"],
            name=op.f("fk_settlement_line_results_product_id_products"),
        ),
        sa.ForeignKeyConstraint(
            ["settlement_id"],
            ["settlements.id"],
            name=op.f("fk_settlement_line_results_settlement_id_settlements"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_settlement_line_results")),
        sa.UniqueConstraint(
            "settlement_id",
            "prescription_id",
            name=op.f("uq_settlement_line_results_settlement_id_prescription_id"),
        ),
    )


def downgrade() -> None:
    op.drop_table("settlement_line_results")
    op.drop_table("settlement_dealer_results")
    with op.batch_alter_table("prescriptions", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_prescriptions_submitted_date"))
        batch_op.drop_index(batch_op.f("ix_prescriptions_prescription_date"))
        batch_op.drop_index(batch_op.f("ix_prescriptions_dealer_id"))

    op.drop_table("prescriptions")
    op.drop_table("events")
    op.drop_table("special_rates")
    op.drop_table("settlements")
    op.drop_table("products")
    op.drop_table("dealers")
    op.drop_table("pharma_companies")
    op.drop_table("managers")
    op.drop_table("dealer_grades")
