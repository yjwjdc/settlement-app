"""QA for Issue #3: boundary, exception and regression scenarios beyond test_models/test_seed.

Every database used here is a temporary file (``migrated_engine`` / ``tmp_path``); the
development database ``backend/settlement.db`` is never opened for writing.
Seeder scenarios are verified against an independent reference implementation of spec
6.1-6.5 that lives in this file.
"""

import os
import subprocess
import sys
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.exc import IntegrityError

from app.seed import reset_and_seed

BACKEND_DIR = Path(__file__).resolve().parent.parent
DEV_DB = BACKEND_DIR / "settlement.db"


def _db_state(path: Path) -> tuple[bool, int, int]:
    if not path.exists():
        return (False, 0, 0)
    stat = path.stat()
    return (True, stat.st_size, stat.st_mtime_ns)


def _exec(engine: Engine, sql: str, **params: Any) -> None:
    with engine.begin() as connection:
        connection.execute(text(sql), params)


def _rows(engine: Engine, sql: str, **params: Any) -> list[Any]:
    with engine.connect() as connection:
        return list(connection.execute(text(sql), params).all())


@pytest.fixture
def base(migrated_engine: Engine) -> Engine:
    """Minimal master data: grade 1, manager 1, pharma 1 and 2, products 1 (p1) and 2 (p2)."""
    _exec(migrated_engine, "INSERT INTO managers (id, name) VALUES (1, 'm')")
    _exec(migrated_engine, "INSERT INTO dealer_grades (id, name) VALUES (1, 'g')")
    _exec(
        migrated_engine,
        "INSERT INTO dealers (id, name, dealer_type, grade_id) VALUES (1, 'd', 'EMPLOYEE', 1)",
    )
    _exec(
        migrated_engine,
        "INSERT INTO pharma_companies (id, name, company_rate_bp, min_payout_amount)"
        " VALUES (1, 'p1', 0, 0), (2, 'p2', 0, 0)",
    )
    _exec(
        migrated_engine,
        "INSERT INTO products (id, pharma_id, name, base_rate_bp)"
        " VALUES (1, 1, 'a', 0), (2, 2, 'b', NULL)",
    )
    return migrated_engine


def _insert_event(engine: Engine, **overrides: Any) -> None:
    values: dict[str, Any] = {
        "id": 1,
        "name": "e",
        "pharma_id": 1,
        "product_id": None,
        "start_month": "2026-10",
        "end_month": "2026-10",
        "bonus_rate_bp": 0,
    }
    values.update(overrides)
    _exec(
        engine,
        "INSERT INTO events (id, name, pharma_id, product_id, start_month, end_month,"
        " bonus_rate_bp) VALUES (:id, :name, :pharma_id, :product_id, :start_month,"
        " :end_month, :bonus_rate_bp)",
        **values,
    )


def _insert_prescription(engine: Engine, **overrides: Any) -> None:
    values: dict[str, Any] = {
        "id": 1,
        "dealer_id": 1,
        "product_id": 1,
        "hospital_name": "h",
        "prescription_date": date(2026, 10, 1),
        "submitted_date": date(2026, 10, 1),
        "quantity": 1,
        "unit_price": 0,
        "approval_status": "APPROVED",
    }
    values.update(overrides)
    _exec(
        engine,
        "INSERT INTO prescriptions (id, dealer_id, product_id, hospital_name,"
        " prescription_date, submitted_date, quantity, unit_price, approval_status)"
        " VALUES (:id, :dealer_id, :product_id, :hospital_name, :prescription_date,"
        " :submitted_date, :quantity, :unit_price, :approval_status)",
        **values,
    )


# --- boundary values that must be ACCEPTED --------------------------------------


def test_boundary_values_are_accepted(base: Engine) -> None:
    _insert_prescription(base)  # quantity=1, unit_price=0, submitted == prescription date
    _exec(
        base,
        "INSERT INTO special_rates (id, pharma_id, grade_id, rate_bp) VALUES (1, 1, 1, 0)",
    )
    _insert_event(base, start_month="2026-10", end_month="2026-10", bonus_rate_bp=0)
    _exec(
        base,
        "INSERT INTO settlements (id, month, dealer_id, confirmed_at, confirmed_by_manager_id)"
        " VALUES (1, '2026-01', 1, '2027-01-15 00:00:00', 1)",
    )

    assert _rows(base, "SELECT count(*) FROM prescriptions")[0][0] == 1
    assert _rows(base, "SELECT count(*) FROM events")[0][0] == 1


def test_event_with_null_product_is_accepted(base: Engine) -> None:
    _insert_event(base, product_id=None)

    assert _rows(base, "SELECT product_id FROM events")[0][0] is None


def test_event_with_matching_product_is_accepted(base: Engine) -> None:
    _insert_event(base, pharma_id=1, product_id=1)

    assert _rows(base, "SELECT count(*) FROM events")[0][0] == 1


@pytest.mark.parametrize("month", ["2026-01", "2026-12", "0001-01", "9999-12"])
def test_valid_month_format_edges_accepted(base: Engine, month: str) -> None:
    _insert_event(base, start_month=month, end_month=month)

    assert _rows(base, "SELECT count(*) FROM events")[0][0] == 1


# --- violations that must be REJECTED -------------------------------------------


def test_event_with_other_pharma_product_rejected(base: Engine) -> None:
    # product 2 belongs to pharma 2, event claims pharma 1
    with pytest.raises(IntegrityError):
        _insert_event(base, pharma_id=1, product_id=2)


@pytest.mark.parametrize(
    "month", ["2026-00", "2026-13", "2026-1", "26-10", "2026/10", "abcd-ef", ""]
)
def test_invalid_event_month_format_rejected(base: Engine, month: str) -> None:
    with pytest.raises(IntegrityError):
        _insert_event(base, start_month=month, end_month="2026-12")
    with pytest.raises(IntegrityError):
        _insert_event(base, start_month="2026-01", end_month=month)


@pytest.mark.parametrize("month", ["2026-00", "2026-13", "2026-1", "2026-100", ""])
def test_invalid_settlement_month_format_rejected(base: Engine, month: str) -> None:
    with pytest.raises(IntegrityError):
        _exec(
            base,
            "INSERT INTO settlements (month, dealer_id, confirmed_at, confirmed_by_manager_id)"
            " VALUES (:m, 1, '2027-01-15 00:00:00', 1)",
            m=month,
        )


def test_event_start_after_end_rejected(base: Engine) -> None:
    with pytest.raises(IntegrityError):
        _insert_event(base, start_month="2026-11", end_month="2026-10")


def test_negative_event_bonus_rejected(base: Engine) -> None:
    with pytest.raises(IntegrityError):
        _insert_event(base, bonus_rate_bp=-1)


@pytest.mark.parametrize(
    "overrides",
    [
        {"quantity": 0},
        {"quantity": -1},
        {"unit_price": -1},
        {"prescription_date": date(2026, 10, 2), "submitted_date": date(2026, 10, 1)},
        {"approval_status": "approved"},
        {"approval_status": "DONE"},
        {"dealer_id": 999},
        {"product_id": 999},
    ],
)
def test_invalid_prescription_rejected(base: Engine, overrides: dict[str, Any]) -> None:
    with pytest.raises(IntegrityError):
        _insert_prescription(base, **overrides)


def test_invalid_dealer_type_rejected(base: Engine) -> None:
    with pytest.raises(IntegrityError):
        _exec(
            base,
            "INSERT INTO dealers (id, name, dealer_type, grade_id)"
            " VALUES (2, 'x', 'FREELANCER', 1)",
        )


def test_dealer_with_missing_grade_rejected(base: Engine) -> None:
    with pytest.raises(IntegrityError):
        _exec(
            base,
            "INSERT INTO dealers (id, name, dealer_type, grade_id)"
            " VALUES (2, 'x', 'EMPLOYEE', 999)",
        )


def test_negative_pharma_values_rejected(base: Engine) -> None:
    with pytest.raises(IntegrityError):
        _exec(
            base,
            "INSERT INTO pharma_companies (id, name, company_rate_bp, min_payout_amount)"
            " VALUES (9, 'x', -1, 0)",
        )
    with pytest.raises(IntegrityError):
        _exec(
            base,
            "INSERT INTO pharma_companies (id, name, company_rate_bp, min_payout_amount)"
            " VALUES (9, 'x', 0, -1)",
        )


def test_negative_rates_rejected(base: Engine) -> None:
    with pytest.raises(IntegrityError):
        _exec(
            base,
            "INSERT INTO products (id, pharma_id, name, base_rate_bp) VALUES (9, 1, 'n', -1)",
        )
    with pytest.raises(IntegrityError):
        _exec(
            base,
            "INSERT INTO special_rates (id, pharma_id, grade_id, rate_bp) VALUES (9, 1, 1, -1)",
        )


def test_unique_constraints_rejected(base: Engine) -> None:
    with pytest.raises(IntegrityError):  # dealer_grades.name
        _exec(base, "INSERT INTO dealer_grades (id, name) VALUES (2, 'g')")
    with pytest.raises(IntegrityError):  # products (pharma_id, name)
        _exec(
            base,
            "INSERT INTO products (id, pharma_id, name, base_rate_bp) VALUES (9, 1, 'a', 1)",
        )
    _exec(base, "INSERT INTO special_rates (id, pharma_id, grade_id, rate_bp) VALUES (1, 1, 1, 5)")
    with pytest.raises(IntegrityError):  # special_rates (pharma_id, grade_id)
        _exec(
            base,
            "INSERT INTO special_rates (id, pharma_id, grade_id, rate_bp) VALUES (2, 1, 1, 6)",
        )


def test_same_product_name_in_other_pharma_allowed(base: Engine) -> None:
    _exec(base, "INSERT INTO products (id, pharma_id, name, base_rate_bp) VALUES (9, 2, 'a', 1)")

    assert _rows(base, "SELECT count(*) FROM products")[0][0] == 3


def test_settlement_month_dealer_unique(base: Engine) -> None:
    sql = (
        "INSERT INTO settlements (month, dealer_id, confirmed_at, confirmed_by_manager_id)"
        " VALUES ('2026-10', 1, '2026-11-15 00:00:00', 1)"
    )
    _exec(base, sql)
    with pytest.raises(IntegrityError):
        _exec(base, sql)
    assert _rows(base, "SELECT count(*) FROM settlements")[0][0] == 1


def test_settlement_requires_existing_manager(base: Engine) -> None:
    with pytest.raises(IntegrityError):
        _exec(
            base,
            "INSERT INTO settlements (month, dealer_id, confirmed_at, confirmed_by_manager_id)"
            " VALUES ('2026-10', 1, '2026-11-15 00:00:00', 999)",
        )


def test_settlement_requires_existing_dealer(base: Engine) -> None:
    for dealer_id in (999, None):
        with pytest.raises(IntegrityError):
            _exec(
                base,
                "INSERT INTO settlements (month, dealer_id, confirmed_at, confirmed_by_manager_id)"
                " VALUES ('2026-10', :d, '2026-11-15 00:00:00', 1)",
                d=dealer_id,
            )


def test_prescription_indexes_exist(migrated_engine: Engine) -> None:
    from sqlalchemy import inspect

    indexed = {
        tuple(ix["column_names"]) for ix in inspect(migrated_engine).get_indexes("prescriptions")
    }

    assert {("prescription_date",), ("submitted_date",), ("dealer_id",)} <= indexed


def test_snapshot_unique_constraints(base: Engine) -> None:
    _exec(
        base,
        "INSERT INTO settlements (id, month, dealer_id, confirmed_at, confirmed_by_manager_id)"
        " VALUES (1, '2026-10', 1, '2026-11-15 00:00:00', 1)",
    )
    dealer_sql = (
        "INSERT INTO settlement_dealer_results (settlement_id, dealer_id, dealer_name,"
        " dealer_type, grade_name, prescription_total, gross_payout, income_tax, local_tax,"
        " net_payout, company_revenue) VALUES (1, 1, 'd', 'EMPLOYEE', 'g', 0, 0, 0, 0, 0, 0)"
    )
    _exec(base, dealer_sql)
    with pytest.raises(IntegrityError):
        _exec(base, dealer_sql)


# --- Seeder: independent reference implementation of spec 6.1-6.5 ---------------


@dataclass(frozen=True)
class Computed:
    prescription_id: int
    status: str
    rate_bp: int | None
    base_or_special_bp: int | None
    bonus_bp: int
    payout: int
    used_special: bool
    amount: int
    dealer_id: int
    pharma_id: int
    product_id: int


def _month(d: Any) -> str:
    return str(d)[:7]


def _compute(engine: Engine, m: str) -> list[Computed]:
    products = {r.id: r for r in _rows(engine, "SELECT * FROM products")}
    pharmas = {r.id: r for r in _rows(engine, "SELECT * FROM pharma_companies")}
    dealers = {r.id: r for r in _rows(engine, "SELECT * FROM dealers")}
    specials = {
        (r.pharma_id, r.grade_id): r.rate_bp for r in _rows(engine, "SELECT * FROM special_rates")
    }
    events = _rows(engine, "SELECT * FROM events")
    lines = _rows(engine, "SELECT * FROM prescriptions ORDER BY id")

    totals: dict[tuple[int, int], int] = defaultdict(int)
    for p in lines:
        if p.approval_status == "APPROVED" and _month(p.prescription_date) == m:
            totals[(p.dealer_id, products[p.product_id].pharma_id)] += p.quantity * p.unit_price

    out: list[Computed] = []
    for p in lines:
        if not (_month(p.prescription_date) == m or _month(p.submitted_date) == m):
            continue
        prod = products[p.product_id]
        pharma = pharmas[prod.pharma_id]
        amount = p.quantity * p.unit_price
        special = specials.get((prod.pharma_id, dealers[p.dealer_id].grade_id))
        rate = special if special is not None else prod.base_rate_bp
        bonuses = [
            e.bonus_rate_bp
            for e in events
            if e.pharma_id == prod.pharma_id
            and e.product_id in (None, prod.id)
            and e.start_month <= m <= e.end_month
        ]
        bonus = max(bonuses, default=0)
        status, applied, payout = "PAID", None, 0
        if p.approval_status != "APPROVED":
            status = "NOT_APPROVED"
        elif _month(p.prescription_date) != m:
            status = "OTHER_MONTH"
        elif rate is None:
            status = "NO_RATE"
        elif totals[(p.dealer_id, prod.pharma_id)] < pharma.min_payout_amount:
            status = "BELOW_MINIMUM"
        else:
            applied = rate + bonus
            payout = amount * applied // 10000
        out.append(
            Computed(
                p.id, status, applied, rate, bonus, payout, special is not None,
                amount, p.dealer_id, prod.pharma_id, prod.id,
            )
        )  # fmt: skip
    return out


MONTHS = ["2026-09", "2026-10", "2026-11", "2026-12"]


@pytest.fixture
def seeded(migrated_engine: Engine) -> Engine:
    reset_and_seed(migrated_engine)
    return migrated_engine


def test_every_status_occurs_in_some_month(seeded: Engine) -> None:
    seen = {c.status for m in MONTHS for c in _compute(seeded, m)}

    assert seen == {"NOT_APPROVED", "OTHER_MONTH", "NO_RATE", "BELOW_MINIMUM", "PAID"}


@pytest.mark.parametrize("status", ["NOT_APPROVED", "OTHER_MONTH", "NO_RATE", "BELOW_MINIMUM"])
def test_each_unpaid_status_reproduced_in_a_seeded_month(seeded: Engine, status: str) -> None:
    months = [m for m in MONTHS if any(c.status == status for c in _compute(seeded, m))]

    assert months, f"{status} never reproduced in 2026-09..2026-12"


def test_paid_present_in_every_month(seeded: Engine) -> None:
    for m in MONTHS:
        assert any(c.status == "PAID" and c.payout > 0 for c in _compute(seeded, m)), m


def test_other_month_requires_late_submission_in_viewed_month(seeded: Engine) -> None:
    for m in MONTHS:
        for c in _compute(seeded, m):
            if c.status == "OTHER_MONTH":
                row = _rows(
                    seeded,
                    "SELECT prescription_date, submitted_date FROM prescriptions WHERE id=:i",
                    i=c.prescription_id,
                )[0]
                assert _month(row[0]) != m
                assert _month(row[1]) == m


def test_bundle_exactly_equal_to_minimum_is_paid(seeded: Engine) -> None:
    pharmas = {r.id: r for r in _rows(seeded, "SELECT * FROM pharma_companies")}
    found = False
    for m in MONTHS:
        lines = _compute(seeded, m)
        totals: dict[tuple[int, int], int] = defaultdict(int)
        approved_ids = {
            r.id
            for r in _rows(seeded, "SELECT id FROM prescriptions WHERE approval_status='APPROVED'")
        }
        for c in lines:
            if c.prescription_id in approved_ids and c.status != "OTHER_MONTH":
                totals[(c.dealer_id, c.pharma_id)] += c.amount
        for (dealer, pharma), total in totals.items():
            minimum = pharmas[pharma].min_payout_amount
            if minimum > 0 and total == minimum:
                bundle = [
                    c
                    for c in lines
                    if (c.dealer_id, c.pharma_id) == (dealer, pharma) and c.status != "NOT_APPROVED"
                ]
                assert any(c.status == "PAID" for c in bundle)
                assert not any(c.status == "BELOW_MINIMUM" for c in bundle)
                found = True
    assert found


def test_below_minimum_bundle_has_only_unpaid_lines(seeded: Engine) -> None:
    saw = False
    for m in MONTHS:
        for c in _compute(seeded, m):
            if c.status == "BELOW_MINIMUM":
                saw = True
                assert c.payout == 0 and c.rate_bp is None
    assert saw


def test_no_rate_line_in_event_period_gets_no_bonus(seeded: Engine) -> None:
    hit = [
        c for m in MONTHS for c in _compute(seeded, m) if c.status == "NO_RATE" and c.bonus_bp > 0
    ]

    assert hit
    assert all(c.rate_bp is None and c.payout == 0 for c in hit)


def test_event_overlap_uses_max_not_sum(seeded: Engine) -> None:
    events = _rows(seeded, "SELECT * FROM events")
    found = False
    for m in MONTHS:
        for c in _compute(seeded, m):
            if c.status != "PAID":
                continue
            matching = sorted(
                e.bonus_rate_bp
                for e in events
                if e.pharma_id == c.pharma_id
                and e.product_id in (None, c.product_id)
                and e.start_month <= m <= e.end_month
            )
            if len(matching) >= 2 and matching[-1] != matching[0]:
                found = True
                assert c.bonus_bp == matching[-1]
                assert c.rate_bp == c.base_or_special_bp + matching[-1]
                assert c.rate_bp != c.base_or_special_bp + sum(matching)
    assert found


def test_special_rate_wins_over_base_rate_on_paid_line(seeded: Engine) -> None:
    products = {r.id: r for r in _rows(seeded, "SELECT * FROM products")}
    found = False
    for m in MONTHS:
        for c in _compute(seeded, m):
            base = products[c.product_id].base_rate_bp
            overrides = c.used_special and base is not None and c.base_or_special_bp != base
            if c.status == "PAID" and overrides:
                found = True
                assert c.rate_bp == c.base_or_special_bp + c.bonus_bp  # type: ignore[operator]
    assert found


def test_event_applied_and_event_not_applied_lines_exist(seeded: Engine) -> None:
    paid = [c for m in MONTHS for c in _compute(seeded, m) if c.status == "PAID"]
    events = _rows(seeded, "SELECT * FROM events")

    assert any(c.bonus_bp > 0 for c in paid)
    # PAID line whose (pharma/product) has an event, but in another month => not applied.
    months_of = {c.prescription_id: m for m in MONTHS for c in _compute(seeded, m)}
    assert any(
        c.bonus_bp == 0
        and any(
            e.pharma_id == c.pharma_id
            and e.product_id in (None, c.product_id)
            and not (e.start_month <= months_of[c.prescription_id] <= e.end_month)
            for e in events
        )
        for c in paid
    )


def test_paid_lines_for_both_dealer_types(seeded: Engine) -> None:
    types = {
        r.dealer_type
        for m in MONTHS
        for c in _compute(seeded, m)
        if c.status == "PAID"
        for r in _rows(seeded, "SELECT dealer_type FROM dealers WHERE id=:i", i=c.dealer_id)
    }

    assert types == {"EMPLOYEE", "BUSINESS"}


def test_paid_lines_include_fractional_won_needing_floor(seeded: Engine) -> None:
    assert any(
        c.status == "PAID" and (c.amount * (c.rate_bp or 0)) % 10000 != 0
        for m in MONTHS
        for c in _compute(seeded, m)
    )


def test_each_month_has_a_zero_payout_dealer_row(seeded: Engine) -> None:
    for m in MONTHS:
        paid_dealers = {c.dealer_id for c in _compute(seeded, m) if c.status == "PAID"}
        all_dealers = {r.id for r in _rows(seeded, "SELECT id FROM dealers")}
        assert all_dealers - paid_dealers, m


def test_seed_has_no_settlement_rows_and_dates_in_range(seeded: Engine) -> None:
    for table in ("settlements", "settlement_dealer_results", "settlement_line_results"):
        assert _rows(seeded, f"SELECT count(*) FROM {table}")[0][0] == 0  # noqa: S608
    for r in _rows(seeded, "SELECT prescription_date, submitted_date FROM prescriptions"):
        assert date(2026, 9, 1) <= date.fromisoformat(str(r[0])) <= date(2026, 12, 31)
        assert date.fromisoformat(str(r[1])) >= date.fromisoformat(str(r[0]))


def test_seed_twice_keeps_row_counts_and_ids(seeded: Engine) -> None:
    def counts() -> dict[str, list[Any]]:
        names = [r[0] for r in _rows(seeded, "SELECT name FROM sqlite_master WHERE type='table'")]
        return {
            n: [tuple(r) for r in _rows(seeded, f'SELECT * FROM "{n}" ORDER BY 1')]  # noqa: S608
            for n in sorted(names)
            if n != "alembic_version"
        }

    first = counts()
    reset_and_seed(seeded)
    reset_and_seed(seeded)

    assert counts() == first


def test_seed_clears_leftover_snapshot_rows(seeded: Engine) -> None:
    _exec(
        seeded,
        "INSERT INTO settlements (id, month, dealer_id, confirmed_at, confirmed_by_manager_id)"
        " VALUES (1, '2026-10', 1, '2026-11-15 00:00:00', 1)",
    )

    reset_and_seed(seeded)

    assert _rows(seeded, "SELECT count(*) FROM settlements")[0][0] == 0


def test_seed_cli_on_temp_db_leaves_dev_db_untouched(tmp_path: Path) -> None:
    before = _db_state(DEV_DB)
    env = dict(os.environ)
    env["DATABASE_URL"] = f"sqlite:///{(tmp_path / 'qa-cli.db').as_posix()}"

    result = subprocess.run(
        [sys.executable, "-m", "app.seed"],
        cwd=BACKEND_DIR,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )

    assert result.returncode == 0, result.stderr[-1500:]
    assert "Seed complete" in result.stdout
    assert "settlements=0" in result.stdout
    assert (tmp_path / "qa-cli.db").exists()
    assert _db_state(DEV_DB) == before
