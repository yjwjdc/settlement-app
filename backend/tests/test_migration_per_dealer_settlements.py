"""Issue #18: migration 0002 - per-dealer settlements (spec 7, change 3).

``settlements`` gains ``dealer_id`` (FK dealers, NOT NULL) and its unique key moves from
``month`` to ``(month, dealer_id)``. Month-level confirmations that already exist are split
into one confirmation per snapshotted dealer (snapshot rows are kept and re-pointed);
a month-level confirmation without any dealer snapshot has no dealer and is dropped.
Downgrade merges the per-dealer confirmations of a month back into one row.
"""

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

BACKEND_DIR = Path(__file__).resolve().parent.parent


@pytest.fixture
def url(tmp_path: Path) -> str:
    return f"sqlite:///{(tmp_path / 'migration.db').as_posix()}"


@pytest.fixture
def config(url: str) -> Config:
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", url)
    return cfg


@pytest.fixture
def engine(url: str) -> Iterator[Engine]:
    eng = create_engine(url)
    try:
        yield eng
    finally:
        eng.dispose()


def _exec(engine: Engine, sql: str, **params: Any) -> None:
    with engine.begin() as connection:
        connection.execute(text(sql), params)


def _rows(engine: Engine, sql: str) -> list[tuple[Any, ...]]:
    with engine.connect() as connection:
        return [tuple(r) for r in connection.execute(text(sql)).all()]


_DEALER_RESULT_SQL = (
    "INSERT INTO settlement_dealer_results (settlement_id, dealer_id, dealer_name,"
    " dealer_type, grade_name, prescription_total, gross_payout, income_tax, local_tax,"
    " net_payout, company_revenue) VALUES (:sid, :did, 'd', 'EMPLOYEE', 'g', :total, :gross,"
    " 0, 0, :gross, 0)"
)
_LINE_RESULT_SQL = (
    "INSERT INTO settlement_line_results (settlement_id, prescription_id, dealer_id,"
    " dealer_name, pharma_id, pharma_name, product_id, product_name, hospital_name,"
    " prescription_date, submitted_date, quantity, unit_price, prescription_amount,"
    " status, applied_rate_bp, payout, company_revenue) VALUES"
    " (:sid, :pid, :did, 'd', 1, 'p', 1, 'x', 'h',"
    " '2026-10-01', '2026-10-01', 1, 1000, 1000, 'PAID', 1000, 100, 0)"
)


def _add_dealer_result(engine: Engine, settlement_id: int, dealer_id: int, gross: int) -> None:
    _exec(
        engine, _DEALER_RESULT_SQL, sid=settlement_id, did=dealer_id, total=gross * 10, gross=gross
    )


def _add_line_result(
    engine: Engine, settlement_id: int, prescription_id: int, dealer_id: int
) -> None:
    _exec(engine, _LINE_RESULT_SQL, sid=settlement_id, pid=prescription_id, did=dealer_id)


def _seed_month_level_data(engine: Engine) -> None:
    """Revision 0001 data: 2026-10 confirmed with 2 dealers, 2026-09 with no snapshot."""
    _exec(engine, "INSERT INTO managers (id, name) VALUES (1, 'm')")
    _exec(engine, "INSERT INTO dealer_grades (id, name) VALUES (1, 'g')")
    _exec(
        engine,
        "INSERT INTO dealers (id, name, dealer_type, grade_id)"
        " VALUES (1, 'd1', 'EMPLOYEE', 1), (2, 'd2', 'EMPLOYEE', 1), (3, 'd3', 'EMPLOYEE', 1)",
    )
    _exec(
        engine,
        "INSERT INTO pharma_companies (id, name, company_rate_bp, min_payout_amount)"
        " VALUES (1, 'p', 0, 0)",
    )
    _exec(engine, "INSERT INTO products (id, pharma_id, name, base_rate_bp) VALUES (1, 1, 'x', 1)")
    _exec(
        engine,
        "INSERT INTO prescriptions (id, dealer_id, product_id, hospital_name, prescription_date,"
        " submitted_date, quantity, unit_price, approval_status) VALUES"
        " (1, 1, 1, 'h', '2026-10-01', '2026-10-01', 1, 1000, 'APPROVED'),"
        " (2, 2, 1, 'h', '2026-10-01', '2026-10-01', 1, 1000, 'APPROVED'),"
        " (3, 2, 1, 'h', '2026-10-01', '2026-10-01', 1, 1000, 'APPROVED')",
    )
    _exec(
        engine,
        "INSERT INTO settlements (id, month, confirmed_at, confirmed_by_manager_id) VALUES"
        " (1, '2026-10', '2026-11-15 00:00:00', 1), (2, '2026-09', '2026-10-15 00:00:00', 1)",
    )
    _add_dealer_result(engine, 1, 1, 100)
    _add_dealer_result(engine, 1, 2, 200)
    _add_line_result(engine, 1, 1, 1)
    _add_line_result(engine, 1, 2, 2)
    _add_line_result(engine, 1, 3, 2)


def test_upgrade_adds_dealer_id_and_month_dealer_unique(config: Config, engine: Engine) -> None:
    command.upgrade(config, "head")

    inspector = inspect(engine)
    columns = {c["name"]: c for c in inspector.get_columns("settlements")}
    assert columns["dealer_id"]["nullable"] is False
    uniques = {tuple(u["column_names"]) for u in inspector.get_unique_constraints("settlements")}
    assert ("month", "dealer_id") in uniques
    assert ("month",) not in uniques
    fks = {
        (tuple(fk["constrained_columns"]), fk["referred_table"])
        for fk in inspector.get_foreign_keys("settlements")
    }
    assert (("dealer_id",), "dealers") in fks
    assert (("confirmed_by_manager_id",), "managers") in fks


def test_upgrade_splits_existing_month_confirmations_per_dealer(
    config: Config, engine: Engine
) -> None:
    command.upgrade(config, "0001")
    _seed_month_level_data(engine)

    command.upgrade(config, "head")

    settlements = _rows(
        engine,
        "SELECT id, month, dealer_id, confirmed_at, confirmed_by_manager_id FROM settlements"
        " ORDER BY dealer_id",
    )
    # 2026-09 had no dealer snapshot -> dropped; 2026-10 -> one row per dealer.
    assert [(s[1], s[2], s[3], s[4]) for s in settlements] == [
        ("2026-10", 1, "2026-11-15 00:00:00", 1),
        ("2026-10", 2, "2026-11-15 00:00:00", 1),
    ]
    by_dealer = {s[2]: s[0] for s in settlements}
    dealer_results = _rows(
        engine, "SELECT dealer_id, settlement_id, gross_payout FROM settlement_dealer_results"
    )
    assert sorted(dealer_results) == [(1, by_dealer[1], 100), (2, by_dealer[2], 200)]
    lines = _rows(
        engine, "SELECT prescription_id, dealer_id, settlement_id FROM settlement_line_results"
    )
    assert sorted(lines) == [
        (1, 1, by_dealer[1]),
        (2, 2, by_dealer[2]),
        (3, 2, by_dealer[2]),
    ]

    # The new unique key and FK are enforced on the migrated data.
    with pytest.raises(IntegrityError):
        _exec(
            engine,
            "INSERT INTO settlements (month, dealer_id, confirmed_at, confirmed_by_manager_id)"
            " VALUES ('2026-10', 1, '2026-12-01 00:00:00', 1)",
        )
    _exec(
        engine,
        "INSERT INTO settlements (month, dealer_id, confirmed_at, confirmed_by_manager_id)"
        " VALUES ('2026-10', 3, '2026-12-01 00:00:00', 1)",
    )


def test_downgrade_merges_per_dealer_confirmations_into_month(
    config: Config, engine: Engine
) -> None:
    command.upgrade(config, "0001")
    _seed_month_level_data(engine)
    command.upgrade(config, "head")

    command.downgrade(config, "0001")

    columns = {c["name"] for c in inspect(engine).get_columns("settlements")}
    assert "dealer_id" not in columns
    settlements = _rows(engine, "SELECT id, month FROM settlements")
    assert len(settlements) == 1
    settlement_id, month = settlements[0]
    assert month == "2026-10"
    assert sorted(
        _rows(engine, "SELECT dealer_id, settlement_id FROM settlement_dealer_results")
    ) == [
        (1, settlement_id),
        (2, settlement_id),
    ]
    assert {r[0] for r in _rows(engine, "SELECT settlement_id FROM settlement_line_results")} == {
        settlement_id
    }
    with pytest.raises(IntegrityError):
        _exec(
            engine,
            "INSERT INTO settlements (month, confirmed_at, confirmed_by_manager_id)"
            " VALUES ('2026-10', '2026-12-01 00:00:00', 1)",
        )


def test_upgrade_downgrade_upgrade_on_empty_database(config: Config, engine: Engine) -> None:
    command.upgrade(config, "head")
    command.downgrade(config, "0001")
    command.upgrade(config, "head")

    columns = {c["name"] for c in inspect(engine).get_columns("settlements")}
    assert "dealer_id" in columns
