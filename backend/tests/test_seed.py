"""Issue #3: Seeder is repeatable, isolated and covers every spec 7.1 scenario.

The calculation engine does not exist yet (#4), so scenarios are verified from the raw
data conditions defined in spec 6.1-6.5 rather than from computed results.
"""

import os
import subprocess
import sys
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from sqlalchemy import Engine, func, inspect, select, text
from sqlalchemy.orm import Session

from app.db import create_db_engine, create_session_factory
from app.models import (
    ApprovalStatus,
    Dealer,
    DealerGrade,
    DealerType,
    Event,
    Manager,
    PharmaCompany,
    Prescription,
    Product,
    Settlement,
    SettlementDealerResult,
    SettlementLineResult,
    SpecialRate,
)
from app.seed import reset_and_seed, upgrade_to_head

BACKEND_DIR = Path(__file__).resolve().parent.parent
DEV_DB = BACKEND_DIR / "settlement.db"


def _db_state(path: Path) -> tuple[bool, int, int]:
    if not path.exists():
        return (False, 0, 0)
    stat = path.stat()
    return (True, stat.st_size, stat.st_mtime_ns)


def _snapshot(engine: Engine) -> dict[str, list[tuple[object, ...]]]:
    """Every row of every table, ordered by all columns, for exact comparison."""
    result: dict[str, list[tuple[object, ...]]] = {}
    with engine.connect() as connection:
        for table in sorted(inspect(engine).get_table_names()):
            if table == "alembic_version":
                continue
            rows = connection.execute(text(f'SELECT * FROM "{table}" ORDER BY 1')).all()  # noqa: S608
            result[table] = [tuple(row) for row in rows]
    return result


@pytest.fixture
def seeded_engine(migrated_engine: Engine) -> Engine:
    reset_and_seed(migrated_engine)
    return migrated_engine


@pytest.fixture
def seeded_session(seeded_engine: Engine) -> Iterator[Session]:
    with create_session_factory(seeded_engine)() as session:
        yield session


# --- repeatability and isolation ------------------------------------------------


def test_seed_twice_produces_identical_data(migrated_engine: Engine) -> None:
    reset_and_seed(migrated_engine)
    first = _snapshot(migrated_engine)

    reset_and_seed(migrated_engine)
    second = _snapshot(migrated_engine)

    assert first == second
    assert all(first[table] for table in ("dealers", "prescriptions", "products"))


def test_seed_replaces_existing_data(migrated_engine: Engine) -> None:
    reset_and_seed(migrated_engine)
    expected = _snapshot(migrated_engine)
    with create_session_factory(migrated_engine)() as session:
        session.add(DealerGrade(id=999, name="임시 등급"))
        session.add(Manager(id=999, name="임시 담당자"))
        session.commit()

    reset_and_seed(migrated_engine)

    assert _snapshot(migrated_engine) == expected


def test_seed_removes_confirmed_settlements(migrated_engine: Engine) -> None:
    reset_and_seed(migrated_engine)
    with create_session_factory(migrated_engine)() as session:
        session.add(
            Settlement(
                id=1,
                month="2026-10",
                dealer_id=1,
                confirmed_at=datetime(2026, 11, 15, tzinfo=UTC),
                confirmed_by_manager_id=1,
            )
        )
        session.commit()

    reset_and_seed(migrated_engine)

    with create_session_factory(migrated_engine)() as session:
        assert session.scalar(select(func.count()).select_from(Settlement)) == 0


def test_upgrade_to_head_then_seed_on_fresh_file(tmp_path: Path) -> None:
    url = f"sqlite:///{(tmp_path / 'fresh.db').as_posix()}"
    before = _db_state(DEV_DB)

    upgrade_to_head(url)
    engine = create_db_engine(url)
    try:
        reset_and_seed(engine)
        with create_session_factory(engine)() as session:
            assert (session.scalar(select(func.count()).select_from(Prescription)) or 0) > 0
    finally:
        engine.dispose()
    assert _db_state(DEV_DB) == before


def test_seed_cli_uses_database_url_and_is_repeatable(tmp_path: Path) -> None:
    before = _db_state(DEV_DB)
    target = tmp_path / "cli-seed.db"
    env = dict(os.environ)
    env["DATABASE_URL"] = f"sqlite:///{target.as_posix()}"

    snapshots = []
    for _ in range(2):
        result = subprocess.run(
            [sys.executable, "-m", "app.seed"],
            cwd=BACKEND_DIR,
            env=env,
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
        assert result.returncode == 0, result.stderr[-2000:]
        engine = create_db_engine(env["DATABASE_URL"])
        try:
            snapshots.append(_snapshot(engine))
        finally:
            engine.dispose()

    assert snapshots[0] == snapshots[1]
    assert snapshots[0]["prescriptions"]
    assert _db_state(DEV_DB) == before


# --- master data volume ---------------------------------------------------------


def test_seed_master_data_volume(seeded_session: Session) -> None:
    s = seeded_session

    def count(model: type) -> int:
        return s.scalar(select(func.count()).select_from(model)) or 0

    assert count(Manager) == 1
    assert count(DealerGrade) >= 2
    assert count(PharmaCompany) >= 3
    assert count(Product) >= 8
    dealers = s.scalars(select(Dealer)).all()
    assert len(dealers) >= 4
    assert sum(d.dealer_type == DealerType.EMPLOYEE for d in dealers) >= 2
    assert sum(d.dealer_type == DealerType.BUSINESS for d in dealers) >= 2


def test_seed_has_no_confirmed_settlements(seeded_session: Session) -> None:
    for model in (Settlement, SettlementDealerResult, SettlementLineResult):
        assert seeded_session.scalar(select(func.count()).select_from(model)) == 0


def test_prescription_dates_cover_2026_09_to_2026_12(seeded_session: Session) -> None:
    lines = seeded_session.scalars(select(Prescription)).all()

    assert all(date(2026, 9, 1) <= p.prescription_date <= date(2026, 12, 31) for p in lines)
    assert {p.prescription_month for p in lines} == {"2026-09", "2026-10", "2026-11", "2026-12"}


def test_event_products_belong_to_event_pharma(seeded_session: Session) -> None:
    for event in seeded_session.scalars(select(Event)).all():
        if event.product_id is not None:
            product = seeded_session.get(Product, event.product_id)
            assert product is not None
            assert product.pharma_id == event.pharma_id


# --- spec 7.1 scenarios (from data conditions) ----------------------------------


@dataclass(frozen=True)
class LineFacts:
    """Raw facts of an APPROVED line evaluated in its own prescription month."""

    prescription: Prescription
    dealer: Dealer
    product: Product
    pharma: PharmaCompany
    special_rate_bp: int | None
    bundle_total: int
    matching_bonuses: tuple[int, ...]
    matching_event_kinds: frozenset[str]

    @property
    def has_rate(self) -> bool:
        return self.special_rate_bp is not None or self.product.base_rate_bp is not None

    @property
    def below_minimum(self) -> bool:
        return self.bundle_total < self.pharma.min_payout_amount


def _approved_line_facts(s: Session) -> list[LineFacts]:
    dealers = {d.id: d for d in s.scalars(select(Dealer)).all()}
    products = {p.id: p for p in s.scalars(select(Product)).all()}
    pharmas = {p.id: p for p in s.scalars(select(PharmaCompany)).all()}
    specials = {(r.pharma_id, r.grade_id): r.rate_bp for r in s.scalars(select(SpecialRate)).all()}
    events = s.scalars(select(Event)).all()
    approved = [
        p
        for p in s.scalars(select(Prescription)).all()
        if p.approval_status == ApprovalStatus.APPROVED
    ]

    bundle_totals: dict[tuple[int, int, str], int] = defaultdict(int)
    for p in approved:
        pharma_id = products[p.product_id].pharma_id
        bundle_totals[(p.dealer_id, pharma_id, p.prescription_month)] += p.quantity * p.unit_price

    facts = []
    for p in approved:
        product = products[p.product_id]
        dealer = dealers[p.dealer_id]
        month = p.prescription_month
        matching = [
            e
            for e in events
            if e.pharma_id == product.pharma_id
            and e.product_id in (None, product.id)
            and e.start_month <= month <= e.end_month
        ]
        facts.append(
            LineFacts(
                prescription=p,
                dealer=dealer,
                product=product,
                pharma=pharmas[product.pharma_id],
                special_rate_bp=specials.get((product.pharma_id, dealer.grade_id)),
                bundle_total=bundle_totals[(p.dealer_id, product.pharma_id, month)],
                matching_bonuses=tuple(e.bonus_rate_bp for e in matching),
                matching_event_kinds=frozenset(
                    "product" if e.product_id is not None else "pharma" for e in matching
                ),
            )
        )
    return facts


def test_scenario_not_approved_pending_and_rejected(seeded_session: Session) -> None:
    statuses = {p.approval_status for p in seeded_session.scalars(select(Prescription)).all()}

    assert {ApprovalStatus.PENDING, ApprovalStatus.REJECTED, ApprovalStatus.APPROVED} <= statuses


def test_scenario_other_month_late_submission(seeded_session: Session) -> None:
    late = [
        f.prescription
        for f in _approved_line_facts(seeded_session)
        if f.prescription.submitted_month != f.prescription.prescription_month
    ]

    assert late
    assert all(p.submitted_month > p.prescription_month for p in late)


def test_scenario_no_rate_product_without_base_and_special(seeded_session: Session) -> None:
    no_rate = [f for f in _approved_line_facts(seeded_session) if not f.has_rate]

    assert no_rate
    # A NO_RATE line falling in an event period proves the event bonus is not applied to it.
    assert any(f.matching_bonuses for f in no_rate)


def test_scenario_product_without_base_rate_paid_by_special_rate(seeded_session: Session) -> None:
    assert any(
        f.product.base_rate_bp is None and f.special_rate_bp is not None and not f.below_minimum
        for f in _approved_line_facts(seeded_session)
    )


def test_scenario_special_rate_overrides_base_rate(seeded_session: Session) -> None:
    assert any(
        f.product.base_rate_bp is not None
        and f.special_rate_bp is not None
        and f.special_rate_bp != f.product.base_rate_bp
        and not f.below_minimum
        for f in _approved_line_facts(seeded_session)
    )


def test_scenario_below_minimum(seeded_session: Session) -> None:
    assert any(
        f.has_rate and f.pharma.min_payout_amount > 0 and f.below_minimum
        for f in _approved_line_facts(seeded_session)
    )


def test_scenario_bundle_total_exactly_equal_to_minimum_is_paid(seeded_session: Session) -> None:
    assert any(
        f.has_rate
        and f.pharma.min_payout_amount > 0
        and f.bundle_total == f.pharma.min_payout_amount
        for f in _approved_line_facts(seeded_session)
    )


def test_scenario_no_rate_line_inside_below_minimum_bundle(seeded_session: Session) -> None:
    """NO_RATE takes precedence over BELOW_MINIMUM for the same bundle."""
    assert any(
        not f.has_rate and f.pharma.min_payout_amount > 0 and f.below_minimum
        for f in _approved_line_facts(seeded_session)
    )


def test_scenario_paid(seeded_session: Session) -> None:
    assert any(f.has_rate and not f.below_minimum for f in _approved_line_facts(seeded_session))


def test_scenario_event_applied_and_not_applied(seeded_session: Session) -> None:
    facts = _approved_line_facts(seeded_session)
    events = seeded_session.scalars(select(Event)).all()

    applied = [f for f in facts if f.has_rate and not f.below_minimum and f.matching_bonuses]
    assert applied

    # Not applied: an event targets the line's product/pharma but the month is outside it.
    def targeted_outside_period(f: LineFacts) -> bool:
        month = f.prescription.prescription_month
        return any(
            e.pharma_id == f.product.pharma_id
            and e.product_id in (None, f.product.id)
            and not (e.start_month <= month <= e.end_month)
            for e in events
        )

    assert any(f.has_rate and not f.below_minimum and targeted_outside_period(f) for f in facts)


def test_scenario_product_and_pharma_events_overlap(seeded_session: Session) -> None:
    overlapping = [
        f
        for f in _approved_line_facts(seeded_session)
        if f.has_rate
        and not f.below_minimum
        and f.matching_event_kinds == frozenset({"product", "pharma"})
    ]

    assert overlapping
    # Different bonuses so "max one event" is observable.
    assert any(len(set(f.matching_bonuses)) > 1 for f in overlapping)


def test_scenario_employee_and_business_dealers_have_paid_lines(seeded_session: Session) -> None:
    paid_types = {
        f.dealer.dealer_type
        for f in _approved_line_facts(seeded_session)
        if f.has_rate and not f.below_minimum
    }

    assert paid_types == {DealerType.EMPLOYEE, DealerType.BUSINESS}


def test_scenario_line_payout_requires_flooring(seeded_session: Session) -> None:
    """At least one PAID line whose amount x rate is not a whole won (floor matters)."""

    def rate_bp(f: LineFacts) -> int:
        base = f.special_rate_bp if f.special_rate_bp is not None else f.product.base_rate_bp
        assert base is not None
        return base + max(f.matching_bonuses, default=0)

    assert any(
        (f.prescription.quantity * f.prescription.unit_price * rate_bp(f)) % 10000 != 0
        for f in _approved_line_facts(seeded_session)
        if f.has_rate and not f.below_minimum
    )


def test_scenario_dealer_without_prescriptions_exists(seeded_session: Session) -> None:
    """Spec 6.5: a dealer with no lines still appears as a zero row."""
    dealer_ids = set(seeded_session.scalars(select(Dealer.id)).all())
    with_lines = set(seeded_session.scalars(select(Prescription.dealer_id)).all())

    assert dealer_ids - with_lines
