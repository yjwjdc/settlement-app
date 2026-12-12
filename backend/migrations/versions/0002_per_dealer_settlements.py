"""Per-dealer settlement confirmation (spec 7, change 3).

``settlements`` gains ``dealer_id`` (FK ``dealers``, NOT NULL) and its unique key moves
from ``month`` to ``(month, dealer_id)``: one confirmation per (month, dealer).

Existing data (upgrade): a month-level confirmation is split into one confirmation per
dealer that has a snapshot row in ``settlement_dealer_results``. The first dealer keeps the
original ``settlements`` row; every other dealer gets a new row with the same month,
``confirmed_at`` and ``confirmed_by_manager_id``, and that dealer's dealer/line snapshot
rows are re-pointed to it. Snapshot values are never changed. A month-level confirmation
without any dealer snapshot has no dealer to belong to and is deleted (with its line rows,
which cannot exist without a dealer row when written by the application).
The Seeder never inserts confirmations, so a seeded database has nothing to convert.

Downgrade merges the per-dealer confirmations of each month back into the one with the
lowest id (earliest confirmation) and re-points the snapshot rows to it. The per-dealer
``confirmed_at`` values of the merged rows are lost, and a partially confirmed month becomes
a fully confirmed month in the old model.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-12 15:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0002"
down_revision: str | Sequence[str] | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _split_month_confirmations(connection: sa.Connection) -> None:
    settlements = connection.execute(
        sa.text("SELECT id, month, confirmed_at, confirmed_by_manager_id FROM settlements")
    ).all()
    for settlement_id, month, confirmed_at, manager_id in settlements:
        dealer_ids = (
            connection.execute(
                sa.text(
                    "SELECT dealer_id FROM settlement_dealer_results"
                    " WHERE settlement_id = :sid ORDER BY dealer_id"
                ),
                {"sid": settlement_id},
            )
            .scalars()
            .all()
        )
        if not dealer_ids:
            connection.execute(
                sa.text("DELETE FROM settlement_line_results WHERE settlement_id = :sid"),
                {"sid": settlement_id},
            )
            connection.execute(
                sa.text("DELETE FROM settlements WHERE id = :sid"), {"sid": settlement_id}
            )
            continue
        first, *others = dealer_ids
        connection.execute(
            sa.text("UPDATE settlements SET dealer_id = :did WHERE id = :sid"),
            {"did": first, "sid": settlement_id},
        )
        for dealer_id in others:
            new_id = connection.execute(
                sa.text(
                    "INSERT INTO settlements"
                    " (month, dealer_id, confirmed_at, confirmed_by_manager_id)"
                    " VALUES (:month, :did, :at, :mid)"
                ),
                {"month": month, "did": dealer_id, "at": confirmed_at, "mid": manager_id},
            ).lastrowid
            for table in ("settlement_dealer_results", "settlement_line_results"):
                connection.execute(
                    sa.text(
                        f"UPDATE {table} SET settlement_id = :new"  # noqa: S608 (fixed names)
                        " WHERE settlement_id = :old AND dealer_id = :did"
                    ),
                    {"new": new_id, "old": settlement_id, "did": dealer_id},
                )


def _merge_dealer_confirmations(connection: sa.Connection) -> None:
    months = connection.execute(
        sa.text("SELECT month, min(id) FROM settlements GROUP BY month")
    ).all()
    for month, keep_id in months:
        for table in ("settlement_dealer_results", "settlement_line_results"):
            connection.execute(
                sa.text(
                    f"UPDATE {table} SET settlement_id = :keep"  # noqa: S608 (fixed names)
                    " WHERE settlement_id IN"
                    " (SELECT id FROM settlements WHERE month = :month AND id != :keep)"
                ),
                {"keep": keep_id, "month": month},
            )
        connection.execute(
            sa.text("DELETE FROM settlements WHERE month = :month AND id != :keep"),
            {"keep": keep_id, "month": month},
        )


def upgrade() -> None:
    with op.batch_alter_table("settlements", schema=None) as batch_op:
        batch_op.add_column(sa.Column("dealer_id", sa.Integer(), nullable=True))
        batch_op.drop_constraint(batch_op.f("uq_settlements_month"), type_="unique")

    _split_month_confirmations(op.get_bind())

    with op.batch_alter_table("settlements", schema=None) as batch_op:
        batch_op.alter_column("dealer_id", existing_type=sa.Integer(), nullable=False)
        batch_op.create_foreign_key(
            batch_op.f("fk_settlements_dealer_id_dealers"), "dealers", ["dealer_id"], ["id"]
        )
        batch_op.create_unique_constraint(
            batch_op.f("uq_settlements_month_dealer_id"), ["month", "dealer_id"]
        )


def downgrade() -> None:
    _merge_dealer_confirmations(op.get_bind())

    with op.batch_alter_table("settlements", schema=None) as batch_op:
        batch_op.drop_constraint(batch_op.f("uq_settlements_month_dealer_id"), type_="unique")
        batch_op.drop_constraint(batch_op.f("fk_settlements_dealer_id_dealers"), type_="foreignkey")
        batch_op.drop_column("dealer_id")
        batch_op.create_unique_constraint(batch_op.f("uq_settlements_month"), ["month"])
