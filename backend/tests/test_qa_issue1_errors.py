"""QA tests for Issue #1: common error format (spec 8.2) and error exposure (spec 11)."""

import logging

import pytest
from fastapi import Depends, FastAPI, HTTPException
from fastapi.testclient import TestClient
from pydantic import BaseModel

from app.errors import DomainError

INTERNAL_DETAIL = "qa-internal-detail C:/srv/app/secret.py SELECT password FROM users"
ECHO_MARKER = "qa-echo-marker-<script>"
ALLOWED_ORIGIN = "http://localhost:5173"
DISALLOWED_ORIGIN = "http://evil.example.com"


class _Item(BaseModel):
    name: str
    amount: int


class _ConflictError(DomainError):
    status_code = 409
    code = "ALREADY_CONFIRMED"
    message = "이미 확정되었습니다."


class _ForbiddenError(DomainError):
    status_code = 403
    code = "FORBIDDEN"
    message = "권한이 없습니다."


def _assert_error(body: object, code: str) -> str:
    assert isinstance(body, dict)
    assert set(body) == {"error"}
    error = body["error"]
    assert isinstance(error, dict)
    assert set(error) == {"code", "message"}
    assert error["code"] == code
    message = error["message"]
    assert isinstance(message, str)
    assert message
    return message


def _assert_no_internal_leak(text: str) -> None:
    for forbidden in (
        "qa-internal-detail",
        "secret.py",
        "SELECT",
        "Traceback",
        "RuntimeError",
        "ValueError",
        'File "',
    ):
        assert forbidden not in text


# --- 422 VALIDATION_ERROR -------------------------------------------------------


def test_422_body_validation_does_not_echo_input(app: FastAPI, client: TestClient) -> None:
    @app.post("/api/_qa/items")
    def _create(item: _Item) -> dict[str, str]:
        return {"name": item.name}

    response = client.post("/api/_qa/items", json={"name": ECHO_MARKER, "amount": ECHO_MARKER})

    assert response.status_code == 422
    _assert_error(response.json(), "VALIDATION_ERROR")
    assert ECHO_MARKER not in response.text
    assert "amount" not in response.text  # no pydantic loc/detail leaks


def test_422_missing_required_body(app: FastAPI, client: TestClient) -> None:
    @app.post("/api/_qa/items-missing")
    def _create(item: _Item) -> dict[str, str]:
        return {"name": item.name}

    response = client.post("/api/_qa/items-missing")

    assert response.status_code == 422
    _assert_error(response.json(), "VALIDATION_ERROR")


def test_422_malformed_json_body(app: FastAPI, client: TestClient) -> None:
    @app.post("/api/_qa/items-json")
    def _create(item: _Item) -> dict[str, str]:
        return {"name": item.name}

    raw = '{"name": "' + ECHO_MARKER + '", "amount": '
    response = client.post(
        "/api/_qa/items-json", content=raw, headers={"Content-Type": "application/json"}
    )

    assert response.status_code == 422
    _assert_error(response.json(), "VALIDATION_ERROR")
    assert ECHO_MARKER not in response.text


def test_422_missing_required_query(app: FastAPI, client: TestClient) -> None:
    @app.get("/api/_qa/query")
    def _query(month: str) -> dict[str, str]:
        return {"month": month}

    response = client.get("/api/_qa/query")

    assert response.status_code == 422
    _assert_error(response.json(), "VALIDATION_ERROR")
    assert "month" not in response.text


def test_422_query_boundary_constraint(app: FastAPI, client: TestClient) -> None:
    from fastapi import Query

    @app.get("/api/_qa/page")
    def _page(size: int = Query(ge=1, le=100)) -> dict[str, int]:
        return {"size": size}

    assert client.get("/api/_qa/page", params={"size": 1}).status_code == 200
    assert client.get("/api/_qa/page", params={"size": 100}).status_code == 200
    for bad in (0, 101):
        response = client.get("/api/_qa/page", params={"size": bad})
        assert response.status_code == 422
        _assert_error(response.json(), "VALIDATION_ERROR")


def test_422_path_param_validation(app: FastAPI, client: TestClient) -> None:
    @app.get("/api/_qa/dealers/{dealer_id}")
    def _dealer(dealer_id: int) -> dict[str, int]:
        return {"id": dealer_id}

    response = client.get(f"/api/_qa/dealers/{ECHO_MARKER}")

    assert response.status_code == 422
    _assert_error(response.json(), "VALIDATION_ERROR")
    assert ECHO_MARKER not in response.text


# --- 404 / 405 / HTTPException ---------------------------------------------------


@pytest.mark.parametrize(
    "path",
    ["/api/does-not-exist", "/api/health/extra", "/not-api", "/", "/api", "/api/HEALTH"],
)
def test_404_for_unknown_paths_inside_and_outside_api(client: TestClient, path: str) -> None:
    response = client.get(path)

    assert response.status_code == 404
    _assert_error(response.json(), "NOT_FOUND")
    assert response.headers["content-type"].startswith("application/json")


def test_404_does_not_echo_requested_path(client: TestClient) -> None:
    response = client.get(f"/api/{ECHO_MARKER}")

    assert response.status_code == 404
    _assert_error(response.json(), "NOT_FOUND")
    assert "qa-echo-marker" not in response.text


@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE"])
def test_405_on_health_uses_error_format_without_detail(client: TestClient, method: str) -> None:
    response = client.request(method, "/api/health")

    assert response.status_code == 405
    _assert_error(response.json(), "METHOD_NOT_ALLOWED")
    assert "Method Not Allowed" not in response.text  # default starlette detail not echoed
    assert "GET" in response.headers["allow"]


def test_http_exception_detail_is_not_echoed(app: FastAPI, client: TestClient) -> None:
    @app.get("/api/_qa/http-exc")
    def _raise() -> None:
        raise HTTPException(status_code=400, detail=INTERNAL_DETAIL)

    response = client.get("/api/_qa/http-exc")

    assert response.status_code == 400
    body = response.json()
    assert set(body) == {"error"}
    assert set(body["error"]) == {"code", "message"}
    _assert_no_internal_leak(response.text)


# --- 500 INTERNAL_ERROR ----------------------------------------------------------


def test_500_sync_endpoint_generic_message_and_log_only(
    app: FastAPI, client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    @app.get("/api/_qa/boom-sync")
    def _boom() -> None:
        raise ValueError(INTERNAL_DETAIL)

    with caplog.at_level(logging.ERROR):
        response = client.get("/api/_qa/boom-sync")

    assert response.status_code == 500
    _assert_error(response.json(), "INTERNAL_ERROR")
    _assert_no_internal_leak(response.text)
    assert "qa-internal-detail" in caplog.text
    assert "Traceback" in caplog.text


def test_500_async_endpoint_generic_message_and_log_only(
    app: FastAPI, client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    @app.get("/api/_qa/boom-async")
    async def _boom() -> None:
        raise RuntimeError(INTERNAL_DETAIL)

    with caplog.at_level(logging.ERROR):
        response = client.get("/api/_qa/boom-async")

    assert response.status_code == 500
    _assert_error(response.json(), "INTERNAL_ERROR")
    _assert_no_internal_leak(response.text)
    assert "qa-internal-detail" in caplog.text
    assert "Traceback" in caplog.text


def test_500_raised_in_dependency(
    app: FastAPI, client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    def _broken_dependency() -> int:
        raise RuntimeError(INTERNAL_DETAIL)

    @app.get("/api/_qa/boom-dep")
    def _route(value: int = Depends(_broken_dependency)) -> dict[str, int]:
        return {"value": value}

    with caplog.at_level(logging.ERROR):
        response = client.get("/api/_qa/boom-dep")

    assert response.status_code == 500
    _assert_error(response.json(), "INTERNAL_ERROR")
    _assert_no_internal_leak(response.text)


def test_500_message_is_same_regardless_of_exception(app: FastAPI, client: TestClient) -> None:
    @app.get("/api/_qa/boom-a")
    def _a() -> None:
        raise KeyError("a")

    @app.get("/api/_qa/boom-b")
    def _b() -> None:
        raise ZeroDivisionError("b")

    first = client.get("/api/_qa/boom-a")
    second = client.get("/api/_qa/boom-b")

    assert first.status_code == second.status_code == 500
    assert first.json() == second.json()


def test_500_allowed_origin_keeps_cors_header_async(app: FastAPI, client: TestClient) -> None:
    @app.get("/api/_qa/boom-cors-async")
    async def _boom() -> None:
        raise RuntimeError(INTERNAL_DETAIL)

    response = client.get("/api/_qa/boom-cors-async", headers={"Origin": ALLOWED_ORIGIN})

    assert response.status_code == 500
    assert response.headers["access-control-allow-origin"] == ALLOWED_ORIGIN
    _assert_error(response.json(), "INTERNAL_ERROR")


def test_500_disallowed_origin_has_no_cors_header_async(app: FastAPI, client: TestClient) -> None:
    @app.get("/api/_qa/boom-evil-async")
    async def _boom() -> None:
        raise RuntimeError(INTERNAL_DETAIL)

    response = client.get("/api/_qa/boom-evil-async", headers={"Origin": DISALLOWED_ORIGIN})

    assert response.status_code == 500
    assert "access-control-allow-origin" not in response.headers
    _assert_error(response.json(), "INTERNAL_ERROR")


def test_app_keeps_serving_after_500(app: FastAPI, client: TestClient) -> None:
    @app.get("/api/_qa/boom-then-ok")
    def _boom() -> None:
        raise RuntimeError(INTERNAL_DETAIL)

    assert client.get("/api/_qa/boom-then-ok").status_code == 500
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


# --- DomainError -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("error_cls", "status", "code", "message"),
    [
        (_ConflictError, 409, "ALREADY_CONFIRMED", "이미 확정되었습니다."),
        (_ForbiddenError, 403, "FORBIDDEN", "권한이 없습니다."),
        (DomainError, 400, "BAD_REQUEST", "요청을 처리할 수 없습니다."),
    ],
)
def test_domain_error_subclasses_from_async_endpoint(
    app: FastAPI,
    client: TestClient,
    error_cls: type[DomainError],
    status: int,
    code: str,
    message: str,
) -> None:
    @app.get("/api/_qa/domain-async")
    async def _domain() -> None:
        raise error_cls()

    response = client.get("/api/_qa/domain-async", headers={"Origin": ALLOWED_ORIGIN})

    assert response.status_code == status
    assert response.json() == {"error": {"code": code, "message": message}}
    assert response.headers["access-control-allow-origin"] == ALLOWED_ORIGIN


def test_domain_error_raised_in_dependency(app: FastAPI, client: TestClient) -> None:
    def _guard() -> None:
        raise _ForbiddenError()

    @app.get("/api/_qa/domain-dep", dependencies=[Depends(_guard)])
    def _route() -> dict[str, str]:
        return {"ok": "no"}

    response = client.get("/api/_qa/domain-dep")

    assert response.status_code == 403
    assert response.json() == {"error": {"code": "FORBIDDEN", "message": "권한이 없습니다."}}


def test_domain_error_custom_message_does_not_mutate_class_default() -> None:
    custom = _ConflictError("다른 문구")
    default = _ConflictError()

    assert custom.message == "다른 문구"
    assert default.message == "이미 확정되었습니다."
    assert _ConflictError.message == "이미 확정되었습니다."
    assert isinstance(custom, Exception)
