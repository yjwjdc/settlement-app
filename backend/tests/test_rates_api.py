"""Issue #6 (absorbed #7): GET /api/rates and GET /api/pharma-companies.

Spec: docs/specs/settlement.md 6.2, 6.3, 6.8, 8 (/api/rates, /api/pharma-companies), 8.2,
9 (invariant 8), 15 (AC9).

Test-only master data (no prescriptions needed except for the engine cross-check):

- grades: 1 일반, 2 우수 / dealers: 1 딜러일(일반), 2 딜러이(우수), 3 딜러삼(일반)
- pharmas (id, name, company rate): 1 한빛제약 40%, 2 가람제약 30%, 3 누리제약 15%
- products: 1 한빛정 (pharma 1, 10%), 2 한빛시럽 (pharma 1, none),
  3 가람정 (pharma 2, 12.5%), 4 누리정 (pharma 3, none)
- special rates: (가람제약, 우수) 20%, (누리제약, 우수) 7%
- events: e1 한빛제약 all products 2026-10..2026-11 +1%p,
  e2 한빛정 only 2026-11..2026-11 +3%p, e3 가람정 2026-12..2027-01 +5%p,
  e4 누리제약 2026-09..2026-10 +2%p
"""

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
    Event,
    Manager,
    PharmaCompany,
    Prescription,
    Product,
    SpecialRate,
)

MONTH = "2026-11"
MANAGER = {"X-Actor-Type": "MANAGER", "X-Actor-Id": "1"}
DEALER_1 = {"X-Actor-Type": "DEALER", "X-Actor-Id": "1"}
DEALER_2 = {"X-Actor-Type": "DEALER", "X-Actor-Id": "2"}

ITEM_KEYS = {
    "dealer_id",
    "dealer_name",
    "grade_name",
    "pharma_id",
    "pharma_name",
    "product_id",
    "product_name",
    "base_rate",
    "special_rate",
    "event_bonus_rate",
    "applied_rate",
}


@pytest.fixture
def dataset(db_session: Session) -> Session:
    session = db_session
    session.add_all(
        [
            Manager(id=1, name="담당자"),
            DealerGrade(id=1, name="일반"),
            DealerGrade(id=2, name="우수"),
            PharmaCompany(id=1, name="한빛제약", company_rate_bp=4000, min_payout_amount=0),
            PharmaCompany(id=2, name="가람제약", company_rate_bp=3000, min_payout_amount=0),
            PharmaCompany(id=3, name="누리제약", company_rate_bp=1500, min_payout_amount=0),
        ]
    )
    session.flush()
    session.add_all(
        [
            Dealer(id=1, name="딜러일", dealer_type=DealerType.EMPLOYEE, grade_id=1),
            Dealer(id=2, name="딜러이", dealer_type=DealerType.BUSINESS, grade_id=2),
            Dealer(id=3, name="딜러삼", dealer_type=DealerType.EMPLOYEE, grade_id=1),
            Product(id=1, pharma_id=1, name="한빛정", base_rate_bp=1000),
            Product(id=2, pharma_id=1, name="한빛시럽", base_rate_bp=None),
            Product(id=3, pharma_id=2, name="가람정", base_rate_bp=1250),
            Product(id=4, pharma_id=3, name="누리정", base_rate_bp=None),
            SpecialRate(id=1, pharma_id=2, grade_id=2, rate_bp=2000),
            SpecialRate(id=2, pharma_id=3, grade_id=2, rate_bp=700),
        ]
    )
    session.flush()
    session.add_all(
        [
            Event(
                id=1,
                name="e1",
                pharma_id=1,
                product_id=None,
                start_month="2026-10",
                end_month="2026-11",
                bonus_rate_bp=100,
            ),
            Event(
                id=2,
                name="e2",
                pharma_id=1,
                product_id=1,
                start_month="2026-11",
                end_month="2026-11",
                bonus_rate_bp=300,
            ),
            Event(
                id=3,
                name="e3",
                pharma_id=2,
                product_id=3,
                start_month="2026-12",
                end_month="2027-01",
                bonus_rate_bp=500,
            ),
            Event(
                id=4,
                name="e4",
                pharma_id=3,
                product_id=None,
                start_month="2026-09",
                end_month="2026-10",
                bonus_rate_bp=200,
            ),
        ]
    )
    session.commit()
    return session


def _rates(client: TestClient, headers: dict[str, str], query: str = "") -> Any:
    return client.get(f"/api/rates?month={MONTH}{query}", headers=headers)


def _error_code(response: Any) -> str:
    code: str = response.json()["error"]["code"]
    return code


def _key(item: dict[str, Any]) -> tuple[int, int]:
    return item["dealer_id"], item["product_id"]


# --- manager ------------------------------------------------------------------------


def test_manager_gets_every_dealer_product_pair_with_company_rate(
    client: TestClient, dataset: Session
) -> None:
    response = _rates(client, MANAGER)

    assert response.status_code == 200
    body = response.json()
    assert (body["month"], body["page"], body["size"], body["total"]) == (MONTH, 1, 50, 12)
    # Order: dealer id, pharma id, product id.
    assert [(i["dealer_id"], i["pharma_id"], i["product_id"]) for i in body["items"]] == [
        (dealer, pharma, product)
        for dealer in (1, 2, 3)
        for pharma, product in ((1, 1), (1, 2), (2, 3), (3, 4))
    ]
    assert all(set(i) == {*ITEM_KEYS, "company_rate"} for i in body["items"])


def test_manager_item_fields(client: TestClient, dataset: Session) -> None:
    items = {_key(i): i for i in _rates(client, MANAGER).json()["items"]}

    assert items[(1, 1)] == {
        "dealer_id": 1,
        "dealer_name": "딜러일",
        "grade_name": "일반",
        "pharma_id": 1,
        "pharma_name": "한빛제약",
        "product_id": 1,
        "product_name": "한빛정",
        "base_rate": "10.00",
        "special_rate": None,
        # e1 (+1%p, pharma-wide) and e2 (+3%p, product) both apply: only the max is used.
        "event_bonus_rate": "3.00",
        "applied_rate": "13.00",
        "company_rate": "40.00",
    }
    assert items[(2, 3)] == {
        "dealer_id": 2,
        "dealer_name": "딜러이",
        "grade_name": "우수",
        "pharma_id": 2,
        "pharma_name": "가람제약",
        "product_id": 3,
        "product_name": "가람정",
        "base_rate": "12.50",
        "special_rate": "20.00",  # special rate overrides the base rate
        "event_bonus_rate": None,  # e3 starts 2026-12
        "applied_rate": "20.00",
        "company_rate": "30.00",
    }


@pytest.mark.parametrize(
    ("pair", "base", "special", "bonus", "applied"),
    [
        ((1, 2), None, None, "1.00", None),  # no base, no special -> no applied rate
        ((1, 3), "12.50", None, None, "12.50"),  # 일반 has no special for 가람제약
        ((1, 4), None, None, None, None),  # e4 ended 2026-10
        ((2, 1), "10.00", None, "3.00", "13.00"),
        ((2, 4), None, "7.00", None, "7.00"),  # special rate without a base rate
        ((3, 1), "10.00", None, "3.00", "13.00"),
    ],
)
def test_rate_rules(
    client: TestClient,
    dataset: Session,
    pair: tuple[int, int],
    base: str | None,
    special: str | None,
    bonus: str | None,
    applied: str | None,
) -> None:
    item = {_key(i): i for i in _rates(client, MANAGER).json()["items"]}[pair]

    assert (item["base_rate"], item["special_rate"], item["event_bonus_rate"]) == (
        base,
        special,
        bonus,
    )
    assert item["applied_rate"] == applied


@pytest.mark.parametrize(
    ("month", "pair", "bonus", "applied"),
    [
        ("2026-10", (1, 1), "1.00", "11.00"),  # e1 start..end includes 2026-10, e2 not
        ("2026-10", (2, 4), "2.00", "9.00"),  # e4 end month = M
        ("2026-12", (1, 1), None, "10.00"),  # one month after e1/e2 -> none
        ("2026-12", (2, 3), "5.00", "25.00"),  # e3 start month = M, on top of special
        ("2026-12", (1, 3), "5.00", "17.50"),
        ("2027-02", (2, 3), None, "20.00"),  # one month after e3
    ],
)
def test_event_bonus_depends_on_month(
    client: TestClient,
    dataset: Session,
    month: str,
    pair: tuple[int, int],
    bonus: str | None,
    applied: str | None,
) -> None:
    body = client.get(f"/api/rates?month={month}", headers=MANAGER).json()
    item = {_key(i): i for i in body["items"]}[pair]

    assert body["month"] == month
    assert (item["event_bonus_rate"], item["applied_rate"]) == (bonus, applied)


def test_applied_rate_matches_settlement_engine(client: TestClient, dataset: Session) -> None:
    # One approved line per (dealer, product) in 2026-11: the engine's applied rate of
    # every PAID line equals /api/rates' applied rate of the same pair.
    rx_id = 0
    for dealer_id in (1, 2, 3):
        for product_id in (1, 2, 3, 4):
            rx_id += 1
            dataset.add(
                Prescription(
                    id=rx_id,
                    dealer_id=dealer_id,
                    product_id=product_id,
                    hospital_name="병원",
                    prescription_date=date(2026, 11, 2),
                    submitted_date=date(2026, 11, 3),
                    quantity=1,
                    unit_price=10_000,
                    approval_status=ApprovalStatus.APPROVED,
                )
            )
    dataset.commit()

    rates = {_key(i): i["applied_rate"] for i in _rates(client, MANAGER).json()["items"]}
    lines = client.get(f"/api/settlements/lines?month={MONTH}", headers=MANAGER).json()["items"]

    assert len(lines) == 12
    assert {(i["dealer_id"], i["product_id"]): i["applied_rate"] for i in lines} == rates


# --- dealer (AC9) -------------------------------------------------------------------


def test_dealer_gets_only_own_rows_without_company_rate(
    client: TestClient, dataset: Session
) -> None:
    response = _rates(client, DEALER_2)

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 4
    assert {i["dealer_id"] for i in body["items"]} == {2}
    assert all(set(i) == ITEM_KEYS for i in body["items"])
    assert "company_rate" not in response.text
    assert [i["applied_rate"] for i in body["items"]] == ["13.00", None, "20.00", "7.00"]


def test_dealer_may_name_self(client: TestClient, dataset: Session) -> None:
    response = _rates(client, DEALER_1, "&dealer_id=1")

    assert response.status_code == 200
    assert {i["dealer_id"] for i in response.json()["items"]} == {1}


@pytest.mark.parametrize("dealer_id", [2, 3, 999])
def test_dealer_requesting_other_dealer_is_403(
    client: TestClient, dataset: Session, dealer_id: int
) -> None:
    response = _rates(client, DEALER_1, f"&dealer_id={dealer_id}")

    assert response.status_code == 403
    assert _error_code(response) == "FORBIDDEN"


def test_dealer_pharma_filter(client: TestClient, dataset: Session) -> None:
    body = _rates(client, DEALER_1, "&pharma_id=1").json()

    assert [_key(i) for i in body["items"]] == [(1, 1), (1, 2)]


# --- filters and errors -------------------------------------------------------------


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("&pharma_id=1", [(d, p) for d in (1, 2, 3) for p in (1, 2)]),
        ("&dealer_id=2", [(2, p) for p in (1, 2, 3, 4)]),
        ("&dealer_id=3&pharma_id=2", [(3, 3)]),
    ],
)
def test_manager_filters(
    client: TestClient, dataset: Session, query: str, expected: list[tuple[int, int]]
) -> None:
    body = _rates(client, MANAGER, query).json()

    assert [_key(i) for i in body["items"]] == expected
    assert body["total"] == len(expected)


@pytest.mark.parametrize(
    ("headers", "query"),
    [
        (MANAGER, "&pharma_id=999"),
        (MANAGER, "&dealer_id=999"),
        (DEALER_1, "&pharma_id=999"),
    ],
)
def test_unknown_filter_is_404(
    client: TestClient, dataset: Session, headers: dict[str, str], query: str
) -> None:
    response = _rates(client, headers, query)

    assert response.status_code == 404
    assert _error_code(response) == "NOT_FOUND"


@pytest.mark.parametrize(
    "query",
    [
        "",
        "?month=",
        "?month=2026-13",
        "?month=2026-1",
        f"?month={MONTH}&page=0",
        f"?month={MONTH}&size=0",
        f"?month={MONTH}&size=101",
        f"?month={MONTH}&page=x",
        f"?month={MONTH}&pharma_id=x",
    ],
)
def test_invalid_query_is_422(client: TestClient, dataset: Session, query: str) -> None:
    response = client.get(f"/api/rates{query}", headers=MANAGER)

    assert response.status_code == 422
    assert _error_code(response) == "VALIDATION_ERROR"


@pytest.mark.parametrize(
    "headers",
    [{}, {"X-Actor-Type": "DEALER", "X-Actor-Id": "999"}, {"X-Actor-Type": "MANAGER"}],
)
def test_rates_without_valid_actor_is_401(
    client: TestClient, dataset: Session, headers: dict[str, str]
) -> None:
    response = _rates(client, headers)

    assert response.status_code == 401
    assert _error_code(response) == "UNAUTHENTICATED"


def test_pagination(client: TestClient, dataset: Session) -> None:
    full = _rates(client, MANAGER).json()["items"]

    pages = [_rates(client, MANAGER, f"&page={page}&size=5").json() for page in (1, 2, 3, 4)]

    assert [len(p["items"]) for p in pages] == [5, 5, 2, 0]
    assert all(p["total"] == 12 and p["size"] == 5 for p in pages)
    assert [p["page"] for p in pages] == [1, 2, 3, 4]
    assert [i for p in pages for i in p["items"]] == full


def test_max_page_size_is_100(client: TestClient, dataset: Session) -> None:
    body = _rates(client, MANAGER, "&size=100").json()

    assert body["size"] == 100
    assert len(body["items"]) == 12


def test_rates_query_count_does_not_grow_with_rows(
    client: TestClient, app: FastAPI, dataset: Session
) -> None:
    engine: Engine = app.state.engine
    statements: list[str] = []

    def _record(*args: Any) -> None:
        statements.append(args[2])

    event.listen(engine, "before_cursor_execute", _record)
    try:
        small = _rates(client, MANAGER, "&size=1")
        count_small = len(statements)
        statements.clear()
        large = _rates(client, MANAGER, "&size=100")
        count_large = len(statements)
    finally:
        event.remove(engine, "before_cursor_execute", _record)

    assert small.status_code == large.status_code == 200
    assert count_small == count_large
    assert count_large <= 8


# --- GET /api/pharma-companies ------------------------------------------------------


@pytest.mark.parametrize("headers", [MANAGER, DEALER_1])
def test_pharma_companies_sorted_by_name_with_id_and_name_only(
    client: TestClient, dataset: Session, headers: dict[str, str]
) -> None:
    response = client.get("/api/pharma-companies", headers=headers)

    assert response.status_code == 200
    assert response.json() == [
        {"id": 2, "name": "가람제약"},
        {"id": 3, "name": "누리제약"},
        {"id": 1, "name": "한빛제약"},
    ]


@pytest.mark.parametrize(
    "headers", [{}, {"X-Actor-Type": "DEALER", "X-Actor-Id": "999"}, {"X-Actor-Id": "1"}]
)
def test_pharma_companies_without_valid_actor_is_401(
    client: TestClient, dataset: Session, headers: dict[str, str]
) -> None:
    response = client.get("/api/pharma-companies", headers=headers)

    assert response.status_code == 401
    assert _error_code(response) == "UNAUTHENTICATED"


def test_pharma_companies_empty(client: TestClient, db_session: Session) -> None:
    db_session.add(Manager(id=1, name="담당자"))
    db_session.commit()

    response = client.get("/api/pharma-companies", headers=MANAGER)

    assert response.status_code == 200
    assert response.json() == []
