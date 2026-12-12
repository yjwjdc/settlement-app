"""Issue #6: settlement confirmation, snapshot and confirmed-month queries.

Spec: docs/specs/settlement.md 6.7, 8 (POST /api/settlements/{month}/confirm), 8.2,
9 (invariants 5-8), 10, 15 (AC7, AC8).

Every test runs on the fixed ``clock`` fixture (conftest), never the real date.
Test-only data for 2026-11 with hand-computed amounts:

- dealer 1 (EMPLOYEE): line 1 PAID 10,000 / line 2 NO_RATE / line 3 NOT_APPROVED
- dealer 2 (BUSINESS): line 4 OTHER_MONTH (prescribed 2026-10) / line 5 BELOW_MINIMUM /
  line 6 PAID 9,999
"""

from collections.abc import Iterator
from datetime import UTC, date, datetime
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine, event, func, select, text
from sqlalchemy.orm import Session

from app.clock import FixedClock
from app.domain.months import KST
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
)

MONTH = "2026-11"
MANAGER = {"X-Actor-Type": "MANAGER", "X-Actor-Id": "1"}
DEALER_1 = {"X-Actor-Type": "DEALER", "X-Actor-Id": "1"}
DEALER_2 = {"X-Actor-Type": "DEALER", "X-Actor-Id": "2"}

CONFIRMABLE = datetime(2026, 12, 15, 0, 0, 0, tzinfo=KST)
JUST_BEFORE = datetime(2026, 12, 14, 23, 59, 59, tzinfo=KST)

APPROVED = ApprovalStatus.APPROVED

DEALER_1_ROW = {
    "dealer_id": 1,
    "dealer_name": "딜러일",
    "dealer_type": "EMPLOYEE",
    "grade_name": "일반",
    "prescription_total": 105_000,
    "gross_payout": 10_000,
    "income_tax": 0,
    "local_tax": 0,
    "net_payout": 10_000,
}
DEALER_2_ROW = {
    "dealer_id": 2,
    "dealer_name": "딜러이",
    "dealer_type": "BUSINESS",
    "grade_name": "일반",
    "prescription_total": 179_999,
    "gross_payout": 9_999,
    "income_tax": 299,
    "local_tax": 29,
    "net_payout": 9_671,
}


def _rx(
    rx_id: int,
    dealer_id: int,
    product_id: int,
    prescribed: date,
    submitted: date,
    quantity: int,
    unit_price: int,
    status: ApprovalStatus = APPROVED,
) -> Prescription:
    return Prescription(
        id=rx_id,
        dealer_id=dealer_id,
        product_id=product_id,
        hospital_name=f"병원{rx_id}",
        prescription_date=prescribed,
        submitted_date=submitted,
        quantity=quantity,
        unit_price=unit_price,
        approval_status=status,
    )


@pytest.fixture
def dataset(db_session: Session) -> Session:
    session = db_session
    session.add_all(
        [
            Manager(id=1, name="담당자"),
            DealerGrade(id=1, name="일반"),
            PharmaCompany(id=1, name="가제약", company_rate_bp=4000, min_payout_amount=0),
            PharmaCompany(id=2, name="나제약", company_rate_bp=3000, min_payout_amount=100_000),
        ]
    )
    session.flush()
    session.add_all(
        [
            Dealer(id=1, name="딜러일", dealer_type=DealerType.EMPLOYEE, grade_id=1),
            Dealer(id=2, name="딜러이", dealer_type=DealerType.BUSINESS, grade_id=1),
            Product(id=1, pharma_id=1, name="가정", base_rate_bp=1000),
            Product(id=2, pharma_id=1, name="가시럽", base_rate_bp=None),
            Product(id=3, pharma_id=2, name="나정", base_rate_bp=1250),
        ]
    )
    session.flush()
    session.add_all(
        [
            _rx(1, 1, 1, date(2026, 11, 3), date(2026, 11, 5), 10, 10_000),
            _rx(2, 1, 2, date(2026, 11, 4), date(2026, 11, 4), 1, 5_000),
            _rx(3, 1, 1, date(2026, 11, 10), date(2026, 11, 10), 1, 1_000, ApprovalStatus.PENDING),
            _rx(4, 2, 1, date(2026, 10, 20), date(2026, 11, 2), 1, 50_000),
            _rx(5, 2, 3, date(2026, 11, 15), date(2026, 11, 15), 1, 80_000),
            _rx(6, 2, 1, date(2026, 11, 20), date(2026, 11, 20), 3, 33_333),
        ]
    )
    session.commit()
    return session


def _confirm(client: TestClient, month: str = MONTH, headers: dict[str, str] = MANAGER) -> Any:
    return client.post(f"/api/settlements/{month}/confirm", headers=headers)


def _summary(client: TestClient, headers: dict[str, str] = MANAGER, month: str = MONTH) -> Any:
    return client.get(f"/api/settlements?month={month}", headers=headers)


def _lines(client: TestClient, headers: dict[str, str] = MANAGER, query: str = "") -> Any:
    return client.get(f"/api/settlements/lines?month={MONTH}{query}", headers=headers)


def _error_code(response: Any) -> str:
    code: str = response.json()["error"]["code"]
    return code


def _count(session: Session, model: type[Any]) -> int:
    session.expire_all()
    return session.scalar(select(func.count()).select_from(model)) or 0


# --- confirmable time (AC7) ---------------------------------------------------------


def test_confirm_just_before_confirmable_at_is_409_too_early(
    client: TestClient, dataset: Session, clock: FixedClock
) -> None:
    clock.set(JUST_BEFORE)

    response = _confirm(client)

    assert response.status_code == 409
    assert _error_code(response) == "CONFIRM_TOO_EARLY"
    assert _count(dataset, Settlement) == 0


def test_confirm_at_confirmable_at_is_201_with_final_summary(
    client: TestClient, dataset: Session, clock: FixedClock
) -> None:
    clock.set(CONFIRMABLE)

    response = _confirm(client)

    assert response.status_code == 201
    assert response.json() == {
        "month": MONTH,
        "is_final": True,
        "confirmable_at": "2026-12-15T00:00:00+09:00",
        "confirmed_at": "2026-12-15T00:00:00+09:00",
        "can_confirm": False,
        "rows": [
            {**DEALER_1_ROW, "company_revenue": 42_000},
            {**DEALER_2_ROW, "company_revenue": 63_999},
        ],
        "totals": {
            "prescription_total": 284_999,
            "gross_payout": 19_999,
            "income_tax": 299,
            "local_tax": 29,
            "net_payout": 19_671,
            "company_revenue": 105_999,
        },
    }


def test_confirmable_at_compares_instants_not_wall_clock(
    client: TestClient, dataset: Session, clock: FixedClock
) -> None:
    # 2026-12-14 15:00 UTC is exactly 2026-12-15 00:00 KST.
    clock.set(datetime(2026, 12, 14, 14, 59, 59, tzinfo=UTC))
    assert _confirm(client).status_code == 409

    clock.set(datetime(2026, 12, 14, 15, 0, 0, tzinfo=UTC))
    response = _confirm(client)

    assert response.status_code == 201
    assert response.json()["confirmed_at"] == "2026-12-15T00:00:00+09:00"


def test_december_is_confirmable_on_january_15_next_year(
    client: TestClient, dataset: Session, clock: FixedClock
) -> None:
    clock.set(datetime(2027, 1, 14, 23, 59, 59, tzinfo=KST))
    early = _confirm(client, "2026-12")
    assert early.status_code == 409
    assert _error_code(early) == "CONFIRM_TOO_EARLY"

    clock.set(datetime(2027, 1, 15, 0, 0, 0, tzinfo=KST))
    response = _confirm(client, "2026-12")

    assert response.status_code == 201
    assert response.json()["confirmable_at"] == "2027-01-15T00:00:00+09:00"
    assert response.json()["is_final"] is True


def test_future_month_is_too_early(client: TestClient, dataset: Session) -> None:
    response = _confirm(client, "2030-01")

    assert response.status_code == 409
    assert _error_code(response) == "CONFIRM_TOO_EARLY"


# --- already confirmed (AC7, invariant 6) -------------------------------------------


def test_reconfirm_is_409_already_confirmed(
    client: TestClient, dataset: Session, clock: FixedClock
) -> None:
    clock.set(CONFIRMABLE)
    assert _confirm(client).status_code == 201

    clock.set(datetime(2027, 3, 1, tzinfo=KST))
    response = _confirm(client)

    assert response.status_code == 409
    assert _error_code(response) == "ALREADY_CONFIRMED"
    assert _count(dataset, Settlement) == 1
    # The original confirmation time is kept.
    assert _summary(client).json()["confirmed_at"] == "2026-12-15T00:00:00+09:00"


def _insert_settlement_row(session: Session, month: str = MONTH) -> None:
    session.execute(
        text(
            "INSERT INTO settlements (month, confirmed_at, confirmed_by_manager_id)"
            " VALUES (:month, :at, 1)"
        ),
        {"month": month, "at": "2026-12-19 16:00:00.000000"},
    )
    session.commit()


def test_existing_settlement_row_is_409_already_confirmed(
    client: TestClient, dataset: Session, clock: FixedClock
) -> None:
    _insert_settlement_row(dataset)
    clock.set(CONFIRMABLE)

    response = _confirm(client)

    assert response.status_code == 409
    assert _error_code(response) == "ALREADY_CONFIRMED"


def test_concurrent_confirm_unique_violation_is_409_already_confirmed(
    client: TestClient, dataset: Session, clock: FixedClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Simulate a concurrent request that committed between the pre-check and the insert:
    # the pre-check sees no settlement, the INSERT hits the settlements.month unique index.
    import app.services.settlement_confirm as confirm_module

    monkeypatch.setattr(confirm_module, "_is_confirmed", lambda _session, _month: False)
    _insert_settlement_row(dataset)
    clock.set(CONFIRMABLE)

    response = _confirm(client)

    assert response.status_code == 409
    assert _error_code(response) == "ALREADY_CONFIRMED"
    assert _count(dataset, Settlement) == 1
    assert _count(dataset, SettlementDealerResult) == 0
    assert _count(dataset, SettlementLineResult) == 0


# --- authorization and validation ---------------------------------------------------


@pytest.mark.parametrize("headers", [DEALER_1, DEALER_2])
def test_dealer_cannot_confirm(
    client: TestClient, dataset: Session, clock: FixedClock, headers: dict[str, str]
) -> None:
    clock.set(CONFIRMABLE)

    response = _confirm(client, headers=headers)

    assert response.status_code == 403
    assert _error_code(response) == "FORBIDDEN"
    assert _count(dataset, Settlement) == 0


def test_dealer_cannot_confirm_even_when_too_early(client: TestClient, dataset: Session) -> None:
    response = _confirm(client, headers=DEALER_1)

    assert response.status_code == 403
    assert _error_code(response) == "FORBIDDEN"


@pytest.mark.parametrize(
    "headers",
    [{}, {"X-Actor-Type": "MANAGER", "X-Actor-Id": "99"}, {"X-Actor-Type": "X", "X-Actor-Id": "1"}],
)
def test_confirm_without_valid_actor_is_401(
    client: TestClient, dataset: Session, clock: FixedClock, headers: dict[str, str]
) -> None:
    clock.set(CONFIRMABLE)

    response = _confirm(client, headers=headers)

    assert response.status_code == 401
    assert _error_code(response) == "UNAUTHENTICATED"
    assert _count(dataset, Settlement) == 0


@pytest.mark.parametrize("month", ["2026-13", "2026-1", "202611", "abcd-ef"])
def test_confirm_invalid_month_is_422(client: TestClient, dataset: Session, month: str) -> None:
    response = _confirm(client, month)

    assert response.status_code == 422
    assert _error_code(response) == "VALIDATION_ERROR"


# --- snapshot storage ---------------------------------------------------------------


def test_confirm_stores_snapshot_with_display_names(
    client: TestClient, dataset: Session, clock: FixedClock
) -> None:
    clock.set(CONFIRMABLE)
    assert _confirm(client).status_code == 201

    dataset.expire_all()
    settlement = dataset.scalars(select(Settlement)).one()
    assert settlement.month == MONTH
    assert settlement.confirmed_by_manager_id == 1

    dealers = dataset.scalars(
        select(SettlementDealerResult).order_by(SettlementDealerResult.dealer_id)
    ).all()
    assert [(d.dealer_id, d.dealer_name, d.grade_name) for d in dealers] == [
        (1, "딜러일", "일반"),
        (2, "딜러이", "일반"),
    ]
    assert all(d.settlement_id == settlement.id for d in dealers)

    lines = {
        line.prescription_id: line for line in dataset.scalars(select(SettlementLineResult)).all()
    }
    assert set(lines) == {1, 2, 3, 4, 5, 6}
    line1 = lines[1]
    assert (line1.dealer_name, line1.pharma_name, line1.product_name, line1.hospital_name) == (
        "딜러일",
        "가제약",
        "가정",
        "병원1",
    )
    assert (line1.status, line1.applied_rate_bp, line1.payout, line1.company_revenue) == (
        "PAID",
        1000,
        10_000,
        40_000,
    )
    assert (lines[4].status, lines[4].applied_rate_bp, lines[4].payout) == ("OTHER_MONTH", None, 0)


# --- confirmed month queries return the snapshot (AC8, invariant 5) ------------------


def _mutate_everything(session: Session) -> None:
    """Change prescriptions, rates, events and master names after confirmation."""
    session.add(_rx(10, 1, 1, date(2026, 11, 28), date(2026, 11, 29), 5, 100_000))
    session.add(_rx(11, 2, 1, date(2026, 10, 1), date(2026, 11, 30), 1, 7_000))
    session.flush()
    rx1 = session.get(Prescription, 1)
    assert rx1 is not None
    rx1.quantity = 99
    rx3 = session.get(Prescription, 3)
    assert rx3 is not None
    rx3.approval_status = APPROVED
    product1 = session.get(Product, 1)
    assert product1 is not None
    product1.base_rate_bp = 5000
    product1.name = "새가정"
    pharma1 = session.get(PharmaCompany, 1)
    assert pharma1 is not None
    pharma1.company_rate_bp = 9000
    pharma1.name = "새가제약"
    pharma2 = session.get(PharmaCompany, 2)
    assert pharma2 is not None
    pharma2.min_payout_amount = 0
    dealer1 = session.get(Dealer, 1)
    assert dealer1 is not None
    dealer1.name = "새딜러일"
    dealer2 = session.get(Dealer, 2)
    assert dealer2 is not None
    dealer2.dealer_type = DealerType.EMPLOYEE
    grade = session.get(DealerGrade, 1)
    assert grade is not None
    grade.name = "새등급"
    session.add(
        Event(
            id=1,
            name="이벤트",
            pharma_id=1,
            product_id=None,
            start_month="2026-11",
            end_month="2026-11",
            bonus_rate_bp=500,
        )
    )
    session.commit()


def test_confirmed_month_is_unchanged_by_later_data_changes(
    client: TestClient, dataset: Session, clock: FixedClock
) -> None:
    clock.set(CONFIRMABLE)
    confirmed = _confirm(client).json()
    summary_before = _summary(client).json()
    lines_before = _lines(client).json()

    _mutate_everything(dataset)
    clock.set(datetime(2027, 6, 1, tzinfo=KST))

    summary_after = _summary(client).json()
    lines_after = _lines(client).json()
    assert summary_after == summary_before == confirmed
    assert lines_after == lines_before
    assert summary_after["is_final"] is True
    assert lines_after["is_final"] is True
    assert lines_after["total"] == 6
    items = {i["prescription_id"]: i for i in lines_after["items"]}
    assert items[1]["dealer_name"] == "딜러일"
    assert items[1]["product_name"] == "가정"
    assert items[1]["pharma_name"] == "가제약"
    assert items[1]["quantity"] == 10
    assert items[1]["applied_rate"] == "10.00"
    assert items[3]["status"] == "NOT_APPROVED"


def test_estimated_month_still_reflects_changes(
    client: TestClient, dataset: Session, clock: FixedClock
) -> None:
    # Control: the same changes do change an unconfirmed month.
    before = _summary(client).json()
    _mutate_everything(dataset)
    after = _summary(client).json()

    assert before["is_final"] is False
    assert after["is_final"] is False
    assert after["rows"] != before["rows"]


def test_confirmed_snapshot_equals_estimate_at_confirmation(
    client: TestClient, dataset: Session, clock: FixedClock
) -> None:
    clock.set(CONFIRMABLE)
    estimated_summary = _summary(client).json()
    estimated_lines = _lines(client).json()

    _confirm(client)

    final_summary = _summary(client).json()
    final_lines = _lines(client).json()
    assert final_summary["rows"] == estimated_summary["rows"]
    assert final_summary["totals"] == estimated_summary["totals"]
    assert final_lines["items"] == estimated_lines["items"]
    assert final_lines["total"] == estimated_lines["total"]


def test_dealer_gets_only_own_snapshot_without_company_revenue(
    client: TestClient, dataset: Session, clock: FixedClock
) -> None:
    clock.set(CONFIRMABLE)
    _confirm(client)
    _mutate_everything(dataset)

    response = _summary(client, DEALER_2)

    assert response.status_code == 200
    body = response.json()
    assert body["is_final"] is True
    assert body["confirmed_at"] == "2026-12-15T00:00:00+09:00"
    assert body["can_confirm"] is False
    assert body["rows"] == [DEALER_2_ROW]
    assert body["totals"] == {
        key: DEALER_2_ROW[key]
        for key in ("prescription_total", "gross_payout", "income_tax", "local_tax", "net_payout")
    }
    assert "company_revenue" not in response.text


def test_dealer_snapshot_lines_are_own_only(
    client: TestClient, dataset: Session, clock: FixedClock
) -> None:
    clock.set(CONFIRMABLE)
    _confirm(client)

    own = _lines(client, DEALER_1)
    assert own.status_code == 200
    assert own.json()["is_final"] is True
    assert {i["dealer_id"] for i in own.json()["items"]} == {1}
    assert own.json()["total"] == 3
    assert "company_revenue" not in own.text

    other = _lines(client, DEALER_1, "&dealer_id=2")
    assert other.status_code == 403
    assert _error_code(other) == "FORBIDDEN"


def test_snapshot_lines_filters_order_and_pagination(
    client: TestClient, dataset: Session, clock: FixedClock
) -> None:
    clock.set(CONFIRMABLE)
    _confirm(client)

    all_items = _lines(client).json()["items"]
    # Order: prescription month, dealer, id. Line 4 (prescribed 2026-10) comes first.
    assert [i["prescription_id"] for i in all_items] == [4, 1, 2, 3, 5, 6]

    by_dealer = _lines(client, MANAGER, "&dealer_id=2").json()
    assert [i["prescription_id"] for i in by_dealer["items"]] == [4, 5, 6]

    paid = _lines(client, MANAGER, "&status=PAID").json()
    assert [i["prescription_id"] for i in paid["items"]] == [1, 6]
    assert paid["total"] == 2

    page2 = _lines(client, MANAGER, "&page=2&size=4").json()
    assert (page2["page"], page2["size"], page2["total"]) == (2, 4, 6)
    assert [i["prescription_id"] for i in page2["items"]] == [5, 6]

    beyond = _lines(client, MANAGER, "&page=3&size=4").json()
    assert beyond["items"] == []
    assert beyond["total"] == 6


def test_snapshot_lines_unknown_dealer_is_404(
    client: TestClient, dataset: Session, clock: FixedClock
) -> None:
    clock.set(CONFIRMABLE)
    _confirm(client)

    response = _lines(client, MANAGER, "&dealer_id=999")

    assert response.status_code == 404
    assert _error_code(response) == "NOT_FOUND"


def test_confirming_one_month_does_not_finalize_others(
    client: TestClient, dataset: Session, clock: FixedClock
) -> None:
    clock.set(CONFIRMABLE)
    _confirm(client)

    october = _summary(client, month="2026-10").json()
    december = _summary(client, month="2026-12").json()

    assert october["is_final"] is False
    assert december["is_final"] is False
    assert october["can_confirm"] is True  # 2026-10 became confirmable on 2026-11-15
    assert december["can_confirm"] is False


# --- can_confirm --------------------------------------------------------------------


@pytest.mark.parametrize(
    ("headers", "now", "confirmed", "expected"),
    [
        (MANAGER, JUST_BEFORE, False, False),
        (MANAGER, CONFIRMABLE, False, True),
        (MANAGER, datetime(2027, 5, 1, tzinfo=KST), False, True),
        (MANAGER, CONFIRMABLE, True, False),
        (DEALER_1, JUST_BEFORE, False, False),
        (DEALER_1, CONFIRMABLE, False, False),
        (DEALER_1, CONFIRMABLE, True, False),
    ],
)
def test_can_confirm_combinations(
    client: TestClient,
    dataset: Session,
    clock: FixedClock,
    headers: dict[str, str],
    now: datetime,
    confirmed: bool,
    expected: bool,
) -> None:
    if confirmed:
        clock.set(CONFIRMABLE)
        assert _confirm(client).status_code == 201
    clock.set(now)

    body = _summary(client, headers).json()

    assert body["can_confirm"] is expected
    assert body["is_final"] is confirmed


# --- single transaction (spec 10) ---------------------------------------------------


@pytest.fixture
def failing_line_insert(app: FastAPI) -> Iterator[None]:
    """Make the INSERT into settlement_line_results fail inside the confirm transaction."""
    engine: Engine = app.state.engine

    def _fail(
        _conn: Any, _cursor: Any, statement: str, _params: Any, _context: Any, _many: bool
    ) -> None:
        if statement.lstrip().upper().startswith("INSERT INTO SETTLEMENT_LINE_RESULTS"):
            raise RuntimeError("injected failure")

    event.listen(engine, "before_cursor_execute", _fail)
    try:
        yield
    finally:
        event.remove(engine, "before_cursor_execute", _fail)


def test_failure_while_saving_snapshot_rolls_back_everything(
    client: TestClient, dataset: Session, clock: FixedClock, failing_line_insert: None
) -> None:
    clock.set(CONFIRMABLE)

    response = _confirm(client)

    assert response.status_code == 500
    assert _error_code(response) == "INTERNAL_ERROR"
    assert "injected" not in response.text
    assert _count(dataset, Settlement) == 0
    assert _count(dataset, SettlementDealerResult) == 0
    assert _count(dataset, SettlementLineResult) == 0
    summary = _summary(client).json()
    assert summary["is_final"] is False
    assert summary["can_confirm"] is True


def test_confirm_succeeds_after_a_rolled_back_attempt(
    client: TestClient, app: FastAPI, dataset: Session, clock: FixedClock
) -> None:
    clock.set(CONFIRMABLE)
    engine: Engine = app.state.engine
    calls = {"n": 0}

    def _fail_once(
        _conn: Any, _cursor: Any, statement: str, _params: Any, _context: Any, _many: bool
    ) -> None:
        if statement.lstrip().upper().startswith("INSERT INTO SETTLEMENT_DEALER_RESULTS"):
            calls["n"] += 1
            if calls["n"] == 1:
                raise RuntimeError("injected failure")

    event.listen(engine, "before_cursor_execute", _fail_once)
    try:
        assert _confirm(client).status_code == 500
        assert _count(dataset, Settlement) == 0
        assert _confirm(client).status_code == 201
    finally:
        event.remove(engine, "before_cursor_execute", _fail_once)

    assert _count(dataset, Settlement) == 1
    assert _count(dataset, SettlementDealerResult) == 2
    assert _count(dataset, SettlementLineResult) == 6
