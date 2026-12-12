"""QA for issue #18 (per-dealer confirmation): gap-filling scenarios.

Spec: docs/specs/settlement.md change 3, 6.7, 8.1, 8.2, 9, 10, 15 (AC7, AC8, AC9).
Reuses the dataset of test_settlement_confirm (2026-11; dealer 1/2 with lines, dealer 3 0-won).
All time comes from the fixed ``clock`` fixture.
"""

from collections.abc import Iterator
from datetime import date, timedelta
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine, event, text
from sqlalchemy.orm import Session

from app.clock import FixedClock
from app.models import Settlement, SpecialRate
from tests.test_settlement_confirm import (
    CONFIRMABLE,
    DEALER_1,
    DEALER_2,
    MANAGER,
    MONTH,
    _confirm,
    _count,
    _error_code,
    _lines,
    _rows_by_dealer,
    _rx,
    _snapshot_counts,
    _summary,
)
from tests.test_settlement_confirm import dataset as _base_dataset

dataset = _base_dataset  # re-expose the shared fixture in this module

MANAGER_ROW_KEYS = {
    "dealer_id", "dealer_name", "dealer_type", "grade_name", "prescription_total",
    "gross_payout", "income_tax", "local_tax", "net_payout", "company_revenue",
    "is_final", "confirmed_at", "can_confirm",
}  # fmt: skip
DEALER_ROW_KEYS = MANAGER_ROW_KEYS - {"company_revenue", "can_confirm"}
SUMMARY_KEYS = {
    "month", "confirmable_at", "dealer_count", "confirmed_count", "rows", "totals",
    "confirmed_totals",
}  # fmt: skip


# --- AC7: boundary at microsecond precision, status codes, shape ---------------------


def test_microsecond_boundary(client: TestClient, dataset: Session, clock: FixedClock) -> None:
    clock.set(CONFIRMABLE - timedelta(microseconds=1))
    early = _confirm(client, 1)
    assert early.status_code == 409
    assert _error_code(early) == "CONFIRM_TOO_EARLY"
    assert _count(dataset, Settlement) == 0

    clock.set(CONFIRMABLE)
    assert _confirm(client, 1).status_code == 201


def test_too_early_does_not_mask_404_and_403_order(
    client: TestClient, dataset: Session, clock: FixedClock
) -> None:
    # before the confirmable time: unknown dealer is still 404, dealer actor still 403
    assert _confirm(client, 999).status_code == 404
    assert _confirm(client, 1, headers=DEALER_1).status_code == 403
    assert _confirm(client, 1).status_code == 409


@pytest.mark.parametrize("dealer_id", [1, 2, 999])
@pytest.mark.parametrize("headers", [DEALER_1, DEALER_2])
def test_dealer_actor_403_everywhere_and_nothing_saved(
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


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"X-Actor-Type": "MANAGER"},
        {"X-Actor-Id": "1"},
        {"X-Actor-Type": "MANAGER", "X-Actor-Id": "999"},
        {"X-Actor-Type": "ADMIN", "X-Actor-Id": "1"},
    ],
)
def test_confirm_unauthenticated_401(
    client: TestClient, dataset: Session, clock: FixedClock, headers: dict[str, str]
) -> None:
    clock.set(CONFIRMABLE)
    response = client.post(f"/api/settlements/{MONTH}/dealers/1/confirm", headers=headers)
    assert response.status_code == 401
    assert _snapshot_counts(dataset) == (0, 0, 0)


def test_201_body_is_manager_month_summary_equal_to_get(
    client: TestClient, dataset: Session, clock: FixedClock
) -> None:
    clock.set(CONFIRMABLE)
    response = _confirm(client, 2)
    body = response.json()
    assert response.status_code == 201
    assert set(body) == SUMMARY_KEYS
    assert all(set(r) == MANAGER_ROW_KEYS for r in body["rows"])
    assert "company_revenue" in body["totals"]
    assert "company_revenue" in body["confirmed_totals"]
    assert (body["dealer_count"], body["confirmed_count"]) == (3, 1)
    assert body == _summary(client).json()
    by = _rows_by_dealer(body)
    assert [by[d]["is_final"] for d in (1, 2, 3)] == [False, True, False]
    assert [by[d]["can_confirm"] for d in (1, 2, 3)] == [True, False, True]


def test_second_confirm_does_not_change_first_snapshot(
    client: TestClient, dataset: Session, clock: FixedClock
) -> None:
    clock.set(CONFIRMABLE)
    first = _confirm(client, 1).json()
    clock.set(CONFIRMABLE + timedelta(days=3))
    second = _confirm(client, 2).json()
    assert _rows_by_dealer(second)[1] == _rows_by_dealer(first)[1]
    assert _rows_by_dealer(second)[2]["confirmed_at"] != _rows_by_dealer(first)[1]["confirmed_at"]
    assert _confirm(client, 1).status_code == 409
    assert _confirm(client, 2).status_code == 409
    assert _snapshot_counts(dataset) == (2, 2, 6)


# --- concurrency: another session wins between pre-check and INSERT ------------------


def test_real_race_other_session_commits_after_precheck(
    client: TestClient,
    app: FastAPI,
    dataset: Session,
    clock: FixedClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import app.services.settlement_confirm as confirm_module

    engine: Engine = app.state.engine
    real = confirm_module._is_confirmed
    fired = {"n": 0}

    def racing_precheck(session: Session, month: str, dealer_id: int) -> bool:
        result = real(session, month, dealer_id)  # False: nothing confirmed yet
        if fired["n"] == 0:
            fired["n"] += 1
            with engine.begin() as conn:  # the "other request" commits first
                conn.execute(
                    text(
                        "INSERT INTO settlements (month, dealer_id, confirmed_at,"
                        " confirmed_by_manager_id) VALUES (:m, :d, :t, 1)"
                    ),
                    {"m": month, "d": dealer_id, "t": "2026-12-19 16:00:00.000000"},
                )
        return result

    monkeypatch.setattr(confirm_module, "_is_confirmed", racing_precheck)
    clock.set(CONFIRMABLE)

    response = _confirm(client, 1)

    assert fired["n"] == 1
    assert response.status_code == 409
    assert _error_code(response) == "ALREADY_CONFIRMED"
    assert _snapshot_counts(dataset) == (1, 0, 0)  # loser left no child rows
    # the server stays healthy and other dealers can still be confirmed
    assert _confirm(client, 2).status_code == 201


# --- AC8: special rate change, other month independence ------------------------------


def test_special_rate_change_after_confirm_affects_only_unconfirmed(
    client: TestClient, dataset: Session, clock: FixedClock
) -> None:
    clock.set(CONFIRMABLE)
    _confirm(client, 1)
    before = _summary(client).json()
    lines1_before = _lines(client, MANAGER, "&dealer_id=1").json()

    dataset.add(SpecialRate(pharma_id=1, grade_id=1, rate_bp=5000))
    dataset.add(_rx(20, 2, 1, date(2026, 11, 29), date(2026, 11, 29), 1, 10_000))
    dataset.commit()

    after = _summary(client).json()
    assert _rows_by_dealer(after)[1] == _rows_by_dealer(before)[1]
    assert _rows_by_dealer(after)[1]["is_final"] is True
    assert _lines(client, MANAGER, "&dealer_id=1").json() == lines1_before
    assert _rows_by_dealer(after)[2] != _rows_by_dealer(before)[2]
    assert _rows_by_dealer(after)[2]["is_final"] is False
    assert after["confirmed_totals"] == before["confirmed_totals"]
    assert after["totals"] != before["totals"]
    assert (after["dealer_count"], after["confirmed_count"]) == (3, 1)


def test_same_dealer_other_month_is_independent(
    client: TestClient, dataset: Session, clock: FixedClock
) -> None:
    clock.set(CONFIRMABLE)
    assert _confirm(client, 1, month="2026-10").status_code == 201
    assert _confirm(client, 1, month="2026-10").status_code == 409
    nov = _summary(client).json()
    assert nov["confirmed_count"] == 0
    assert _rows_by_dealer(nov)[1]["is_final"] is False
    assert _confirm(client, 1).status_code == 201
    assert _count(dataset, Settlement) == 2
    oct_ = _summary(client, month="2026-10").json()
    assert (oct_["dealer_count"], oct_["confirmed_count"]) == (3, 1)


def test_zero_won_dealer_snapshot_and_counts(
    client: TestClient, dataset: Session, clock: FixedClock
) -> None:
    clock.set(CONFIRMABLE)
    body = _confirm(client, 3).json()
    row = _rows_by_dealer(body)[3]
    assert row["is_final"] is True
    assert row["net_payout"] == 0 and row["company_revenue"] == 0
    assert body["confirmed_count"] == 1
    assert all(v == 0 for v in body["confirmed_totals"].values())
    assert _lines(client, MANAGER, "&dealer_id=3").json()["is_final"] is True
    assert _lines(client, MANAGER, "&dealer_id=3").json()["total"] == 0


# --- AC9: dealer actor never sees others / company revenue / can_confirm -------------


def test_dealer_view_key_sets_exact_when_all_confirmed(
    client: TestClient, dataset: Session, clock: FixedClock
) -> None:
    clock.set(CONFIRMABLE)
    for d in (1, 2, 3):
        assert _confirm(client, d).status_code == 201
    for headers, own in ((DEALER_1, 1), (DEALER_2, 2)):
        raw = _summary(client, headers)
        body = raw.json()
        assert "company_revenue" not in raw.text
        assert "can_confirm" not in raw.text
        assert set(body) == SUMMARY_KEYS
        assert [r["dealer_id"] for r in body["rows"]] == [own]
        assert set(body["rows"][0]) == DEALER_ROW_KEYS
        assert body["rows"][0]["is_final"] is True
        assert "company_revenue" not in body["totals"]
        assert "company_revenue" not in body["confirmed_totals"]
        for key in body["totals"]:
            assert body["totals"][key] == body["rows"][0][key] == body["confirmed_totals"][key]
        lines = _lines(client, headers)
        assert lines.status_code == 200
        assert {i["dealer_id"] for i in lines.json()["items"]} == {own}
    # explicit request for another dealer's lines
    assert _lines(client, DEALER_1, "&dealer_id=2").status_code == 403


# --- lines is_final with mixed state -------------------------------------------------


def test_lines_mixed_state_consistency(
    client: TestClient, dataset: Session, clock: FixedClock
) -> None:
    clock.set(CONFIRMABLE)
    _confirm(client, 2)
    full = _lines(client, MANAGER, "&size=100").json()
    assert full["is_final"] is False  # dealers 1, 3 unconfirmed
    assert full["total"] == len(full["items"]) == 6
    assert {i["dealer_id"]: i["is_final"] for i in full["items"]} == {1: False, 2: True}
    # pagination over mixed set yields the same items exactly once
    seen: list[Any] = []
    for page in (1, 2, 3, 4):
        part = _lines(client, MANAGER, f"&size=2&page={page}").json()
        assert part["total"] == 6
        seen += [(i["prescription_id"], i["is_final"]) for i in part["items"]]
    assert sorted(seen) == sorted((i["prescription_id"], i["is_final"]) for i in full["items"])
    assert len({s[0] for s in seen}) == 6
    # status filter over mixed set
    paid = _lines(client, MANAGER, "&status=PAID").json()
    assert paid["total"] == len(paid["items"])
    assert {i["status"] for i in paid["items"]} == {"PAID"}
    assert {i["dealer_id"]: i["is_final"] for i in paid["items"]} == {1: False, 2: True}
    # dealer-specific top-level flag
    assert _lines(client, MANAGER, "&dealer_id=2").json()["is_final"] is True
    assert _lines(client, MANAGER, "&dealer_id=1").json()["is_final"] is False
    # all dealers confirmed -> top-level true
    _confirm(client, 1)
    _confirm(client, 3)
    assert _lines(client, MANAGER).json()["is_final"] is True


# --- rollback ------------------------------------------------------------------------


@pytest.fixture
def fail_on(app: FastAPI) -> Iterator[Any]:
    engine: Engine = app.state.engine
    listeners: list[Any] = []

    def install(prefix: str) -> None:
        def _fail(c: Any, cur: Any, statement: str, p: Any, ctx: Any, many: bool) -> None:
            if statement.lstrip().upper().startswith(prefix):
                raise RuntimeError("injected")

        event.listen(engine, "before_cursor_execute", _fail)
        listeners.append(_fail)

    yield install
    for fn in listeners:
        event.remove(engine, "before_cursor_execute", fn)


def test_failure_after_other_dealer_confirmed_keeps_that_snapshot_only(
    client: TestClient, dataset: Session, clock: FixedClock, fail_on: Any
) -> None:
    clock.set(CONFIRMABLE)
    assert _confirm(client, 1).status_code == 201
    good = _snapshot_counts(dataset)
    fail_on("INSERT INTO SETTLEMENT_LINE_RESULTS")

    response = _confirm(client, 2)

    assert response.status_code == 500
    assert "injected" not in response.text
    assert _snapshot_counts(dataset) == good == (1, 1, 3)
    assert _rows_by_dealer(_summary(client).json())[2]["is_final"] is False


def test_failure_on_settlement_insert_leaves_nothing(
    client: TestClient, dataset: Session, clock: FixedClock, fail_on: Any
) -> None:
    clock.set(CONFIRMABLE)
    fail_on("INSERT INTO SETTLEMENTS")
    assert _confirm(client, 3).status_code == 500
    assert _snapshot_counts(dataset) == (0, 0, 0)
    assert _summary(client).json()["confirmed_count"] == 0
