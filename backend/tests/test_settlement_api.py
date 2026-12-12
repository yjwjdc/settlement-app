"""Issue #5: actor dependency, GET /api/actors, /api/settlements, /api/settlements/lines.

Spec: docs/specs/settlement.md 4/4.1, 6.1-6.6, 8 (8.1, 8.2), 9 (invariant 8), 15 (AC9, AC13).

The dataset below is test-only data with hand-computed expected amounts for 2026-11:

- dealer 1 (EMPLOYEE): lines 1 (PAID 10,000), 2 (NO_RATE), 3 (NOT_APPROVED),
  7 (prescribed 2026-11, submitted 2026-12 -> PAID 2,000), 8 (2026-12, excluded)
- dealer 2 (BUSINESS): line 4 (prescribed 2026-10, submitted 2026-11 -> OTHER_MONTH),
  5 (pharma 2 group total 80,000 < minimum 100,000 -> BELOW_MINIMUM, rate 12.50%),
  6 (99,999 x 10% = 9,999.9 -> 9,999 PAID), 9 (2026-09, excluded)
- dealer 3 (EMPLOYEE): no lines -> 0-won row
"""

from collections.abc import Iterator
from datetime import date
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine, event
from sqlalchemy.orm import Session

from app.models import (
    ApprovalStatus,
    Dealer,
    DealerGrade,
    DealerType,
    Manager,
    PharmaCompany,
    Prescription,
    Product,
)

MONTH = "2026-11"
MANAGER = {"X-Actor-Type": "MANAGER", "X-Actor-Id": "1"}
DEALER_1 = {"X-Actor-Type": "DEALER", "X-Actor-Id": "1"}
DEALER_2 = {"X-Actor-Type": "DEALER", "X-Actor-Id": "2"}

APPROVED = ApprovalStatus.APPROVED
PENDING = ApprovalStatus.PENDING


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
            _rx(3, 1, 1, date(2026, 11, 10), date(2026, 11, 10), 1, 1_000, PENDING),
            _rx(4, 2, 1, date(2026, 10, 20), date(2026, 11, 2), 1, 50_000),
            _rx(5, 2, 3, date(2026, 11, 15), date(2026, 11, 15), 1, 80_000),
            _rx(6, 2, 1, date(2026, 11, 20), date(2026, 11, 20), 3, 33_333),
            _rx(7, 1, 1, date(2026, 11, 25), date(2026, 12, 1), 1, 20_000),
            _rx(8, 1, 1, date(2026, 12, 1), date(2026, 12, 1), 1, 30_000),
            _rx(9, 2, 1, date(2026, 9, 5), date(2026, 10, 1), 1, 40_000),
        ]
    )
    session.commit()
    return session


DEALER_1_ROW = {
    "dealer_id": 1,
    "dealer_name": "딜러일",
    "dealer_type": "EMPLOYEE",
    "grade_name": "일반",
    "prescription_total": 125_000,
    "gross_payout": 12_000,
    "income_tax": 0,
    "local_tax": 0,
    "net_payout": 12_000,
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
    "prescription_total": 0,
    "gross_payout": 0,
    "income_tax": 0,
    "local_tax": 0,
    "net_payout": 0,
}


def _error_code(response: Any) -> str:
    code: str = response.json()["error"]["code"]
    return code


# --- actor dependency (401) ---------------------------------------------------------


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"X-Actor-Type": "MANAGER"},
        {"X-Actor-Id": "1"},
        {"X-Actor-Type": "ADMIN", "X-Actor-Id": "1"},
        {"X-Actor-Type": "manager", "X-Actor-Id": "1"},
        {"X-Actor-Type": "", "X-Actor-Id": "1"},
        {"X-Actor-Type": "MANAGER", "X-Actor-Id": "abc"},
        {"X-Actor-Type": "MANAGER", "X-Actor-Id": "1.0"},
        {"X-Actor-Type": "MANAGER", "X-Actor-Id": "-1"},
        {"X-Actor-Type": "MANAGER", "X-Actor-Id": "+1"},
        {"X-Actor-Type": "MANAGER", "X-Actor-Id": " 1"},
        {"X-Actor-Type": "MANAGER", "X-Actor-Id": ""},
        {"X-Actor-Type": "MANAGER", "X-Actor-Id": "99999999999999999999999"},
        {"X-Actor-Type": "MANAGER", "X-Actor-Id": "2"},
        {"X-Actor-Type": "DEALER", "X-Actor-Id": "999"},
        {"X-Actor-Type": "DEALER", "X-Actor-Id": "0"},
    ],
)
@pytest.mark.parametrize("path", [f"/api/settlements?month={MONTH}", "/api/settlements/lines"])
def test_invalid_actor_is_401(
    client: TestClient, dataset: Session, headers: dict[str, str], path: str
) -> None:
    response = client.get(path if "?" in path else f"{path}?month={MONTH}", headers=headers)

    assert response.status_code == 401
    assert _error_code(response) == "UNAUTHENTICATED"
    assert set(response.json()["error"]) == {"code", "message"}


def test_401_takes_precedence_over_invalid_month(client: TestClient, dataset: Session) -> None:
    response = client.get("/api/settlements?month=bad")

    assert response.status_code == 401
    assert _error_code(response) == "UNAUTHENTICATED"


def test_manager_id_is_not_accepted_as_dealer(client: TestClient, db_session: Session) -> None:
    db_session.add(Manager(id=7, name="담당자"))
    db_session.commit()

    response = client.get(
        f"/api/settlements?month={MONTH}", headers={"X-Actor-Type": "DEALER", "X-Actor-Id": "7"}
    )

    assert response.status_code == 401


# --- GET /api/actors ----------------------------------------------------------------


def test_actors_lists_managers_then_dealers_without_headers(
    client: TestClient, dataset: Session
) -> None:
    response = client.get("/api/actors")

    assert response.status_code == 200
    assert response.json() == [
        {"type": "MANAGER", "id": 1, "name": "담당자"},
        {"type": "DEALER", "id": 1, "name": "딜러일"},
        {"type": "DEALER", "id": 2, "name": "딜러이"},
        {"type": "DEALER", "id": 3, "name": "딜러삼"},
    ]


def test_actors_empty_database(client: TestClient, migrated_engine: Engine) -> None:
    response = client.get("/api/actors")

    assert response.status_code == 200
    assert response.json() == []


# --- GET /api/settlements -----------------------------------------------------------


def test_manager_summary_has_every_dealer_and_company_revenue(
    client: TestClient, dataset: Session
) -> None:
    response = client.get(f"/api/settlements?month={MONTH}", headers=MANAGER)

    assert response.status_code == 200
    body = response.json()
    open_row = {"is_final": False, "confirmed_at": None, "can_confirm": False}
    assert body == {
        "month": MONTH,
        "confirmable_at": "2026-12-15T00:00:00+09:00",
        "dealer_count": 3,
        "confirmed_count": 0,
        "rows": [
            {**DEALER_1_ROW, "company_revenue": 50_000, **open_row},
            {**DEALER_2_ROW, "company_revenue": 63_999, **open_row},
            {**DEALER_3_ROW, "company_revenue": 0, **open_row},
        ],
        "totals": {
            "prescription_total": 304_999,
            "gross_payout": 21_999,
            "income_tax": 299,
            "local_tax": 29,
            "net_payout": 21_671,
            "company_revenue": 113_999,
        },
        "confirmed_totals": {
            "prescription_total": 0,
            "gross_payout": 0,
            "income_tax": 0,
            "local_tax": 0,
            "net_payout": 0,
            "company_revenue": 0,
        },
    }


def test_manager_totals_equal_sum_of_rows(client: TestClient, dataset: Session) -> None:
    body = client.get(f"/api/settlements?month={MONTH}", headers=MANAGER).json()

    for key, value in body["totals"].items():
        assert value == sum(row[key] for row in body["rows"])


@pytest.mark.parametrize(("headers", "row"), [(DEALER_1, DEALER_1_ROW), (DEALER_2, DEALER_2_ROW)])
def test_dealer_summary_has_only_own_row_and_no_company_revenue(
    client: TestClient, dataset: Session, headers: dict[str, str], row: dict[str, Any]
) -> None:
    response = client.get(f"/api/settlements?month={MONTH}", headers=headers)

    assert response.status_code == 200
    body = response.json()
    assert body["rows"] == [{**row, "is_final": False, "confirmed_at": None}]
    assert "company_revenue" not in body["rows"][0]
    assert "can_confirm" not in body["rows"][0]
    assert "company_revenue" not in body["totals"]
    assert "company_revenue" not in body["confirmed_totals"]
    assert "company_revenue" not in response.text
    assert body["totals"] == {
        key: row[key]
        for key in ("prescription_total", "gross_payout", "income_tax", "local_tax", "net_payout")
    }
    assert body["confirmed_totals"] == dict.fromkeys(body["totals"], 0)
    assert (body["dealer_count"], body["confirmed_count"]) == (1, 0)
    for removed in ("can_confirm", "is_final", "confirmed_at"):
        assert removed not in body


def test_dealer_without_lines_gets_zero_row(client: TestClient, dataset: Session) -> None:
    response = client.get(
        f"/api/settlements?month={MONTH}", headers={"X-Actor-Type": "DEALER", "X-Actor-Id": "3"}
    )

    assert response.status_code == 200
    assert response.json()["rows"] == [{**DEALER_3_ROW, "is_final": False, "confirmed_at": None}]


@pytest.mark.parametrize(
    ("month", "confirmable_at"),
    [
        ("2026-11", "2026-12-15T00:00:00+09:00"),
        ("2026-12", "2027-01-15T00:00:00+09:00"),
        ("2027-01", "2027-02-15T00:00:00+09:00"),
    ],
)
def test_confirmable_at_is_next_month_15th_kst(
    client: TestClient, dataset: Session, month: str, confirmable_at: str
) -> None:
    body = client.get(f"/api/settlements?month={month}", headers=MANAGER).json()

    assert body["month"] == month
    assert body["confirmable_at"] == confirmable_at


def test_future_month_without_data_returns_zero_rows(client: TestClient, dataset: Session) -> None:
    body = client.get("/api/settlements?month=2030-01", headers=MANAGER).json()

    assert [row["dealer_id"] for row in body["rows"]] == [1, 2, 3]
    assert all(row["gross_payout"] == 0 for row in body["rows"])
    assert body["totals"]["prescription_total"] == 0


@pytest.mark.parametrize(
    "query", ["", "?month=", "?month=2026-13", "?month=2026-1", "?month=202611", "?month=abcd-ef"]
)
def test_summary_invalid_month_is_422(client: TestClient, dataset: Session, query: str) -> None:
    response = client.get(f"/api/settlements{query}", headers=MANAGER)

    assert response.status_code == 422
    assert _error_code(response) == "VALIDATION_ERROR"


# --- GET /api/settlements/lines -----------------------------------------------------


def _lines(client: TestClient, headers: dict[str, str], query: str = "") -> Any:
    return client.get(f"/api/settlements/lines?month={MONTH}{query}", headers=headers)


def test_manager_lines_cover_month_and_late_submissions_in_order(
    client: TestClient, dataset: Session
) -> None:
    response = _lines(client, MANAGER)

    assert response.status_code == 200
    body = response.json()
    assert body["month"] == MONTH
    assert body["is_final"] is False
    assert body["page"] == 1
    assert body["size"] == 50
    assert body["total"] == 7
    # Order: prescription month, dealer, id. Line 4 (prescribed 2026-10) comes first.
    assert [item["prescription_id"] for item in body["items"]] == [4, 1, 2, 3, 7, 5, 6]
    statuses = {item["prescription_id"]: item["status"] for item in body["items"]}
    assert statuses == {
        1: "PAID",
        2: "NO_RATE",
        3: "NOT_APPROVED",
        4: "OTHER_MONTH",
        5: "BELOW_MINIMUM",
        6: "PAID",
        7: "PAID",
    }


def test_line_item_fields_match_spec(client: TestClient, dataset: Session) -> None:
    items = {i["prescription_id"]: i for i in _lines(client, MANAGER).json()["items"]}

    assert items[7] == {
        "prescription_id": 7,
        "dealer_id": 1,
        "dealer_name": "딜러일",
        "pharma_id": 1,
        "pharma_name": "가제약",
        "product_id": 1,
        "product_name": "가정",
        "hospital_name": "병원7",
        "prescription_date": "2026-11-25",
        "submitted_date": "2026-12-01",
        "prescription_month": "2026-11",
        "submitted_month": "2026-12",
        "quantity": 1,
        "unit_price": 20_000,
        "prescription_amount": 20_000,
        "applied_rate": "10.00",
        "payout": 2_000,
        "status": "PAID",
        "is_final": False,
    }
    # AC13: submitted in M, prescribed in another month -> OTHER_MONTH, 0 won, no rate.
    assert items[4]["status"] == "OTHER_MONTH"
    assert items[4]["payout"] == 0
    assert items[4]["applied_rate"] is None
    assert items[4]["prescription_month"] == "2026-10"
    assert items[4]["submitted_month"] == "2026-11"
    assert items[2]["applied_rate"] is None  # NO_RATE
    assert items[3]["applied_rate"] is None  # NOT_APPROVED
    assert items[5]["applied_rate"] == "12.50"  # BELOW_MINIMUM keeps its rate
    assert items[5]["payout"] == 0
    assert items[6]["payout"] == 9_999  # floor(99,999 x 10%)
    assert "company_revenue" not in items[6]


def test_other_month_line_is_excluded_from_summary(client: TestClient, dataset: Session) -> None:
    # Line 4 (50,000, prescribed 2026-10) is listed in 2026-11 but not counted there ...
    nov = client.get(f"/api/settlements?month={MONTH}", headers=DEALER_2).json()
    assert nov["rows"][0]["prescription_total"] == 179_999
    # ... and is counted in its own prescription month 2026-10.
    oct_ = client.get("/api/settlements?month=2026-10", headers=DEALER_2).json()
    assert oct_["rows"][0]["prescription_total"] == 50_000
    assert oct_["rows"][0]["gross_payout"] == 5_000


def test_line_payouts_sum_to_summary_gross(client: TestClient, dataset: Session) -> None:
    summary = client.get(f"/api/settlements?month={MONTH}", headers=MANAGER).json()
    items = _lines(client, MANAGER).json()["items"]

    for row in summary["rows"]:
        assert row["gross_payout"] == sum(
            i["payout"] for i in items if i["dealer_id"] == row["dealer_id"]
        )


def test_manager_dealer_filter(client: TestClient, dataset: Session) -> None:
    body = _lines(client, MANAGER, "&dealer_id=2").json()

    assert body["total"] == 3
    assert [i["prescription_id"] for i in body["items"]] == [4, 5, 6]


def test_manager_dealer_filter_without_lines_is_empty(client: TestClient, dataset: Session) -> None:
    response = _lines(client, MANAGER, "&dealer_id=3")

    assert response.status_code == 200
    assert response.json()["total"] == 0
    assert response.json()["items"] == []


def test_manager_unknown_dealer_is_404(client: TestClient, dataset: Session) -> None:
    response = _lines(client, MANAGER, "&dealer_id=999")

    assert response.status_code == 404
    assert _error_code(response) == "NOT_FOUND"


def test_dealer_lines_default_to_self(client: TestClient, dataset: Session) -> None:
    body = _lines(client, DEALER_1).json()

    assert body["total"] == 4
    assert {i["dealer_id"] for i in body["items"]} == {1}
    assert [i["prescription_id"] for i in body["items"]] == [1, 2, 3, 7]


def test_dealer_lines_with_own_id(client: TestClient, dataset: Session) -> None:
    response = _lines(client, DEALER_1, "&dealer_id=1")

    assert response.status_code == 200
    assert response.json()["total"] == 4


@pytest.mark.parametrize("dealer_id", ["2", "3", "999"])
def test_dealer_requesting_other_dealer_is_403(
    client: TestClient, dataset: Session, dealer_id: str
) -> None:
    response = _lines(client, DEALER_1, f"&dealer_id={dealer_id}")

    assert response.status_code == 403
    assert _error_code(response) == "FORBIDDEN"
    assert "items" not in response.json()


@pytest.mark.parametrize(
    ("status", "ids"),
    [
        ("PAID", [1, 7, 6]),
        ("NO_RATE", [2]),
        ("NOT_APPROVED", [3]),
        ("OTHER_MONTH", [4]),
        ("BELOW_MINIMUM", [5]),
    ],
)
def test_status_filter(client: TestClient, dataset: Session, status: str, ids: list[int]) -> None:
    body = _lines(client, MANAGER, f"&status={status}").json()

    assert body["total"] == len(ids)
    assert [i["prescription_id"] for i in body["items"]] == ids
    assert {i["status"] for i in body["items"]} == {status}


@pytest.mark.parametrize(
    "query",
    [
        "&status=paid",
        "&status=UNKNOWN",
        "&size=0",
        "&size=101",
        "&size=-1",
        "&page=0",
        "&page=abc",
        "&dealer_id=abc",
    ],
)
def test_lines_invalid_parameters_are_422(client: TestClient, dataset: Session, query: str) -> None:
    response = _lines(client, MANAGER, query)

    assert response.status_code == 422
    assert _error_code(response) == "VALIDATION_ERROR"


@pytest.mark.parametrize("query", ["", "?month=2026-00", "?month=2026-11-01"])
def test_lines_invalid_month_is_422(client: TestClient, dataset: Session, query: str) -> None:
    response = client.get(f"/api/settlements/lines{query}", headers=MANAGER)

    assert response.status_code == 422
    assert _error_code(response) == "VALIDATION_ERROR"


def test_pagination_size_and_pages(client: TestClient, dataset: Session) -> None:
    page1 = _lines(client, MANAGER, "&size=3&page=1").json()
    page3 = _lines(client, MANAGER, "&size=3&page=3").json()
    page4 = _lines(client, MANAGER, "&size=3&page=4").json()

    assert (page1["page"], page1["size"], page1["total"]) == (1, 3, 7)
    assert [i["prescription_id"] for i in page1["items"]] == [4, 1, 2]
    assert [i["prescription_id"] for i in page3["items"]] == [6]
    assert page4["items"] == []
    assert page4["total"] == 7


def test_pagination_size_100_boundary(client: TestClient, dataset: Session) -> None:
    dataset.add_all(
        _rx(1000 + n, 3, 1, date(2026, 11, 1), date(2026, 11, 1), 1, 100) for n in range(101)
    )
    dataset.commit()

    first = _lines(client, MANAGER, "&dealer_id=3&size=100").json()
    second = _lines(client, MANAGER, "&dealer_id=3&size=100&page=2").json()

    assert first["total"] == 101
    assert len(first["items"]) == 100
    assert [i["prescription_id"] for i in second["items"]] == [1100]
    default = _lines(client, MANAGER, "&dealer_id=3").json()
    assert default["size"] == 50
    assert len(default["items"]) == 50


# --- seed data matches the calculation engine ---------------------------------------


def test_seed_data_summary_matches_lines(client: TestClient, migrated_engine: Engine) -> None:
    from app.seed import reset_and_seed

    reset_and_seed(migrated_engine)
    for month in ("2026-09", "2026-10", "2026-11", "2026-12"):
        summary = client.get(f"/api/settlements?month={month}", headers=MANAGER).json()
        items = _lines(client, MANAGER, "&size=100").json()["items"] if month == MONTH else None
        assert [row["dealer_id"] for row in summary["rows"]] == [1, 2, 3, 4, 5]
        for key, value in summary["totals"].items():
            assert value == sum(row[key] for row in summary["rows"])
        if items is not None:
            for row in summary["rows"]:
                assert row["gross_payout"] == sum(
                    i["payout"] for i in items if i["dealer_id"] == row["dealer_id"]
                )


# --- query count (no N+1) -----------------------------------------------------------


@pytest.fixture
def query_counter(app: FastAPI, client: TestClient) -> Iterator[list[str]]:
    statements: list[str] = []
    engine: Engine = app.state.engine

    def _count(*args: Any) -> None:
        statements.append(args[2])

    event.listen(engine, "before_cursor_execute", _count)
    try:
        yield statements
    finally:
        event.remove(engine, "before_cursor_execute", _count)


def _count_queries(statements: list[str], call: Any) -> int:
    statements.clear()
    response = call()
    assert response.status_code == 200
    return len(statements)


def test_query_count_does_not_grow_with_data(
    client: TestClient, dataset: Session, query_counter: list[str]
) -> None:
    calls = {
        "manager_summary": lambda: client.get(f"/api/settlements?month={MONTH}", headers=MANAGER),
        "dealer_summary": lambda: client.get(f"/api/settlements?month={MONTH}", headers=DEALER_1),
        "manager_lines": lambda: _lines(client, MANAGER, "&size=100"),
        "dealer_lines": lambda: _lines(client, DEALER_1, "&size=100"),
        "actors": lambda: client.get("/api/actors"),
    }
    before = {name: _count_queries(query_counter, call) for name, call in calls.items()}

    dataset.add_all(
        Dealer(id=100 + n, name=f"추가{n}", dealer_type=DealerType.BUSINESS, grade_id=1)
        for n in range(10)
    )
    dataset.flush()
    dataset.add_all(
        _rx(2000 + n, 100 + n % 10, 1 + n % 3, date(2026, 11, 2), date(2026, 11, 2), 1, 1_000)
        for n in range(60)
    )
    dataset.add_all(
        _rx(3000 + n, 1, 1 + n % 3, date(2026, 11, 3), date(2026, 11, 3), 1, 1_000)
        for n in range(20)
    )
    dataset.commit()

    after = {name: _count_queries(query_counter, call) for name, call in calls.items()}

    assert after == before
    assert max(before.values()) <= 10
