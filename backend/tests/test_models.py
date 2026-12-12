"""Issue #3: data model, Alembic migration and DB-level constraints (spec section 7)."""

from collections.abc import Callable
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from sqlalchemy import Engine, create_engine, inspect, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db import Base, create_db_engine, create_session_factory
from app.models import (
    ApprovalStatus,
    Dealer,
    DealerGrade,
    DealerType,
    Event,
    LineStatus,
    Manager,
    PharmaCompany,
    Prescription,
    Product,
    Settlement,
    SettlementDealerResult,
    SettlementLineResult,
    SpecialRate,
    month_of,
)

BACKEND_DIR = Path(__file__).resolve().parent.parent

EXPECTED_TABLES = {
    "managers",
    "dealer_grades",
    "dealers",
    "pharma_companies",
    "products",
    "special_rates",
    "events",
    "prescriptions",
    "settlements",
    "settlement_dealer_results",
    "settlement_line_results",
}


# --- migration ------------------------------------------------------------------


def test_upgrade_head_creates_all_spec_tables(migrated_engine: Engine) -> None:
    tables = set(inspect(migrated_engine).get_table_names()) - {"alembic_version"}

    assert tables == EXPECTED_TABLES


def test_migration_matches_model_metadata(migrated_engine: Engine) -> None:
    with migrated_engine.connect() as connection:
        context = MigrationContext.configure(connection, opts={"compare_type": True})
        diff = compare_metadata(context, Base.metadata)

    assert diff == []


def test_downgrade_base_removes_all_tables(tmp_path: Path) -> None:
    url = f"sqlite:///{(tmp_path / 'down.db').as_posix()}"
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", url)
    command.upgrade(config, "head")

    command.downgrade(config, "base")

    engine = create_engine(url)
    try:
        assert set(inspect(engine).get_table_names()) - {"alembic_version"} == set()
    finally:
        engine.dispose()


def test_prescription_indexes_exist(migrated_engine: Engine) -> None:
    indexed = {
        tuple(index["column_names"])
        for index in inspect(migrated_engine).get_indexes("prescriptions")
    }

    assert ("prescription_date",) in indexed
    assert ("submitted_date",) in indexed
    assert ("dealer_id",) in indexed


def test_app_engine_enforces_sqlite_foreign_keys(test_database_url: str) -> None:
    engine = create_db_engine(test_database_url)
    try:
        with engine.connect() as connection:
            assert connection.execute(text("PRAGMA foreign_keys")).scalar_one() == 1
    finally:
        engine.dispose()


# --- helpers --------------------------------------------------------------------


def _add_masters(session: Session) -> None:
    """Minimal valid master data with fixed ids, shared by constraint tests."""
    session.add_all(
        [
            Manager(id=1, name="담당자"),
            DealerGrade(id=1, name="A"),
            DealerGrade(id=2, name="B"),
            PharmaCompany(id=1, name="P1", company_rate_bp=4000, min_payout_amount=0),
            PharmaCompany(id=2, name="P2", company_rate_bp=3000, min_payout_amount=10000),
        ]
    )
    session.flush()
    session.add_all(
        [
            Dealer(id=1, name="D1", dealer_type=DealerType.EMPLOYEE, grade_id=1),
            Product(id=1, pharma_id=1, name="X", base_rate_bp=1000),
            Product(id=2, pharma_id=2, name="Y", base_rate_bp=None),
        ]
    )
    session.flush()


def _prescription(**overrides: object) -> Prescription:
    values: dict[str, object] = {
        "dealer_id": 1,
        "product_id": 1,
        "hospital_name": "H",
        "prescription_date": date(2026, 11, 3),
        "submitted_date": date(2026, 11, 5),
        "quantity": 1,
        "unit_price": 1000,
        "approval_status": ApprovalStatus.APPROVED,
    }
    values.update(overrides)
    return Prescription(**values)


def _event(**overrides: object) -> Event:
    values: dict[str, object] = {
        "name": "E",
        "pharma_id": 1,
        "product_id": None,
        "start_month": "2026-10",
        "end_month": "2026-11",
        "bonus_rate_bp": 100,
    }
    values.update(overrides)
    return Event(**values)


def _settlement(**overrides: object) -> Settlement:
    values: dict[str, object] = {
        "month": "2026-11",
        "dealer_id": 1,
        "confirmed_at": datetime(2026, 12, 15, tzinfo=UTC),
        "confirmed_by_manager_id": 1,
    }
    values.update(overrides)
    return Settlement(**values)


def _dealer_result(**overrides: object) -> SettlementDealerResult:
    values: dict[str, object] = {
        "settlement_id": 1,
        "dealer_id": 1,
        "dealer_name": "D1",
        "dealer_type": DealerType.BUSINESS,
        "grade_name": "A",
        "prescription_total": 100000,
        "gross_payout": 10000,
        "income_tax": 300,
        "local_tax": 30,
        "net_payout": 9670,
        "company_revenue": 40000,
    }
    values.update(overrides)
    return SettlementDealerResult(**values)


def _line_result(**overrides: object) -> SettlementLineResult:
    values: dict[str, object] = {
        "settlement_id": 1,
        "prescription_id": 1,
        "dealer_id": 1,
        "dealer_name": "D1",
        "pharma_id": 1,
        "pharma_name": "P1",
        "product_id": 1,
        "product_name": "X",
        "hospital_name": "H",
        "prescription_date": date(2026, 11, 3),
        "submitted_date": date(2026, 11, 5),
        "quantity": 10,
        "unit_price": 1000,
        "prescription_amount": 10000,
        "status": LineStatus.PAID,
        "applied_rate_bp": 1250,
        "payout": 1250,
        "company_revenue": 4000,
    }
    values.update(overrides)
    return SettlementLineResult(**values)


def _add_settlement_with_prescription(session: Session) -> None:
    session.add(_prescription(id=1))
    session.add(_settlement(id=1))
    session.flush()


def _assert_rejected(session: Session, build: Callable[[], object]) -> None:
    session.add(build())
    with pytest.raises(IntegrityError):
        session.flush()
    session.rollback()


# --- valid data -----------------------------------------------------------------


def test_valid_rows_are_accepted(db_session: Session) -> None:
    _add_masters(db_session)
    db_session.add(SpecialRate(pharma_id=1, grade_id=1, rate_bp=1500))
    db_session.add(_event(product_id=1))
    db_session.add(_event(pharma_id=2, product_id=None, start_month="2026-11", end_month="2026-11"))
    db_session.add(_prescription(id=1, unit_price=0))
    db_session.add(_prescription(id=2, submitted_date=date(2026, 11, 3)))
    db_session.flush()
    db_session.add(_settlement(id=1))
    db_session.flush()
    db_session.add(_dealer_result())
    db_session.add(_line_result())
    db_session.commit()

    assert db_session.get(Prescription, 1) is not None
    assert db_session.get(Settlement, 1) is not None


def test_employee_dealer_result_with_zero_tax_is_accepted(db_session: Session) -> None:
    _add_masters(db_session)
    _add_settlement_with_prescription(db_session)
    db_session.add(
        _dealer_result(
            dealer_type=DealerType.EMPLOYEE,
            income_tax=0,
            local_tax=0,
            net_payout=10000,
        )
    )
    db_session.commit()


def test_line_result_without_rate_and_zero_payout_is_accepted(db_session: Session) -> None:
    _add_masters(db_session)
    _add_settlement_with_prescription(db_session)
    db_session.add(_line_result(status=LineStatus.NO_RATE, applied_rate_bp=None, payout=0))
    db_session.commit()


# --- unique constraints ---------------------------------------------------------


def test_dealer_grade_name_is_unique(db_session: Session) -> None:
    _add_masters(db_session)
    _assert_rejected(db_session, lambda: DealerGrade(name="A"))


def test_product_name_is_unique_per_pharma(db_session: Session) -> None:
    _add_masters(db_session)
    # Same name under another pharma is fine.
    db_session.add(Product(pharma_id=2, name="X", base_rate_bp=None))
    db_session.flush()
    _assert_rejected(db_session, lambda: Product(pharma_id=1, name="X", base_rate_bp=1))


def test_special_rate_is_unique_per_pharma_and_grade(db_session: Session) -> None:
    _add_masters(db_session)
    db_session.add(SpecialRate(pharma_id=1, grade_id=1, rate_bp=1500))
    db_session.flush()
    _assert_rejected(db_session, lambda: SpecialRate(pharma_id=1, grade_id=1, rate_bp=1600))


def test_settlement_is_unique_per_month_and_dealer(db_session: Session) -> None:
    _add_masters(db_session)
    db_session.add(_settlement())
    db_session.flush()
    _assert_rejected(db_session, lambda: _settlement())


def test_settlement_allows_other_dealer_or_other_month(db_session: Session) -> None:
    """Change 3: one confirmation per (month, dealer), not per month."""
    _add_masters(db_session)
    db_session.add(Dealer(id=2, name="D2", dealer_type=DealerType.BUSINESS, grade_id=1))
    db_session.flush()
    db_session.add_all(
        [
            _settlement(),
            _settlement(dealer_id=2),
            _settlement(month="2026-10"),
        ]
    )
    db_session.commit()

    assert db_session.query(Settlement).count() == 3


def test_settlement_requires_dealer(db_session: Session) -> None:
    _add_masters(db_session)
    _assert_rejected(db_session, lambda: _settlement(dealer_id=None))


def test_settlement_month_unique_across_sessions(migrated_engine: Engine) -> None:
    """Two independent transactions confirming the same (month, dealer): the second fails."""
    factory = create_session_factory(migrated_engine)
    with factory() as first:
        _add_masters(first)
        first.add(_settlement())
        first.commit()
    with factory() as second:
        second.add(_settlement())
        with pytest.raises(IntegrityError):
            second.commit()


def test_dealer_result_is_unique_per_settlement_and_dealer(db_session: Session) -> None:
    _add_masters(db_session)
    _add_settlement_with_prescription(db_session)
    db_session.add(_dealer_result())
    db_session.flush()
    _assert_rejected(db_session, lambda: _dealer_result())


def test_line_result_is_unique_per_settlement_and_prescription(db_session: Session) -> None:
    _add_masters(db_session)
    _add_settlement_with_prescription(db_session)
    db_session.add(_line_result())
    db_session.flush()
    _assert_rejected(db_session, lambda: _line_result())


# --- check constraints ----------------------------------------------------------


@pytest.mark.parametrize(
    "build",
    [
        pytest.param(
            lambda: PharmaCompany(name="N", company_rate_bp=-1, min_payout_amount=0),
            id="company_rate_bp<0",
        ),
        pytest.param(
            lambda: PharmaCompany(name="N", company_rate_bp=0, min_payout_amount=-1),
            id="min_payout_amount<0",
        ),
        pytest.param(
            lambda: Product(pharma_id=1, name="N", base_rate_bp=-1),
            id="base_rate_bp<0",
        ),
        pytest.param(
            lambda: SpecialRate(pharma_id=1, grade_id=2, rate_bp=-1),
            id="special_rate_bp<0",
        ),
        pytest.param(lambda: _event(bonus_rate_bp=-1), id="bonus_rate_bp<0"),
        pytest.param(
            lambda: _event(start_month="2026-12", end_month="2026-11"),
            id="start_month>end_month",
        ),
        pytest.param(lambda: _event(start_month="2026-1"), id="start_month_format"),
        pytest.param(lambda: _event(end_month="2026-13"), id="end_month_13"),
        pytest.param(lambda: _event(end_month="2026-00"), id="end_month_00"),
        pytest.param(lambda: _event(start_month="2026/10"), id="start_month_separator"),
        pytest.param(lambda: _prescription(quantity=0), id="quantity=0"),
        pytest.param(lambda: _prescription(quantity=-1), id="quantity<0"),
        pytest.param(lambda: _prescription(unit_price=-1), id="unit_price<0"),
        pytest.param(
            lambda: _prescription(
                prescription_date=date(2026, 11, 5), submitted_date=date(2026, 11, 4)
            ),
            id="submitted_before_prescription",
        ),
        pytest.param(lambda: _settlement(month="2026-11-01"), id="settlement_month_format"),
        pytest.param(lambda: _settlement(month="abcd-ef"), id="settlement_month_letters"),
    ],
)
def test_check_constraints_reject_invalid_rows(
    db_session: Session, build: Callable[[], object]
) -> None:
    _add_masters(db_session)
    _assert_rejected(db_session, build)


@pytest.mark.parametrize(
    ("table", "column", "value"),
    [
        ("dealers", "dealer_type", "FREELANCER"),
        ("prescriptions", "approval_status", "CANCELLED"),
        ("settlement_dealer_results", "dealer_type", "FREELANCER"),
        ("settlement_line_results", "status", "UNKNOWN"),
    ],
)
def test_enumerated_columns_reject_unknown_values_at_db_level(
    db_session: Session, table: str, column: str, value: str
) -> None:
    """Bypasses the ORM enum type with raw SQL so only the DB CHECK can reject."""
    _add_masters(db_session)
    _add_settlement_with_prescription(db_session)
    db_session.add(_dealer_result())
    db_session.add(_line_result())
    db_session.flush()

    with pytest.raises(IntegrityError):
        db_session.execute(text(f"UPDATE {table} SET {column} = :value"), {"value": value})  # noqa: S608
    db_session.rollback()


@pytest.mark.parametrize(
    "overrides",
    [
        pytest.param({"prescription_total": -1}, id="prescription_total<0"),
        pytest.param({"gross_payout": -1}, id="gross_payout<0"),
        pytest.param({"income_tax": -1, "net_payout": 9971}, id="income_tax<0"),
        pytest.param({"local_tax": -1, "net_payout": 9701}, id="local_tax<0"),
        pytest.param({"company_revenue": -1}, id="company_revenue<0"),
        pytest.param({"net_payout": 9999}, id="net!=gross-taxes"),
        pytest.param(
            {"dealer_type": DealerType.EMPLOYEE},
            id="employee_with_tax",
        ),
    ],
)
def test_dealer_result_checks(db_session: Session, overrides: dict[str, object]) -> None:
    _add_masters(db_session)
    _add_settlement_with_prescription(db_session)
    _assert_rejected(db_session, lambda: _dealer_result(**overrides))


@pytest.mark.parametrize(
    "overrides",
    [
        pytest.param({"quantity": 0, "prescription_amount": 0}, id="quantity=0"),
        pytest.param({"unit_price": -1, "prescription_amount": -10}, id="unit_price<0"),
        pytest.param({"prescription_amount": 9999}, id="amount!=qty*price"),
        pytest.param({"applied_rate_bp": -1}, id="applied_rate_bp<0"),
        pytest.param({"payout": -1}, id="payout<0"),
        pytest.param({"company_revenue": -1}, id="company_revenue<0"),
        pytest.param(
            {"status": LineStatus.BELOW_MINIMUM, "payout": 1},
            id="non_paid_with_payout",
        ),
        pytest.param(
            {"submitted_date": date(2026, 11, 2)},
            id="submitted_before_prescription",
        ),
    ],
)
def test_line_result_checks(db_session: Session, overrides: dict[str, object]) -> None:
    _add_masters(db_session)
    _add_settlement_with_prescription(db_session)
    _assert_rejected(db_session, lambda: _line_result(**overrides))


# --- foreign keys ---------------------------------------------------------------


@pytest.mark.parametrize(
    "build",
    [
        pytest.param(
            lambda: Dealer(name="N", dealer_type=DealerType.BUSINESS, grade_id=99),
            id="dealer.grade_id",
        ),
        pytest.param(lambda: Product(pharma_id=99, name="N", base_rate_bp=1), id="product.pharma"),
        pytest.param(lambda: SpecialRate(pharma_id=99, grade_id=1, rate_bp=1), id="special.pharma"),
        pytest.param(lambda: SpecialRate(pharma_id=1, grade_id=99, rate_bp=1), id="special.grade"),
        pytest.param(lambda: _event(pharma_id=99), id="event.pharma"),
        pytest.param(lambda: _event(product_id=99), id="event.product"),
        pytest.param(lambda: _prescription(dealer_id=99), id="prescription.dealer"),
        pytest.param(lambda: _prescription(product_id=99), id="prescription.product"),
        pytest.param(lambda: _settlement(confirmed_by_manager_id=99), id="settlement.confirmed_by"),
        pytest.param(lambda: _settlement(dealer_id=99), id="settlement.dealer"),
    ],
)
def test_foreign_keys_are_enforced(db_session: Session, build: Callable[[], object]) -> None:
    _add_masters(db_session)
    _assert_rejected(db_session, build)


@pytest.mark.parametrize(
    "build",
    [
        pytest.param(lambda: _dealer_result(settlement_id=99), id="dealer_result.settlement"),
        pytest.param(lambda: _dealer_result(dealer_id=99), id="dealer_result.dealer"),
        pytest.param(lambda: _line_result(settlement_id=99), id="line_result.settlement"),
        pytest.param(lambda: _line_result(prescription_id=99), id="line_result.prescription"),
    ],
)
def test_snapshot_foreign_keys_are_enforced(
    db_session: Session, build: Callable[[], object]
) -> None:
    _add_masters(db_session)
    _add_settlement_with_prescription(db_session)
    _assert_rejected(db_session, build)


def test_event_product_must_belong_to_event_pharma(db_session: Session) -> None:
    _add_masters(db_session)
    # Product 1 belongs to pharma 1, not pharma 2.
    _assert_rejected(db_session, lambda: _event(pharma_id=2, product_id=1))


def test_event_product_of_same_pharma_is_accepted(db_session: Session) -> None:
    _add_masters(db_session)
    db_session.add(_event(pharma_id=2, product_id=2))
    db_session.commit()


def test_moving_product_to_other_pharma_breaks_event_link_is_rejected(
    db_session: Session,
) -> None:
    """The (product_id, pharma_id) link is enforced in both directions."""
    _add_masters(db_session)
    db_session.add(_event(pharma_id=1, product_id=1))
    db_session.flush()
    product = db_session.get(Product, 1)
    assert product is not None
    product.pharma_id = 2
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()


# --- derived months -------------------------------------------------------------


def test_month_of_formats_year_and_zero_padded_month() -> None:
    assert month_of(date(2026, 9, 30)) == "2026-09"
    assert month_of(date(2026, 12, 1)) == "2026-12"


def test_prescription_derives_prescription_and_submitted_month() -> None:
    line = _prescription(prescription_date=date(2026, 10, 28), submitted_date=date(2026, 11, 2))

    assert line.prescription_month == "2026-10"
    assert line.submitted_month == "2026-11"


def test_prescriptions_table_has_no_stored_month_columns(migrated_engine: Engine) -> None:
    columns = {column["name"] for column in inspect(migrated_engine).get_columns("prescriptions")}

    assert "prescription_month" not in columns
    assert "submitted_month" not in columns
