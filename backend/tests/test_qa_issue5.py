"""QA tests for Issue #5 (actor auth, settlement query API): requirement-based gap coverage.

Spec: docs/specs/settlement.md 4.1, 6.0-6.6, 8, 8.1, 8.2, 9, 10, 15 (AC9, AC13).
Complements test_settlement_api.py without repeating it. All data is test-only.
"""

from datetime import date
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.enums import LineStatus
from app.domain.settlement_engine import (
    DealerInput,
    EventInput,
    PharmaInput,
    PrescriptionInput,
    ProductInput,
    SettlementInput,
    SettlementResult,
    SpecialRateInput,
    calculate_settlement,
)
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

MANAGER = {"X-Actor-Type": "MANAGER", "X-Actor-Id": "1"}
DEALER_1 = {"X-Actor-Type": "DEALER", "X-Actor-Id": "1"}
DEALER_2 = {"X-Actor-Type": "DEALER", "X-Actor-Id": "2"}
DEALER_3 = {"X-Actor-Type": "DEALER", "X-Actor-Id": "3"}

VALIDATION_BODY = {"error": {"code": "VALIDATION_ERROR", "message": "요청 값이 올바르지 않습니다."}}


def _rx(
    rx_id: int,
    dealer_id: int,
    product_id: int,
    prescribed: date,
    submitted: date,
    quantity: int = 1,
    unit_price: int = 10_000,
    status: ApprovalStatus = ApprovalStatus.APPROVED,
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
def seeded(db_session: Session) -> Session:
    """Masters with special rate and events; prescriptions straddle Nov, Dec and Jan."""
    s = db_session
    s.add_all(
        [
            Manager(id=1, name="담당자"),
            DealerGrade(id=1, name="일반"),
            DealerGrade(id=2, name="우수"),
            PharmaCompany(id=1, name="가제약", company_rate_bp=4000, min_payout_amount=0),
            PharmaCompany(id=2, name="나제약", company_rate_bp=3000, min_payout_amount=50_000),
        ]
    )
    s.flush()
    s.add_all(
        [
            Dealer(id=1, name="딜러일", dealer_type=DealerType.EMPLOYEE, grade_id=1),
            Dealer(id=2, name="딜러이", dealer_type=DealerType.BUSINESS, grade_id=2),
            Dealer(id=3, name="딜러삼", dealer_type=DealerType.BUSINESS, grade_id=1),
            Product(id=1, pharma_id=1, name="가정", base_rate_bp=1000),
            Product(id=2, pharma_id=2, name="나정", base_rate_bp=1000),
        ]
    )
    s.flush()
    s.add_all(
        [
            SpecialRate(pharma_id=1, grade_id=2, rate_bp=1500),
            Event(
                id=1,
                name="제약전체",
                pharma_id=1,
                product_id=None,
                start_month="2026-11",
                end_month="2027-01",
                bonus_rate_bp=300,
            ),
            Event(
                id=2,
                name="제품",
                pharma_id=2,
                product_id=2,
                start_month="2026-12",
                end_month="2026-12",
                bonus_rate_bp=200,
            ),
        ]
    )
    s.add_all(
        [
            # November lines
            _rx(1, 1, 1, date(2026, 11, 5), date(2026, 11, 5), 3, 12_345),
            _rx(2, 2, 1, date(2026, 11, 6), date(2026, 11, 7), 7, 9_999),
            _rx(3, 2, 2, date(2026, 11, 8), date(2026, 11, 8), 1, 60_000),
            _rx(4, 3, 1, date(2026, 11, 9), date(2026, 11, 9), 2, 4_000, ApprovalStatus.REJECTED),
            # December lines; line 7 is prescribed in Dec and submitted late in January
            _rx(5, 1, 1, date(2026, 12, 2), date(2026, 12, 3), 2, 50_000),
            _rx(6, 2, 2, date(2026, 12, 20), date(2026, 12, 31), 1, 70_000),
            _rx(7, 2, 1, date(2026, 12, 30), date(2027, 1, 4), 1, 30_000),
            # Prescribed in November, submitted in December
            _rx(8, 1, 1, date(2026, 11, 30), date(2026, 12, 15), 1, 20_000),
        ]
    )
    s.commit()
    return s


def _engine_result(session: Session, month: str) -> SettlementResult:
    """Run the engine directly from database rows (independent of the API loader)."""
    return calculate_settlement(
        SettlementInput(
            month=month,
            dealers=tuple(
                DealerInput(id=d.id, dealer_type=d.dealer_type, grade_id=d.grade_id)
                for d in session.scalars(select(Dealer).order_by(Dealer.id))
            ),
            products=tuple(
                ProductInput(id=p.id, pharma_id=p.pharma_id, base_rate_bp=p.base_rate_bp)
                for p in session.scalars(select(Product))
            ),
            pharmas=tuple(
                PharmaInput(
                    id=p.id,
                    company_rate_bp=p.company_rate_bp,
                    min_payout_amount=p.min_payout_amount,
                )
                for p in session.scalars(select(PharmaCompany))
            ),
            special_rates=tuple(
                SpecialRateInput(pharma_id=r.pharma_id, grade_id=r.grade_id, rate_bp=r.rate_bp)
                for r in session.scalars(select(SpecialRate))
            ),
            events=tuple(
                EventInput(
                    id=e.id,
                    pharma_id=e.pharma_id,
                    product_id=e.product_id,
                    start_month=e.start_month,
                    end_month=e.end_month,
                    bonus_rate_bp=e.bonus_rate_bp,
                )
                for e in session.scalars(select(Event))
            ),
            prescriptions=tuple(
                PrescriptionInput(
                    id=p.id,
                    dealer_id=p.dealer_id,
                    product_id=p.product_id,
                    prescription_date=p.prescription_date,
                    submitted_date=p.submitted_date,
                    quantity=p.quantity,
                    unit_price=p.unit_price,
                    approval_status=p.approval_status,
                )
                for p in session.scalars(select(Prescription))
            ),
        )
    )


def _keys(value: Any) -> set[str]:
    """Every dict key at any depth."""
    found: set[str] = set()
    if isinstance(value, dict):
        for key, child in value.items():
            found.add(key)
            found |= _keys(child)
    elif isinstance(value, list):
        for child in value:
            found |= _keys(child)
    return found


# --- /api/actors ---------------------------------------------------------------------


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"X-Actor-Type": "BOGUS", "X-Actor-Id": "zzz"},
        {"X-Actor-Type": "DEALER", "X-Actor-Id": "99"},
    ],
)
def test_actors_needs_no_valid_headers(
    client: TestClient, seeded: Session, headers: dict[str, str]
) -> None:
    response = client.get("/api/actors", headers=headers)

    assert response.status_code == 200
    assert response.json() == [
        {"type": "MANAGER", "id": 1, "name": "담당자"},
        {"type": "DEALER", "id": 1, "name": "딜러일"},
        {"type": "DEALER", "id": 2, "name": "딜러이"},
        {"type": "DEALER", "id": 3, "name": "딜러삼"},
    ]


# --- 401 body ------------------------------------------------------------------------


def test_401_body_is_spec_format_and_does_not_leak(client: TestClient, seeded: Session) -> None:
    response = client.get(
        "/api/settlements?month=2026-11", headers={"X-Actor-Type": "DEALER", "X-Actor-Id": "42"}
    )

    assert response.status_code == 401
    body = response.json()
    assert set(body) == {"error"}
    assert body["error"]["code"] == "UNAUTHENTICATED"
    message = body["error"]["message"]
    assert isinstance(message, str) and message
    for leaked in ("42", "DEALER", "Traceback", "sqlalchemy", "SELECT"):
        assert leaked not in message


# --- 422 validation ------------------------------------------------------------------


@pytest.mark.parametrize(
    "month", ["2026-13", "2026-1", "26-11", "", "2026-00", "2026-11-01", "abc"]
)
@pytest.mark.parametrize("path", ["/api/settlements", "/api/settlements/lines"])
def test_invalid_month_is_422(client: TestClient, seeded: Session, path: str, month: str) -> None:
    response = client.get(path, params={"month": month}, headers=MANAGER)

    assert response.status_code == 422
    assert response.json() == VALIDATION_BODY


@pytest.mark.parametrize("path", ["/api/settlements", "/api/settlements/lines"])
def test_missing_month_is_422(client: TestClient, seeded: Session, path: str) -> None:
    response = client.get(path, headers=MANAGER)

    assert response.status_code == 422
    assert response.json() == VALIDATION_BODY


@pytest.mark.parametrize(
    "params",
    [
        {"status": "BOGUS"},
        {"status": "paid"},
        {"page": "0"},
        {"page": "-1"},
        {"page": "abc"},
        {"page": "1.5"},
        {"size": "0"},
        {"size": "-1"},
        {"size": "101"},
        {"size": "abc"},
        {"dealer_id": "abc"},
    ],
)
def test_invalid_lines_query_is_422(
    client: TestClient, seeded: Session, params: dict[str, str]
) -> None:
    response = client.get(
        "/api/settlements/lines", params={"month": "2026-11", **params}, headers=MANAGER
    )

    assert response.status_code == 422
    assert response.json() == VALIDATION_BODY


def test_size_boundaries_are_accepted(client: TestClient, seeded: Session) -> None:
    for size in (1, 100):
        response = client.get(
            "/api/settlements/lines", params={"month": "2026-11", "size": size}, headers=MANAGER
        )
        assert response.status_code == 200
        assert response.json()["size"] == size


def test_validation_error_does_not_echo_input(client: TestClient, seeded: Session) -> None:
    response = client.get("/api/settlements", params={"month": "secret-xyz"}, headers=MANAGER)

    assert "secret-xyz" not in response.text


# --- actor / authorization -----------------------------------------------------------


def test_dealer_may_pass_own_dealer_id(client: TestClient, seeded: Session) -> None:
    explicit = client.get(
        "/api/settlements/lines", params={"month": "2026-11", "dealer_id": 2}, headers=DEALER_2
    )
    implicit = client.get("/api/settlements/lines", params={"month": "2026-11"}, headers=DEALER_2)

    assert explicit.status_code == 200
    assert explicit.json() == implicit.json()
    assert {i["dealer_id"] for i in explicit.json()["items"]} == {2}


def test_manager_without_dealer_id_sees_all_lines(client: TestClient, seeded: Session) -> None:
    body = client.get("/api/settlements/lines", params={"month": "2026-11"}, headers=MANAGER).json()

    assert {i["dealer_id"] for i in body["items"]} == {1, 2, 3}
    assert [i["prescription_id"] for i in body["items"]] == [1, 8, 2, 3, 4]


def test_dealer_cannot_see_other_dealer_even_with_filters(
    client: TestClient, seeded: Session
) -> None:
    response = client.get(
        "/api/settlements/lines",
        params={"month": "2026-11", "dealer_id": 1, "status": "PAID"},
        headers=DEALER_2,
    )

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "FORBIDDEN"


def test_dealer_403_is_checked_before_month_not_found_data(
    client: TestClient, seeded: Session
) -> None:
    response = client.get(
        "/api/settlements/lines", params={"month": "2030-01", "dealer_id": 3}, headers=DEALER_1
    )

    assert response.status_code == 403


def test_manager_unknown_dealer_is_404(client: TestClient, seeded: Session) -> None:
    response = client.get(
        "/api/settlements/lines", params={"month": "2026-11", "dealer_id": 999}, headers=MANAGER
    )

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"


def test_dealer_response_has_no_company_revenue_at_any_depth(
    client: TestClient, seeded: Session
) -> None:
    for month in ("2026-11", "2026-12", "2027-01", "2030-01"):
        for path in ("/api/settlements", "/api/settlements/lines"):
            for headers in (DEALER_1, DEALER_2, DEALER_3):
                response = client.get(path, params={"month": month}, headers=headers)
                assert response.status_code == 200
                assert "company_revenue" not in _keys(response.json())
                assert "company_revenue" not in response.text


def test_manager_summary_has_company_revenue_in_rows_and_totals(
    client: TestClient, seeded: Session
) -> None:
    body = client.get("/api/settlements", params={"month": "2026-11"}, headers=MANAGER).json()

    assert "company_revenue" in body["totals"]
    assert all("company_revenue" in row for row in body["rows"])


def test_dealer_summary_has_only_own_row_and_totals_match(
    client: TestClient, seeded: Session
) -> None:
    body = client.get("/api/settlements", params={"month": "2026-11"}, headers=DEALER_2).json()

    assert [r["dealer_id"] for r in body["rows"]] == [2]
    row = body["rows"][0]
    for field in ("prescription_total", "gross_payout", "income_tax", "local_tax", "net_payout"):
        assert body["totals"][field] == row[field]


# --- amounts equal the engine (events, special rates) ---------------------------------


@pytest.mark.parametrize("month", ["2026-10", "2026-11", "2026-12", "2027-01"])
def test_manager_summary_matches_engine(client: TestClient, seeded: Session, month: str) -> None:
    expected = _engine_result(seeded, month)

    body = client.get("/api/settlements", params={"month": month}, headers=MANAGER).json()

    assert [r["dealer_id"] for r in body["rows"]] == [d.dealer_id for d in expected.dealers]
    for row, want in zip(body["rows"], expected.dealers, strict=True):
        assert row["prescription_total"] == want.prescription_total
        assert row["gross_payout"] == want.gross_payout
        assert row["income_tax"] == want.income_tax
        assert row["local_tax"] == want.local_tax
        assert row["net_payout"] == want.net_payout
        assert row["company_revenue"] == want.company_revenue
    totals = expected.totals
    assert body["totals"] == {
        "prescription_total": totals.prescription_total,
        "gross_payout": totals.gross_payout,
        "income_tax": totals.income_tax,
        "local_tax": totals.local_tax,
        "net_payout": totals.net_payout,
        "company_revenue": totals.company_revenue,
    }
    for field in ("gross_payout", "net_payout", "company_revenue"):
        assert body["totals"][field] == sum(r[field] for r in body["rows"])


@pytest.mark.parametrize("month", ["2026-11", "2026-12", "2027-01"])
def test_lines_match_engine_and_dealer_view_equals_manager_filter(
    client: TestClient, seeded: Session, month: str
) -> None:
    expected = _engine_result(seeded, month)
    body = client.get(
        "/api/settlements/lines", params={"month": month, "size": 100}, headers=MANAGER
    ).json()

    assert body["total"] == len(expected.lines)
    assert [i["prescription_id"] for i in body["items"]] == [
        line.prescription_id for line in expected.lines
    ]
    for item, want in zip(body["items"], expected.lines, strict=True):
        assert item["payout"] == want.payout
        assert item["prescription_amount"] == want.prescription_amount
        assert item["status"] == want.status.value
        if want.applied_rate_bp is None:
            assert item["applied_rate"] is None
        else:
            assert item["applied_rate"] == f"{want.applied_rate_bp / 100:.2f}"
    for dealer_id, headers in ((1, DEALER_1), (2, DEALER_2), (3, DEALER_3)):
        own = client.get(
            "/api/settlements/lines", params={"month": month, "size": 100}, headers=headers
        ).json()
        filtered = client.get(
            "/api/settlements/lines",
            params={"month": month, "size": 100, "dealer_id": dealer_id},
            headers=MANAGER,
        ).json()
        assert own == filtered


def test_event_bonus_is_applied_to_known_amounts(client: TestClient, seeded: Session) -> None:
    """Hand check (Dec): dealer 1 line 5 = 100,000 x (10% + 3% event) = 13,000."""
    body = client.get(
        "/api/settlements/lines", params={"month": "2026-12", "dealer_id": 1}, headers=MANAGER
    ).json()

    line5 = next(i for i in body["items"] if i["prescription_id"] == 5)
    assert line5["applied_rate"] == "13.00"
    assert line5["payout"] == 13_000


# --- month boundary: December -> January ----------------------------------------------


def test_december_summary_confirmable_at_is_january_15_kst(
    client: TestClient, seeded: Session
) -> None:
    body = client.get("/api/settlements", params={"month": "2026-12"}, headers=MANAGER).json()

    assert body["confirmable_at"] == "2027-01-15T00:00:00+09:00"
    assert body["confirmed_count"] == 0
    assert body["dealer_count"] == len(body["rows"]) > 0
    for row in body["rows"]:
        assert row["is_final"] is False
        assert row["confirmed_at"] is None
        assert row["can_confirm"] is False


def test_late_submission_in_january_is_other_month_with_zero_payout(
    client: TestClient, seeded: Session
) -> None:
    jan = client.get(
        "/api/settlements/lines", params={"month": "2027-01", "dealer_id": 2}, headers=MANAGER
    ).json()
    dec = client.get(
        "/api/settlements/lines", params={"month": "2026-12", "dealer_id": 2}, headers=MANAGER
    ).json()

    assert [i["prescription_id"] for i in jan["items"]] == [7]
    item = jan["items"][0]
    assert item["status"] == LineStatus.OTHER_MONTH.value
    assert item["payout"] == 0
    assert item["prescription_month"] == "2026-12"
    assert item["submitted_month"] == "2027-01"
    assert item["prescription_date"] == "2026-12-30"
    assert item["submitted_date"] == "2027-01-04"
    # The same line counts in its prescription month December.
    assert 7 in [i["prescription_id"] for i in dec["items"]]
    summary = client.get("/api/settlements", params={"month": "2027-01"}, headers=MANAGER).json()
    assert all(row["gross_payout"] == 0 for row in summary["rows"])


def test_lines_sorted_by_prescription_month_then_dealer_then_id(
    client: TestClient, seeded: Session
) -> None:
    body = client.get(
        "/api/settlements/lines", params={"month": "2026-12", "size": 100}, headers=MANAGER
    ).json()

    keys = [(i["prescription_month"], i["dealer_id"], i["prescription_id"]) for i in body["items"]]
    assert keys == sorted(keys)
    # Late-submitted Nov lines (id 8) are not part of December's prescription-month set
    # unless submitted in December; here line 8 is submitted in Dec so it appears first.
    assert keys[0][0] == "2026-11"


def test_status_filter_total_and_pagination_consistent(client: TestClient, seeded: Session) -> None:
    pages = []
    for page in (1, 2, 3):
        pages.append(
            client.get(
                "/api/settlements/lines",
                params={"month": "2026-12", "size": 2, "page": page},
                headers=MANAGER,
            ).json()
        )
    total = pages[0]["total"]
    ids = [i["prescription_id"] for p in pages for i in p["items"]]

    assert len(ids) == len(set(ids)) == total
    assert all(len(p["items"]) <= 2 for p in pages)
    assert all(p["total"] == total for p in pages)

    paid = client.get(
        "/api/settlements/lines",
        params={"month": "2026-12", "status": "PAID", "size": 100},
        headers=MANAGER,
    ).json()
    assert paid["total"] == len(paid["items"])
    assert {i["status"] for i in paid["items"]} == {"PAID"}


# --- empty month ---------------------------------------------------------------------


def test_month_without_prescriptions_manager_gets_zero_rows(
    client: TestClient, seeded: Session
) -> None:
    body = client.get("/api/settlements", params={"month": "2030-05"}, headers=MANAGER).json()

    assert [r["dealer_id"] for r in body["rows"]] == [1, 2, 3]
    for row in body["rows"]:
        for field in (
            "prescription_total",
            "gross_payout",
            "income_tax",
            "local_tax",
            "net_payout",
            "company_revenue",
        ):
            assert row[field] == 0
    assert all(v == 0 for k, v in body["totals"].items())


def test_month_without_prescriptions_dealer_gets_one_zero_row(
    client: TestClient, seeded: Session
) -> None:
    body = client.get("/api/settlements", params={"month": "2030-05"}, headers=DEALER_3).json()

    assert [r["dealer_id"] for r in body["rows"]] == [3]
    assert body["rows"][0]["net_payout"] == 0
    assert all(v == 0 for v in body["totals"].values())
    lines = client.get(
        "/api/settlements/lines", params={"month": "2030-05"}, headers=DEALER_3
    ).json()
    assert lines["items"] == []
    assert lines["total"] == 0


# --- scope: no out-of-scope endpoints --------------------------------------------------


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("post", "/api/settlements/confirm"),
        # The month-level confirm endpoint was removed by spec change 3 (Issue #18);
        # per-dealer confirm, /api/rates and /api/pharma-companies are covered by
        # test_settlement_confirm.py and test_rates_api.py.
        ("post", "/api/settlements/2026-11/confirm"),
    ],
)
def test_out_of_scope_endpoints_are_not_exposed(
    client: TestClient, seeded: Session, method: str, path: str
) -> None:
    response = getattr(client, method)(path, headers=MANAGER)

    assert response.status_code in (404, 405)
    assert response.json()["error"]["code"] in ("NOT_FOUND", "METHOD_NOT_ALLOWED")


def test_settlement_endpoints_reject_writes(client: TestClient, seeded: Session) -> None:
    for path in ("/api/settlements", "/api/settlements/lines", "/api/actors"):
        response = client.post(path, params={"month": "2026-11"}, headers=MANAGER)
        assert response.status_code == 405
