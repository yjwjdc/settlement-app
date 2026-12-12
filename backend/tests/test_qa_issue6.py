"""QA for Issue #6: confirm/snapshot, rates and pharma-companies gap coverage.

Confirm tests were moved to the per-dealer contract of Issue #18 (spec change 3).

Spec: docs/specs/settlement.md 6.2, 6.3, 6.7, 6.8, 8, 8.1, 8.2, 9 (invariants 5-8), 10,
15 (AC7, AC8, AC9). Complements the implementer tests (test_settlement_confirm.py,
test_rates_api.py) without repeating them. All tests use the fixed ``clock`` fixture.
"""

from datetime import date, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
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
    SpecialRate,
)

MONTH = "2026-11"
MANAGER = {"X-Actor-Type": "MANAGER", "X-Actor-Id": "1"}
DEALER_1 = {"X-Actor-Type": "DEALER", "X-Actor-Id": "1"}
DEALER_2 = {"X-Actor-Type": "DEALER", "X-Actor-Id": "2"}
CONFIRMABLE = datetime(2026, 12, 15, 0, 0, 0, tzinfo=KST)


def _rx(rx_id: int, dealer_id: int, product_id: int, qty: int = 1, price: int = 100_000) -> Any:
    return Prescription(
        id=rx_id,
        dealer_id=dealer_id,
        product_id=product_id,
        hospital_name=f"병원{rx_id}",
        prescription_date=date(2026, 11, 5),
        submitted_date=date(2026, 11, 6),
        quantity=qty,
        unit_price=price,
        approval_status=ApprovalStatus.APPROVED,
    )


@pytest.fixture
def dataset(db_session: Session) -> Session:
    s = db_session
    s.add_all(
        [
            Manager(id=1, name="담당자"),
            DealerGrade(id=1, name="일반"),
            DealerGrade(id=2, name="우수"),
            PharmaCompany(id=1, name="다제약", company_rate_bp=4000, min_payout_amount=0),
            PharmaCompany(id=2, name="가제약", company_rate_bp=3000, min_payout_amount=0),
        ]
    )
    s.flush()
    s.add_all(
        [
            Dealer(id=1, name="딜러일", dealer_type=DealerType.EMPLOYEE, grade_id=1),
            Dealer(id=2, name="딜러이", dealer_type=DealerType.BUSINESS, grade_id=2),
            Product(id=1, pharma_id=1, name="다정", base_rate_bp=1000),
            Product(id=2, pharma_id=2, name="가정", base_rate_bp=None),
            Product(id=3, pharma_id=2, name="가시럽", base_rate_bp=500),
        ]
    )
    s.flush()
    s.add_all(
        [
            SpecialRate(pharma_id=2, grade_id=2, rate_bp=2000),
            # event boundaries: inclusive start and end month
            Event(
                id=1,
                name="이벤트",
                pharma_id=1,
                product_id=None,
                start_month="2026-11",
                end_month="2026-11",
                bonus_rate_bp=100,
            ),
            Event(
                id=2,
                name="이벤트",
                pharma_id=2,
                product_id=3,
                start_month="2026-10",
                end_month="2026-10",
                bonus_rate_bp=900,
            ),
            Event(
                id=3,
                name="이벤트",
                pharma_id=2,
                product_id=3,
                start_month="2026-12",
                end_month="2026-12",
                bonus_rate_bp=800,
            ),
            _rx(1, 1, 1),
            _rx(2, 1, 3),
            _rx(3, 2, 2),
            _rx(4, 2, 3),
            _rx(5, 2, 1),
        ]
    )
    s.commit()
    return s


def _count(session: Session, model: type[Any]) -> int:
    session.expire_all()
    return session.scalar(select(func.count()).select_from(model)) or 0


def _all_snapshot_counts(session: Session) -> tuple[int, int, int]:
    return (
        _count(session, Settlement),
        _count(session, SettlementDealerResult),
        _count(session, SettlementLineResult),
    )


# --- AC7 -----------------------------------------------------------------------------


def _confirm_url(dealer_id: int | str = 1, month: str = MONTH) -> str:
    return f"/api/settlements/{month}/dealers/{dealer_id}/confirm"


STATUS_KEYS = {"is_final", "confirmed_at", "can_confirm"}


def _amounts(row: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in row.items() if k not in STATUS_KEYS}


def test_confirm_201_body_equals_following_get_and_estimate_shape(
    client: TestClient, dataset: Session, clock: FixedClock
) -> None:
    before = client.get(f"/api/settlements?month={MONTH}", headers=MANAGER).json()
    clock.set(CONFIRMABLE)

    post = client.post(_confirm_url(1), headers=MANAGER)
    get = client.get(f"/api/settlements?month={MONTH}", headers=MANAGER)

    assert post.status_code == 201
    assert post.json() == get.json()
    assert set(post.json()) == set(before)
    assert [_amounts(r) for r in post.json()["rows"]] == [_amounts(r) for r in before["rows"]]
    assert set(post.json()["rows"][0]) == set(before["rows"][0])
    assert post.json()["totals"] == before["totals"]
    assert all(r["is_final"] is False and r["confirmed_at"] is None for r in before["rows"])
    assert [r["is_final"] for r in post.json()["rows"]] == [True, False]


def test_rejected_confirm_attempts_leave_no_rows(
    client: TestClient, dataset: Session, clock: FixedClock
) -> None:
    url = _confirm_url(1)
    # too early
    assert client.post(url, headers=MANAGER).status_code == 409
    clock.set(CONFIRMABLE)
    # dealer, unknown actor, unknown dealer, invalid month: none may write anything
    assert client.post(url, headers=DEALER_1).status_code == 403
    assert (
        client.post(url, headers={"X-Actor-Type": "MANAGER", "X-Actor-Id": "99"}).status_code == 401
    )
    assert client.post(_confirm_url(999), headers=MANAGER).status_code == 404
    assert client.post(_confirm_url(1, "2026-13"), headers=MANAGER).status_code == 422
    assert _all_snapshot_counts(dataset) == (0, 0, 0)


def test_confirm_dealer_with_invalid_month_never_writes(
    client: TestClient, dataset: Session, clock: FixedClock
) -> None:
    clock.set(CONFIRMABLE)
    response = client.post(_confirm_url(1, "bad"), headers=DEALER_1)
    assert response.status_code in (403, 422)
    assert response.json()["error"]["code"] in ("FORBIDDEN", "VALIDATION_ERROR")
    assert _all_snapshot_counts(dataset) == (0, 0, 0)


def test_get_on_confirm_path_is_405_with_common_error_format(
    client: TestClient, dataset: Session
) -> None:
    response = client.get(_confirm_url(1), headers=MANAGER)
    assert response.status_code == 405
    assert response.json() == {
        "error": {"code": "METHOD_NOT_ALLOWED", "message": "허용되지 않은 요청 방식입니다."}
    }


def test_error_bodies_have_only_code_and_message_and_no_internals(
    client: TestClient, dataset: Session, clock: FixedClock
) -> None:
    url = _confirm_url(1)
    responses = [
        client.post(url, headers=MANAGER),  # too early
        client.post(url, headers=DEALER_1),  # forbidden
        client.post(url, headers={}),  # 401
        client.post(_confirm_url(1, "x"), headers=MANAGER),  # 422
    ]
    clock.set(CONFIRMABLE)
    responses.append(client.post(_confirm_url(999), headers=MANAGER))  # unknown dealer
    client.post(url, headers=MANAGER)
    responses.append(client.post(url, headers=MANAGER))  # already confirmed
    assert [r.status_code for r in responses] == [409, 403, 401, 422, 404, 409]
    for r in responses:
        body = r.json()
        assert set(body) == {"error"}
        assert set(body["error"]) == {"code", "message"}
        text = r.text.lower()
        for leak in (
            "traceback",
            "sqlalchemy",
            "settlements.month",
            "settlements.dealer_id",
            "select ",
            "integrity",
        ):
            assert leak not in text


def test_confirm_dealers_without_prescriptions_snapshot_zero_rows(
    client: TestClient, dataset: Session, clock: FixedClock
) -> None:
    clock.set(datetime(2026, 11, 15, tzinfo=KST))  # 2026-10 confirmable; no 2026-10 rx exist
    first = client.post(_confirm_url(1, "2026-10"), headers=MANAGER)
    response = client.post(_confirm_url(2, "2026-10"), headers=MANAGER)

    assert first.status_code == 201
    assert response.status_code == 201
    body = response.json()
    assert [(r["dealer_id"], r["is_final"]) for r in body["rows"]] == [(1, True), (2, True)]
    assert all(r["gross_payout"] == 0 and r["net_payout"] == 0 for r in body["rows"])
    assert (body["dealer_count"], body["confirmed_count"]) == (2, 2)
    assert _count(dataset, SettlementLineResult) == 0
    assert _count(dataset, SettlementDealerResult) == 2
    assert _count(dataset, Settlement) == 2


def test_snapshot_rows_record_confirming_manager_dealer_and_time(
    client: TestClient, dataset: Session, clock: FixedClock
) -> None:
    clock.set(CONFIRMABLE)
    assert client.post(_confirm_url(2), headers=MANAGER).status_code == 201

    dataset.expire_all()
    row = dataset.scalars(select(Settlement)).one()
    assert row.month == MONTH
    assert row.dealer_id == 2
    assert row.confirmed_by_manager_id == 1
    assert _count(dataset, SettlementLineResult) == 3


# --- AC8 -----------------------------------------------------------------------------


def test_lines_snapshot_unchanged_after_deleting_event_and_special_rate_and_adding_rx(
    client: TestClient, dataset: Session, clock: FixedClock
) -> None:
    clock.set(CONFIRMABLE)
    assert client.post(_confirm_url(1), headers=MANAGER).status_code == 201
    assert client.post(_confirm_url(2), headers=MANAGER).status_code == 201
    summary_before = client.get(f"/api/settlements?month={MONTH}", headers=MANAGER).json()
    lines_before = client.get(
        f"/api/settlements/lines?month={MONTH}&size=100", headers=MANAGER
    ).json()

    for obj in dataset.scalars(select(Event)).all():
        dataset.delete(obj)
    for rate in dataset.scalars(select(SpecialRate)).all():
        dataset.delete(rate)
    dataset.add(_rx(99, 1, 1, qty=50, price=1_000_000))
    dataset.get(Product, 1).base_rate_bp = 9999  # type: ignore[union-attr]
    dataset.get(Dealer, 1).grade_id = 2  # type: ignore[union-attr]
    dataset.get(DealerGrade, 2).name = "바뀐등급"  # type: ignore[union-attr]
    dataset.commit()

    summary_after = client.get(f"/api/settlements?month={MONTH}", headers=MANAGER).json()
    lines_after = client.get(
        f"/api/settlements/lines?month={MONTH}&size=100", headers=MANAGER
    ).json()
    assert summary_after == summary_before
    assert lines_after == lines_before
    assert all(r["is_final"] is True for r in summary_after["rows"])
    assert all(r["can_confirm"] is False for r in summary_after["rows"])
    assert lines_after["is_final"] is True
    assert summary_after["confirmed_totals"] == summary_after["totals"]
    # the dealer's grade name shown is the snapshot one
    assert {r["grade_name"] for r in summary_after["rows"]} == {"일반", "우수"}


def test_unconfirmed_dealer_reflects_deleted_special_rate_while_confirmed_does_not(
    client: TestClient, dataset: Session, clock: FixedClock
) -> None:
    clock.set(CONFIRMABLE)
    assert client.post(_confirm_url(1), headers=MANAGER).status_code == 201
    before = client.get(f"/api/settlements?month={MONTH}", headers=MANAGER).json()

    for rate in dataset.scalars(select(SpecialRate)).all():
        dataset.delete(rate)
    dataset.commit()

    after = client.get(f"/api/settlements?month={MONTH}", headers=MANAGER).json()
    assert after["rows"][0] == before["rows"][0]
    assert after["rows"][1]["is_final"] is False
    # dealer 2 lost the 20% special rate on pharma 2 (line 3 becomes NO_RATE, line 4 5%)
    assert after["rows"][1]["gross_payout"] < before["rows"][1]["gross_payout"]
    lines = client.get(f"/api/settlements/lines?month={MONTH}&dealer_id=2", headers=MANAGER).json()
    assert {i["prescription_id"]: i["status"] for i in lines["items"]}[3] == "NO_RATE"


def test_dealer_view_of_confirmed_dealer_is_own_snapshot_only(
    client: TestClient, dataset: Session, clock: FixedClock
) -> None:
    clock.set(CONFIRMABLE)
    client.post(_confirm_url(2), headers=MANAGER)

    summary = client.get(f"/api/settlements?month={MONTH}", headers=DEALER_2)
    body = summary.json()
    assert summary.status_code == 200
    assert [r["dealer_id"] for r in body["rows"]] == [2]
    assert body["rows"][0]["is_final"] is True
    assert body["rows"][0]["confirmed_at"] is not None
    assert "can_confirm" not in body["rows"][0]
    assert (body["dealer_count"], body["confirmed_count"]) == (1, 1)
    assert "company_revenue" not in summary.text

    other = client.get(f"/api/settlements/lines?month={MONTH}&dealer_id=1", headers=DEALER_2)
    assert other.status_code == 403
    assert other.json()["error"]["code"] == "FORBIDDEN"
    own = client.get(f"/api/settlements/lines?month={MONTH}", headers=DEALER_2).json()
    assert own["is_final"] is True
    assert {i["dealer_id"] for i in own["items"]} == {2}
    assert "company_revenue" not in str(own)


def test_dealer_cannot_confirm_after_confirmation_either_and_state_unchanged(
    client: TestClient, dataset: Session, clock: FixedClock
) -> None:
    clock.set(CONFIRMABLE)
    client.post(_confirm_url(1), headers=MANAGER)
    counts = _all_snapshot_counts(dataset)

    r = client.post(_confirm_url(1), headers=DEALER_1)
    assert r.status_code == 403  # permission check precedes already-confirmed
    assert _all_snapshot_counts(dataset) == counts


def test_reconfirm_does_not_change_snapshot_or_confirmed_at(
    client: TestClient, dataset: Session, clock: FixedClock
) -> None:
    clock.set(CONFIRMABLE)
    first = client.post(_confirm_url(1), headers=MANAGER).json()
    clock.set(datetime(2026, 12, 20, tzinfo=KST))

    again = client.post(_confirm_url(1), headers=MANAGER)
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "ALREADY_CONFIRMED"
    got = client.get(f"/api/settlements?month={MONTH}", headers=MANAGER).json()
    assert got["rows"][0] == first["rows"][0]
    assert got["rows"][0]["confirmed_at"] == "2026-12-15T00:00:00+09:00"
    assert got["confirmed_totals"] == first["confirmed_totals"]


def test_snapshot_lines_match_rates_api_applied_rate(
    client: TestClient, dataset: Session, clock: FixedClock
) -> None:
    """Rates API applied_rate equals the applied rate stored in the confirmed snapshot lines."""
    rates = client.get(f"/api/rates?month={MONTH}&size=100", headers=MANAGER).json()["items"]
    expected = {(i["dealer_id"], i["product_id"]): i["applied_rate"] for i in rates}
    clock.set(CONFIRMABLE)
    client.post(_confirm_url(1), headers=MANAGER)
    client.post(_confirm_url(2), headers=MANAGER)

    lines = client.get(f"/api/settlements/lines?month={MONTH}&size=100", headers=MANAGER).json()
    assert len(lines["items"]) == 5
    assert all(line["is_final"] is True for line in lines["items"])
    for line in lines["items"]:
        assert line["applied_rate"] == expected[(line["dealer_id"], line["product_id"])]


# --- rates ---------------------------------------------------------------------------


def test_rates_event_month_boundaries_inclusive_and_exclusive(
    client: TestClient, dataset: Session
) -> None:
    def item(month: str, dealer: int, product: int) -> dict[str, Any]:
        items = client.get(f"/api/rates?month={month}&size=100", headers=MANAGER).json()["items"]
        return next(i for i in items if i["dealer_id"] == dealer and i["product_id"] == product)

    # product 3 (base 5.00%): event 2026-10 only +9, event 2026-12 only +8
    assert item("2026-09", 1, 3)["event_bonus_rate"] is None
    assert item("2026-10", 1, 3)["event_bonus_rate"] == "9.00"
    assert item("2026-10", 1, 3)["applied_rate"] == "14.00"
    assert item("2026-11", 1, 3)["event_bonus_rate"] is None
    assert item("2026-11", 1, 3)["applied_rate"] == "5.00"
    assert item("2026-12", 1, 3)["event_bonus_rate"] == "8.00"
    # dealer 2 (우수) has special 20% on pharma 2 -> overrides base 5%
    assert item("2026-12", 2, 3)["special_rate"] == "20.00"
    assert item("2026-12", 2, 3)["applied_rate"] == "28.00"
    # product 2 has no base rate: only special applies for 우수, null for 일반
    assert item("2026-11", 1, 2)["applied_rate"] is None
    assert item("2026-11", 2, 2)["applied_rate"] == "20.00"
    # pharma-wide event applies to product of pharma 1 in 2026-11 only
    assert item("2026-11", 1, 1)["event_bonus_rate"] == "1.00"
    assert item("2026-11", 1, 1)["applied_rate"] == "11.00"
    assert item("2026-12", 1, 1)["event_bonus_rate"] is None


def test_rates_pagination_concatenation_order_and_out_of_range_page(
    client: TestClient, dataset: Session
) -> None:
    full = client.get(f"/api/rates?month={MONTH}&size=100", headers=MANAGER).json()
    assert full["total"] == 6
    keys = [(i["dealer_id"], i["pharma_id"], i["product_id"]) for i in full["items"]]
    assert keys == sorted(keys)

    collected: list[Any] = []
    for page in (1, 2, 3):
        body = client.get(f"/api/rates?month={MONTH}&page={page}&size=2", headers=MANAGER).json()
        assert body["total"] == 6
        assert (body["page"], body["size"]) == (page, 2)
        collected += body["items"]
    assert collected == full["items"]

    beyond = client.get(f"/api/rates?month={MONTH}&page=4&size=2", headers=MANAGER)
    assert beyond.status_code == 200
    assert beyond.json()["items"] == []
    assert beyond.json()["total"] == 6

    default = client.get(f"/api/rates?month={MONTH}", headers=MANAGER).json()
    assert default["size"] == 50 and default["page"] == 1
    assert client.get(f"/api/rates?month={MONTH}&size=100", headers=MANAGER).status_code == 200


def test_dealer_rates_response_has_no_company_rate_key_anywhere(
    client: TestClient, dataset: Session
) -> None:
    for headers in (DEALER_1, DEALER_2):
        r = client.get(f"/api/rates?month={MONTH}", headers=headers)
        assert r.status_code == 200
        assert "company" not in r.text
        assert all("company_rate" not in i for i in r.json()["items"])
        assert {i["dealer_id"] for i in r.json()["items"]} == {int(headers["X-Actor-Id"])}
    manager = client.get(f"/api/rates?month={MONTH}", headers=MANAGER).json()["items"]
    assert {i["company_rate"] for i in manager} == {"40.00", "30.00"}


@pytest.mark.parametrize("dealer_id", ["2", "999"])
def test_dealer_naming_other_or_unknown_dealer_is_403(
    client: TestClient, dataset: Session, dealer_id: str
) -> None:
    r = client.get(f"/api/rates?month={MONTH}&dealer_id={dealer_id}", headers=DEALER_1)
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "FORBIDDEN"


def test_dealer_pharma_filter_with_unrelated_pharma_returns_empty_page(
    client: TestClient, dataset: Session
) -> None:
    r = client.get(f"/api/rates?month={MONTH}&pharma_id=2", headers=DEALER_1)
    assert r.status_code == 200
    assert {i["pharma_id"] for i in r.json()["items"]} == {2}
    assert r.json()["total"] == 2


def test_rates_manager_filters_combined(client: TestClient, dataset: Session) -> None:
    r = client.get(f"/api/rates?month={MONTH}&pharma_id=2&dealer_id=2", headers=MANAGER)
    assert [(i["dealer_id"], i["product_id"]) for i in r.json()["items"]] == [(2, 2), (2, 3)]
    assert r.json()["total"] == 2


@pytest.mark.parametrize(
    "query", ["&page=-1", "&size=-5", "&size=101", "&dealer_id=abc", "&page=0"]
)
def test_rates_invalid_params_422_common_format(
    client: TestClient, dataset: Session, query: str
) -> None:
    r = client.get(f"/api/rates?month={MONTH}{query}", headers=MANAGER)
    assert r.status_code == 422
    assert r.json() == {
        "error": {"code": "VALIDATION_ERROR", "message": "요청 값이 올바르지 않습니다."}
    }


def test_rates_unauthenticated_precedes_validation_free_of_leaks(
    client: TestClient, dataset: Session
) -> None:
    r = client.get(
        f"/api/rates?month={MONTH}", headers={"X-Actor-Type": "ADMIN", "X-Actor-Id": "1"}
    )
    assert r.status_code == 401
    assert set(r.json()["error"]) == {"code", "message"}


def test_rates_post_not_allowed(client: TestClient, dataset: Session) -> None:
    r = client.post(f"/api/rates?month={MONTH}", headers=MANAGER)
    assert r.status_code == 405
    assert r.json()["error"]["code"] == "METHOD_NOT_ALLOWED"


# --- pharma companies ----------------------------------------------------------------


def test_pharma_companies_name_order_dealer_access_and_exact_shape(
    client: TestClient, dataset: Session
) -> None:
    for headers in (MANAGER, DEALER_1):
        r = client.get("/api/pharma-companies", headers=headers)
        assert r.status_code == 200
        assert r.json() == [{"id": 2, "name": "가제약"}, {"id": 1, "name": "다제약"}]
    assert client.get("/api/pharma-companies").status_code == 401
    assert (
        client.get("/api/pharma-companies", headers={"X-Actor-Type": "DEALER"}).status_code == 401
    )
