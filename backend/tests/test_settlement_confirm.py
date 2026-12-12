"""Issues #6 / #18: per-dealer settlement confirmation, snapshot and mixed queries.

Spec: docs/specs/settlement.md 6.7, 7 (settlements), 8 (POST
/api/settlements/{month}/dealers/{dealer_id}/confirm), 8.1, 8.2, 9 (invariants 5-9), 10,
15 (AC7, AC8, AC9). Change 3 moved confirmation from the month to (month, dealer).

Every test runs on the fixed ``clock`` fixture (conftest), never the real date.
Test-only data for 2026-11 with hand-computed amounts:

- dealer 1 (EMPLOYEE): line 1 PAID 10,000 / line 2 NO_RATE / line 3 NOT_APPROVED
- dealer 2 (BUSINESS): line 4 OTHER_MONTH (prescribed 2026-10) / line 5 BELOW_MINIMUM /
  line 6 PAID 9,999
- dealer 3 (EMPLOYEE): no lines -> 0-won row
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
CONFIRMABLE_ISO = "2026-12-15T00:00:00+09:00"
JUST_BEFORE = datetime(2026, 12, 14, 23, 59, 59, tzinfo=KST)

APPROVED = ApprovalStatus.APPROVED
AMOUNT_KEYS = ("prescription_total", "gross_payout", "income_tax", "local_tax", "net_payout")
ZERO_TOTALS = dict.fromkeys(AMOUNT_KEYS, 0)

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
DEALER_3_ROW = {
    "dealer_id": 3,
    "dealer_name": "딜러삼",
    "dealer_type": "EMPLOYEE",
    "grade_name": "일반",
    **ZERO_TOTALS,
}
ALL_TOTALS = {
    "prescription_total": 284_999,
    "gross_payout": 19_999,
    "income_tax": 299,
    "local_tax": 29,
    "net_payout": 19_671,
    "company_revenue": 105_999,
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
            Dealer(id=3, name="딜러삼", dealer_type=DealerType.EMPLOYEE, grade_id=1),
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


def _confirm(
    client: TestClient,
    dealer_id: int | str = 1,
    month: str = MONTH,
    headers: dict[str, str] = MANAGER,
) -> Any:
    return client.post(f"/api/settlements/{month}/dealers/{dealer_id}/confirm", headers=headers)


def _summary(client: TestClient, headers: dict[str, str] = MANAGER, month: str = MONTH) -> Any:
    return client.get(f"/api/settlements?month={month}", headers=headers)


def _lines(client: TestClient, headers: dict[str, str] = MANAGER, query: str = "") -> Any:
    return client.get(f"/api/settlements/lines?month={MONTH}{query}", headers=headers)


def _rows_by_dealer(body: dict[str, Any]) -> dict[int, dict[str, Any]]:
    return {row["dealer_id"]: row for row in body["rows"]}


def _error_code(response: Any) -> str:
    code: str = response.json()["error"]["code"]
    return code


def _count(session: Session, model: type[Any]) -> int:
    session.expire_all()
    return session.scalar(select(func.count()).select_from(model)) or 0


def _snapshot_counts(session: Session) -> tuple[int, int, int]:
    return (
        _count(session, Settlement),
        _count(session, SettlementDealerResult),
        _count(session, SettlementLineResult),
    )


# --- confirmable time (AC7) ---------------------------------------------------------


def test_confirm_just_before_confirmable_at_is_409_too_early(
    client: TestClient, dataset: Session, clock: FixedClock
) -> None:
    clock.set(JUST_BEFORE)

    response = _confirm(client, 1)

    assert response.status_code == 409
    assert _error_code(response) == "CONFIRM_TOO_EARLY"
    assert _snapshot_counts(dataset) == (0, 0, 0)


def test_confirm_at_confirmable_at_is_201_with_updated_month_summary(
    client: TestClient, dataset: Session, clock: FixedClock
) -> None:
    clock.set(CONFIRMABLE)

    response = _confirm(client, 1)

    assert response.status_code == 201
    assert response.json() == {
        "month": MONTH,
        "confirmable_at": CONFIRMABLE_ISO,
        "dealer_count": 3,
        "confirmed_count": 1,
        "rows": [
            {
                **DEALER_1_ROW,
                "company_revenue": 42_000,
                "is_final": True,
                "confirmed_at": CONFIRMABLE_ISO,
                "can_confirm": False,
            },
            {
                **DEALER_2_ROW,
                "company_revenue": 63_999,
                "is_final": False,
                "confirmed_at": None,
                "can_confirm": True,
            },
            {
                **DEALER_3_ROW,
                "company_revenue": 0,
                "is_final": False,
                "confirmed_at": None,
                "can_confirm": True,
            },
        ],
        "totals": ALL_TOTALS,
        "confirmed_totals": {
            **{key: DEALER_1_ROW[key] for key in AMOUNT_KEYS},
            "company_revenue": 42_000,
        },
    }


def test_confirmable_at_compares_instants_not_wall_clock(
    client: TestClient, dataset: Session, clock: FixedClock
) -> None:
    # 2026-12-14 15:00 UTC is exactly 2026-12-15 00:00 KST.
    clock.set(datetime(2026, 12, 14, 14, 59, 59, tzinfo=UTC))
    assert _confirm(client, 1).status_code == 409

    clock.set(datetime(2026, 12, 14, 15, 0, 0, tzinfo=UTC))
    response = _confirm(client, 1)

    assert response.status_code == 201
    assert _rows_by_dealer(response.json())[1]["confirmed_at"] == CONFIRMABLE_ISO


def test_december_is_confirmable_on_january_15_next_year(
    client: TestClient, dataset: Session, clock: FixedClock
) -> None:
    clock.set(datetime(2027, 1, 14, 23, 59, 59, tzinfo=KST))
    early = _confirm(client, 2, "2026-12")
    assert early.status_code == 409
    assert _error_code(early) == "CONFIRM_TOO_EARLY"

    clock.set(datetime(2027, 1, 15, 0, 0, 0, tzinfo=KST))
    response = _confirm(client, 2, "2026-12")

    assert response.status_code == 201
    body = response.json()
    assert body["confirmable_at"] == "2027-01-15T00:00:00+09:00"
    assert _rows_by_dealer(body)[2]["is_final"] is True
    assert body["confirmed_count"] == 1


def test_future_month_is_too_early(client: TestClient, dataset: Session) -> None:
    response = _confirm(client, 1, "2030-01")

    assert response.status_code == 409
    assert _error_code(response) == "CONFIRM_TOO_EARLY"


# --- already confirmed (AC7, invariant 6) -------------------------------------------


def test_reconfirm_same_dealer_is_409_already_confirmed(
    client: TestClient, dataset: Session, clock: FixedClock
) -> None:
    clock.set(CONFIRMABLE)
    assert _confirm(client, 1).status_code == 201
    counts = _snapshot_counts(dataset)

    clock.set(datetime(2027, 3, 1, tzinfo=KST))
    response = _confirm(client, 1)

    assert response.status_code == 409
    assert _error_code(response) == "ALREADY_CONFIRMED"
    assert _snapshot_counts(dataset) == counts
    # The original confirmation time is kept.
    assert _rows_by_dealer(_summary(client).json())[1]["confirmed_at"] == CONFIRMABLE_ISO


def test_other_dealer_of_same_month_can_still_be_confirmed(
    client: TestClient, dataset: Session, clock: FixedClock
) -> None:
    clock.set(CONFIRMABLE)
    assert _confirm(client, 1).status_code == 201

    clock.set(datetime(2026, 12, 16, 9, 30, tzinfo=KST))
    response = _confirm(client, 2)

    assert response.status_code == 201
    body = response.json()
    rows = _rows_by_dealer(body)
    assert (rows[1]["is_final"], rows[1]["confirmed_at"]) == (True, CONFIRMABLE_ISO)
    assert (rows[2]["is_final"], rows[2]["confirmed_at"]) == (True, "2026-12-16T09:30:00+09:00")
    assert (rows[3]["is_final"], rows[3]["can_confirm"]) == (False, True)
    assert (body["dealer_count"], body["confirmed_count"]) == (3, 2)
    assert body["confirmed_totals"] == ALL_TOTALS  # dealer 3 has only zeros
    assert _count(dataset, Settlement) == 2


def _insert_settlement_row(session: Session, dealer_id: int = 1, month: str = MONTH) -> None:
    session.execute(
        text(
            "INSERT INTO settlements (month, dealer_id, confirmed_at, confirmed_by_manager_id)"
            " VALUES (:month, :dealer_id, :at, 1)"
        ),
        {"month": month, "dealer_id": dealer_id, "at": "2026-12-19 16:00:00.000000"},
    )
    session.commit()


def test_existing_settlement_row_is_409_already_confirmed(
    client: TestClient, dataset: Session, clock: FixedClock
) -> None:
    _insert_settlement_row(dataset, dealer_id=1)
    clock.set(CONFIRMABLE)

    response = _confirm(client, 1)

    assert response.status_code == 409
    assert _error_code(response) == "ALREADY_CONFIRMED"


def test_concurrent_confirm_unique_violation_is_409_already_confirmed(
    client: TestClient, dataset: Session, clock: FixedClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Simulate a concurrent request that committed between the pre-check and the insert:
    # the pre-check sees no settlement, the INSERT hits the (month, dealer_id) unique index.
    import app.services.settlement_confirm as confirm_module

    monkeypatch.setattr(confirm_module, "_is_confirmed", lambda *_args: False)
    _insert_settlement_row(dataset, dealer_id=1)
    clock.set(CONFIRMABLE)

    response = _confirm(client, 1)

    assert response.status_code == 409
    assert _error_code(response) == "ALREADY_CONFIRMED"
    assert _snapshot_counts(dataset) == (1, 0, 0)


# --- authorization, unknown dealer and validation -----------------------------------


@pytest.mark.parametrize(("headers", "dealer_id"), [(DEALER_1, 1), (DEALER_1, 2), (DEALER_2, 2)])
def test_dealer_cannot_confirm(
    client: TestClient,
    dataset: Session,
    clock: FixedClock,
    headers: dict[str, str],
    dealer_id: int,
) -> None:
    clock.set(CONFIRMABLE)

    response = _confirm(client, dealer_id, headers=headers)

    assert response.status_code == 403
    assert _error_code(response) == "FORBIDDEN"
    assert _snapshot_counts(dataset) == (0, 0, 0)


@pytest.mark.parametrize("dealer_id", [1, 999])
def test_dealer_cannot_confirm_even_when_too_early_or_unknown(
    client: TestClient, dataset: Session, dealer_id: int
) -> None:
    response = _confirm(client, dealer_id, headers=DEALER_1)

    assert response.status_code == 403
    assert _error_code(response) == "FORBIDDEN"


@pytest.mark.parametrize("dealer_id", [999, 0, -1])
def test_confirm_unknown_dealer_is_404(
    client: TestClient, dataset: Session, clock: FixedClock, dealer_id: int
) -> None:
    clock.set(CONFIRMABLE)

    response = _confirm(client, dealer_id)

    assert response.status_code == 404
    assert _error_code(response) == "NOT_FOUND"
    assert _snapshot_counts(dataset) == (0, 0, 0)


@pytest.mark.parametrize(
    "headers",
    [{}, {"X-Actor-Type": "MANAGER", "X-Actor-Id": "99"}, {"X-Actor-Type": "X", "X-Actor-Id": "1"}],
)
def test_confirm_without_valid_actor_is_401(
    client: TestClient, dataset: Session, clock: FixedClock, headers: dict[str, str]
) -> None:
    clock.set(CONFIRMABLE)

    response = _confirm(client, 1, headers=headers)

    assert response.status_code == 401
    assert _error_code(response) == "UNAUTHENTICATED"
    assert _snapshot_counts(dataset) == (0, 0, 0)


@pytest.mark.parametrize("month", ["2026-13", "2026-1", "202611", "abcd-ef"])
def test_confirm_invalid_month_is_422(
    client: TestClient, dataset: Session, clock: FixedClock, month: str
) -> None:
    clock.set(CONFIRMABLE)
    response = _confirm(client, 1, month)

    assert response.status_code == 422
    assert _error_code(response) == "VALIDATION_ERROR"
    assert _snapshot_counts(dataset) == (0, 0, 0)


@pytest.mark.parametrize("dealer_id", ["abc", "1.5"])
def test_confirm_non_integer_dealer_id_is_422(
    client: TestClient, dataset: Session, clock: FixedClock, dealer_id: str
) -> None:
    clock.set(CONFIRMABLE)
    response = _confirm(client, dealer_id)

    assert response.status_code == 422
    assert _error_code(response) == "VALIDATION_ERROR"


def test_month_level_confirm_endpoint_is_removed(
    client: TestClient, dataset: Session, clock: FixedClock
) -> None:
    clock.set(CONFIRMABLE)

    response = client.post(f"/api/settlements/{MONTH}/confirm", headers=MANAGER)

    assert response.status_code in (404, 405)
    assert _error_code(response) in ("NOT_FOUND", "METHOD_NOT_ALLOWED")
    assert _snapshot_counts(dataset) == (0, 0, 0)


# --- snapshot storage ---------------------------------------------------------------


def test_confirm_stores_only_that_dealers_snapshot_with_display_names(
    client: TestClient, dataset: Session, clock: FixedClock
) -> None:
    clock.set(CONFIRMABLE)
    assert _confirm(client, 1).status_code == 201

    dataset.expire_all()
    settlement = dataset.scalars(select(Settlement)).one()
    assert (settlement.month, settlement.dealer_id, settlement.confirmed_by_manager_id) == (
        MONTH,
        1,
        1,
    )

    dealer_result = dataset.scalars(select(SettlementDealerResult)).one()
    assert dealer_result.settlement_id == settlement.id
    assert (dealer_result.dealer_id, dealer_result.dealer_name, dealer_result.grade_name) == (
        1,
        "딜러일",
        "일반",
    )
    assert (dealer_result.gross_payout, dealer_result.company_revenue) == (10_000, 42_000)

    lines = {
        line.prescription_id: line for line in dataset.scalars(select(SettlementLineResult)).all()
    }
    assert set(lines) == {1, 2, 3}
    assert {line.settlement_id for line in lines.values()} == {settlement.id}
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
    assert (lines[2].status, lines[2].applied_rate_bp, lines[2].payout) == ("NO_RATE", None, 0)


def test_dealer_with_other_month_line_snapshot_keeps_it(
    client: TestClient, dataset: Session, clock: FixedClock
) -> None:
    clock.set(CONFIRMABLE)
    assert _confirm(client, 2).status_code == 201

    dataset.expire_all()
    lines = {
        line.prescription_id: line for line in dataset.scalars(select(SettlementLineResult)).all()
    }
    assert set(lines) == {4, 5, 6}
    assert (lines[4].status, lines[4].applied_rate_bp, lines[4].payout) == ("OTHER_MONTH", None, 0)
    assert (lines[5].status, lines[5].payout) == ("BELOW_MINIMUM", 0)


def test_zero_won_dealer_can_be_confirmed(
    client: TestClient, dataset: Session, clock: FixedClock
) -> None:
    clock.set(CONFIRMABLE)

    response = _confirm(client, 3)

    assert response.status_code == 201
    row = _rows_by_dealer(response.json())[3]
    assert row == {
        **DEALER_3_ROW,
        "company_revenue": 0,
        "is_final": True,
        "confirmed_at": CONFIRMABLE_ISO,
        "can_confirm": False,
    }
    assert response.json()["confirmed_totals"] == {**ZERO_TOTALS, "company_revenue": 0}
    assert _snapshot_counts(dataset) == (1, 1, 0)


# --- confirmed dealers return the snapshot, others are live (AC8, invariant 5) -------


def _mutate_everything(session: Session) -> None:
    """Change prescriptions, rates, events and master names after confirmation."""
    session.add(_rx(10, 1, 1, date(2026, 11, 28), date(2026, 11, 29), 5, 100_000))
    session.add(_rx(11, 2, 1, date(2026, 10, 1), date(2026, 11, 30), 1, 7_000))
    session.add(_rx(12, 2, 1, date(2026, 11, 28), date(2026, 11, 29), 2, 100_000))
    session.flush()
    rx1 = session.get(Prescription, 1)
    assert rx1 is not None
    rx1.quantity = 99
    rx3 = session.get(Prescription, 3)
    assert rx3 is not None
    rx3.approval_status = APPROVED
    rx6 = session.get(Prescription, 6)
    assert rx6 is not None
    rx6.quantity = 4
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
    dealer1.dealer_type = DealerType.BUSINESS
    dealer2 = session.get(Dealer, 2)
    assert dealer2 is not None
    dealer2.name = "새딜러이"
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


def test_confirmed_dealer_is_unchanged_and_unconfirmed_dealer_reflects_changes(
    client: TestClient, dataset: Session, clock: FixedClock
) -> None:
    clock.set(CONFIRMABLE)
    confirmed = _confirm(client, 1).json()
    summary_before = _summary(client).json()
    d1_lines_before = _lines(client, MANAGER, "&dealer_id=1").json()
    d2_lines_before = _lines(client, MANAGER, "&dealer_id=2").json()
    assert summary_before == confirmed

    _mutate_everything(dataset)
    clock.set(datetime(2027, 6, 1, tzinfo=KST))

    summary_after = _summary(client).json()
    d1_lines_after = _lines(client, MANAGER, "&dealer_id=1").json()
    d2_lines_after = _lines(client, MANAGER, "&dealer_id=2").json()

    # Dealer 1 (confirmed): row and lines are the snapshot, byte for byte.
    rows_before, rows_after = _rows_by_dealer(summary_before), _rows_by_dealer(summary_after)
    assert rows_after[1] == rows_before[1]
    assert rows_after[1]["is_final"] is True
    assert rows_after[1]["dealer_name"] == "딜러일"
    assert rows_after[1]["dealer_type"] == "EMPLOYEE"
    assert d1_lines_after == d1_lines_before
    assert d1_lines_after["is_final"] is True
    assert d1_lines_after["total"] == 3
    items = {i["prescription_id"]: i for i in d1_lines_after["items"]}
    assert all(i["is_final"] is True for i in items.values())
    assert items[1]["dealer_name"] == "딜러일"
    assert items[1]["product_name"] == "가정"
    assert items[1]["pharma_name"] == "가제약"
    assert items[1]["quantity"] == 10
    assert items[1]["applied_rate"] == "10.00"
    assert items[3]["status"] == "NOT_APPROVED"
    assert 10 not in items  # added after confirmation

    # Dealer 2 (unconfirmed): live calculation with every change applied.
    assert rows_after[2]["is_final"] is False
    assert rows_after[2]["confirmed_at"] is None
    assert rows_after[2] != rows_before[2]
    assert rows_after[2]["dealer_name"] == "새딜러이"
    assert rows_after[2]["dealer_type"] == "EMPLOYEE"
    assert rows_after[2]["income_tax"] == 0
    assert d2_lines_after["is_final"] is False
    assert d2_lines_after != d2_lines_before
    d2_items = {i["prescription_id"]: i for i in d2_lines_after["items"]}
    assert all(i["is_final"] is False for i in d2_items.values())
    assert d2_items[6]["quantity"] == 4
    assert d2_items[6]["applied_rate"] == "55.00"
    assert d2_items[5]["status"] == "PAID"  # minimum removed
    assert 12 in d2_items

    # Totals: confirmed_totals is dealer 1's snapshot only, totals include live dealer 2.
    assert summary_after["confirmed_totals"] == summary_before["confirmed_totals"]
    assert summary_after["totals"] != summary_before["totals"]
    for key, value in summary_after["totals"].items():
        assert value == sum(row[key] for row in summary_after["rows"])


def test_unconfirmed_month_still_reflects_changes(
    client: TestClient, dataset: Session, clock: FixedClock
) -> None:
    # Control: the same changes do change dealers that are not confirmed.
    before = _summary(client).json()
    _mutate_everything(dataset)
    after = _summary(client).json()

    assert all(row["is_final"] is False for row in before["rows"] + after["rows"])
    assert after["rows"] != before["rows"]
    assert before["confirmed_count"] == after["confirmed_count"] == 0


def test_confirmed_snapshot_equals_estimate_at_confirmation(
    client: TestClient, dataset: Session, clock: FixedClock
) -> None:
    clock.set(CONFIRMABLE)
    estimated_row = _rows_by_dealer(_summary(client).json())[2]
    estimated_lines = _lines(client, MANAGER, "&dealer_id=2").json()

    _confirm(client, 2)

    final_row = _rows_by_dealer(_summary(client).json())[2]
    final_lines = _lines(client, MANAGER, "&dealer_id=2").json()
    status_keys = {"is_final", "confirmed_at", "can_confirm"}
    assert {k: v for k, v in final_row.items() if k not in status_keys} == {
        k: v for k, v in estimated_row.items() if k not in status_keys
    }
    assert [{**i, "is_final": None} for i in final_lines["items"]] == [
        {**i, "is_final": None} for i in estimated_lines["items"]
    ]
    assert final_lines["total"] == estimated_lines["total"]


# --- GET /api/settlements shape (8.1) -----------------------------------------------


def test_summary_counts_and_totals_vs_confirmed_totals(
    client: TestClient, dataset: Session, clock: FixedClock
) -> None:
    before = _summary(client).json()
    assert (before["dealer_count"], before["confirmed_count"]) == (3, 0)
    assert before["totals"] == ALL_TOTALS
    assert before["confirmed_totals"] == {**ZERO_TOTALS, "company_revenue": 0}

    clock.set(CONFIRMABLE)
    _confirm(client, 2)
    after = _summary(client).json()

    assert (after["dealer_count"], after["confirmed_count"]) == (3, 1)
    assert after["totals"] == ALL_TOTALS
    assert after["confirmed_totals"] == {
        **{key: DEALER_2_ROW[key] for key in AMOUNT_KEYS},
        "company_revenue": 63_999,
    }
    assert set(after) == {
        "month",
        "confirmable_at",
        "dealer_count",
        "confirmed_count",
        "rows",
        "totals",
        "confirmed_totals",
    }


def test_dealer_gets_only_own_snapshot_without_company_revenue_or_can_confirm(
    client: TestClient, dataset: Session, clock: FixedClock
) -> None:
    clock.set(CONFIRMABLE)
    _confirm(client, 2)
    _mutate_everything(dataset)

    response = _summary(client, DEALER_2)

    assert response.status_code == 200
    body = response.json()
    assert body == {
        "month": MONTH,
        "confirmable_at": CONFIRMABLE_ISO,
        "dealer_count": 1,
        "confirmed_count": 1,
        "rows": [{**DEALER_2_ROW, "is_final": True, "confirmed_at": CONFIRMABLE_ISO}],
        "totals": {key: DEALER_2_ROW[key] for key in AMOUNT_KEYS},
        "confirmed_totals": {key: DEALER_2_ROW[key] for key in AMOUNT_KEYS},
    }
    assert "company_revenue" not in response.text
    assert "can_confirm" not in response.text


def test_unconfirmed_dealer_view_has_zero_confirmed_totals(
    client: TestClient, dataset: Session, clock: FixedClock
) -> None:
    clock.set(CONFIRMABLE)
    _confirm(client, 2)

    response = _summary(client, DEALER_1)
    body = response.json()

    assert body["rows"] == [{**DEALER_1_ROW, "is_final": False, "confirmed_at": None}]
    assert (body["dealer_count"], body["confirmed_count"]) == (1, 0)
    assert body["confirmed_totals"] == ZERO_TOTALS
    assert body["totals"] == {key: DEALER_1_ROW[key] for key in AMOUNT_KEYS}
    assert "company_revenue" not in response.text
    assert "can_confirm" not in response.text


@pytest.mark.parametrize(
    ("now", "confirm_dealer_1", "expected"),
    [
        (JUST_BEFORE, False, {1: False, 2: False, 3: False}),
        (CONFIRMABLE, False, {1: True, 2: True, 3: True}),
        (datetime(2027, 5, 1, tzinfo=KST), False, {1: True, 2: True, 3: True}),
        (CONFIRMABLE, True, {1: False, 2: True, 3: True}),
        (datetime(2027, 5, 1, tzinfo=KST), True, {1: False, 2: True, 3: True}),
    ],
)
def test_row_can_confirm_combinations(
    client: TestClient,
    dataset: Session,
    clock: FixedClock,
    now: datetime,
    confirm_dealer_1: bool,
    expected: dict[int, bool],
) -> None:
    if confirm_dealer_1:
        clock.set(CONFIRMABLE)
        assert _confirm(client, 1).status_code == 201
    clock.set(now)

    rows = _rows_by_dealer(_summary(client).json())

    assert {dealer_id: row["can_confirm"] for dealer_id, row in rows.items()} == expected
    assert rows[1]["is_final"] is confirm_dealer_1


@pytest.mark.parametrize("headers", [DEALER_1, DEALER_2])
@pytest.mark.parametrize("now", [JUST_BEFORE, CONFIRMABLE])
def test_dealer_rows_never_have_can_confirm(
    client: TestClient, dataset: Session, clock: FixedClock, headers: dict[str, str], now: datetime
) -> None:
    clock.set(now)

    body = _summary(client, headers).json()

    assert all("can_confirm" not in row for row in body["rows"])
    assert all("company_revenue" not in row for row in body["rows"])
    assert "company_revenue" not in body["totals"]
    assert "company_revenue" not in body["confirmed_totals"]


def test_confirming_one_month_does_not_finalize_others(
    client: TestClient, dataset: Session, clock: FixedClock
) -> None:
    clock.set(CONFIRMABLE)
    _confirm(client, 1)

    october = _summary(client, month="2026-10").json()
    december = _summary(client, month="2026-12").json()

    assert all(row["is_final"] is False for row in october["rows"] + december["rows"])
    assert october["confirmed_count"] == december["confirmed_count"] == 0
    # 2026-10 became confirmable on 2026-11-15, 2026-12 only on 2027-01-15.
    assert all(row["can_confirm"] is True for row in october["rows"])
    assert all(row["can_confirm"] is False for row in december["rows"])


# --- GET /api/settlements/lines with mixed dealers ----------------------------------


def test_lines_mix_snapshot_and_live_with_item_is_final(
    client: TestClient, dataset: Session, clock: FixedClock
) -> None:
    clock.set(CONFIRMABLE)
    _confirm(client, 1)

    body = _lines(client).json()

    assert body["is_final"] is False  # dealers 2 and 3 are not confirmed
    # Order: prescription month, dealer, id. Line 4 (prescribed 2026-10) comes first.
    assert [i["prescription_id"] for i in body["items"]] == [4, 1, 2, 3, 5, 6]
    assert {i["prescription_id"]: i["is_final"] for i in body["items"]} == {
        1: True,
        2: True,
        3: True,
        4: False,
        5: False,
        6: False,
    }
    assert _lines(client, MANAGER, "&dealer_id=1").json()["is_final"] is True
    assert _lines(client, MANAGER, "&dealer_id=2").json()["is_final"] is False
    assert _lines(client, MANAGER, "&dealer_id=3").json()["is_final"] is False


def test_lines_top_level_is_final_when_every_dealer_is_confirmed(
    client: TestClient, dataset: Session, clock: FixedClock
) -> None:
    clock.set(CONFIRMABLE)
    _confirm(client, 1)
    _confirm(client, 2)
    assert _lines(client).json()["is_final"] is False  # dealer 3 (no lines) still open

    _confirm(client, 3)
    body = _lines(client).json()

    assert body["is_final"] is True
    assert all(i["is_final"] is True for i in body["items"])
    assert body["total"] == 6


def test_dealer_lines_is_final_follows_own_confirmation(
    client: TestClient, dataset: Session, clock: FixedClock
) -> None:
    clock.set(CONFIRMABLE)
    _confirm(client, 1)

    own = _lines(client, DEALER_1)
    assert own.status_code == 200
    assert own.json()["is_final"] is True
    assert {i["dealer_id"] for i in own.json()["items"]} == {1}
    assert own.json()["total"] == 3
    assert "company_revenue" not in own.text

    other_dealer = _lines(client, DEALER_2).json()
    assert other_dealer["is_final"] is False
    assert {i["dealer_id"] for i in other_dealer["items"]} == {2}

    forbidden = _lines(client, DEALER_1, "&dealer_id=2")
    assert forbidden.status_code == 403
    assert _error_code(forbidden) == "FORBIDDEN"


def test_mixed_lines_filters_order_and_pagination(
    client: TestClient, dataset: Session, clock: FixedClock
) -> None:
    clock.set(CONFIRMABLE)
    _confirm(client, 2)

    all_items = _lines(client).json()["items"]
    assert [i["prescription_id"] for i in all_items] == [4, 1, 2, 3, 5, 6]

    by_dealer = _lines(client, MANAGER, "&dealer_id=2").json()
    assert [i["prescription_id"] for i in by_dealer["items"]] == [4, 5, 6]

    paid = _lines(client, MANAGER, "&status=PAID").json()
    assert [(i["prescription_id"], i["is_final"]) for i in paid["items"]] == [(1, False), (6, True)]
    assert paid["total"] == 2

    page2 = _lines(client, MANAGER, "&page=2&size=4").json()
    assert (page2["page"], page2["size"], page2["total"]) == (2, 4, 6)
    assert [i["prescription_id"] for i in page2["items"]] == [5, 6]

    beyond = _lines(client, MANAGER, "&page=3&size=4").json()
    assert beyond["items"] == []
    assert beyond["total"] == 6


def test_lines_unknown_dealer_is_404_with_confirmations(
    client: TestClient, dataset: Session, clock: FixedClock
) -> None:
    clock.set(CONFIRMABLE)
    _confirm(client, 1)

    response = _lines(client, MANAGER, "&dealer_id=999")

    assert response.status_code == 404
    assert _error_code(response) == "NOT_FOUND"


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

    response = _confirm(client, 1)

    assert response.status_code == 500
    assert _error_code(response) == "INTERNAL_ERROR"
    assert "injected" not in response.text
    assert _snapshot_counts(dataset) == (0, 0, 0)
    row = _rows_by_dealer(_summary(client).json())[1]
    assert row["is_final"] is False
    assert row["can_confirm"] is True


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
        assert _confirm(client, 2).status_code == 500
        assert _snapshot_counts(dataset) == (0, 0, 0)
        assert _confirm(client, 2).status_code == 201
    finally:
        event.remove(engine, "before_cursor_execute", _fail_once)

    assert _snapshot_counts(dataset) == (1, 1, 3)


# --- query count with confirmed dealers (no N+1) ------------------------------------


def test_query_count_with_confirmed_dealers_does_not_grow(
    client: TestClient, app: FastAPI, dataset: Session, clock: FixedClock
) -> None:
    clock.set(CONFIRMABLE)
    _confirm(client, 1)
    engine: Engine = app.state.engine
    statements: list[str] = []

    def _record(*args: Any) -> None:
        statements.append(args[2])

    def _count_for(path: str, headers: dict[str, str]) -> int:
        statements.clear()
        assert client.get(path, headers=headers).status_code == 200
        return len(statements)

    paths = [
        (f"/api/settlements?month={MONTH}", MANAGER),
        (f"/api/settlements?month={MONTH}", DEALER_1),
        (f"/api/settlements/lines?month={MONTH}&size=100", MANAGER),
        (f"/api/settlements/lines?month={MONTH}&size=100", DEALER_1),
    ]
    event.listen(engine, "before_cursor_execute", _record)
    try:
        before = [_count_for(path, headers) for path, headers in paths]
        _confirm(client, 2)
        _confirm(client, 3)
        dataset.add_all(
            _rx(500 + n, 1 + n % 3, 1, date(2026, 11, 2), date(2026, 11, 2), 1, 1_000)
            for n in range(30)
        )
        dataset.commit()
        after = [_count_for(path, headers) for path, headers in paths]
    finally:
        event.remove(engine, "before_cursor_execute", _record)

    assert after == before
    assert max(before) <= 10
