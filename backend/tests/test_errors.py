import logging

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.errors import DomainError

INTERNAL_DETAIL = "secret-internal-detail /srv/app/db.py SELECT * FROM dealers"


class _TeapotError(DomainError):
    status_code = 418
    code = "TEAPOT"
    message = "안전한 도메인 오류 문구"


def _assert_error_shape(body: object, code: str) -> None:
    assert isinstance(body, dict)
    assert set(body) == {"error"}
    error = body["error"]
    assert set(error) == {"code", "message"}
    assert error["code"] == code
    assert isinstance(error["message"], str)
    assert error["message"]


def test_validation_error_returns_422_with_error_format(app: FastAPI, client: TestClient) -> None:
    @app.get("/api/_test/validate")
    def _validate(n: int) -> dict[str, int]:
        return {"n": n}

    response = client.get("/api/_test/validate", params={"n": "not-a-number"})

    assert response.status_code == 422
    _assert_error_shape(response.json(), "VALIDATION_ERROR")
    assert "not-a-number" not in response.text


def test_unknown_route_returns_404_with_error_format(client: TestClient) -> None:
    response = client.get("/api/does-not-exist")

    assert response.status_code == 404
    _assert_error_shape(response.json(), "NOT_FOUND")


def test_unhandled_exception_returns_500_without_internal_detail(
    app: FastAPI, client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    @app.get("/api/_test/boom")
    def _boom() -> None:
        raise RuntimeError(INTERNAL_DETAIL)

    with caplog.at_level(logging.ERROR):
        response = client.get("/api/_test/boom")

    assert response.status_code == 500
    _assert_error_shape(response.json(), "INTERNAL_ERROR")
    assert "secret-internal-detail" not in response.text
    assert "Traceback" not in response.text
    assert "RuntimeError" not in response.text
    # The detail is kept server-side only.
    assert "secret-internal-detail" in caplog.text


def test_domain_error_uses_its_code_status_and_message(app: FastAPI, client: TestClient) -> None:
    @app.get("/api/_test/domain")
    def _domain() -> None:
        raise _TeapotError()

    response = client.get("/api/_test/domain")

    assert response.status_code == 418
    assert response.json() == {"error": {"code": "TEAPOT", "message": "안전한 도메인 오류 문구"}}


def test_domain_error_accepts_custom_message(app: FastAPI, client: TestClient) -> None:
    @app.get("/api/_test/domain-msg")
    def _domain() -> None:
        raise _TeapotError("다른 안전한 문구")

    response = client.get("/api/_test/domain-msg")

    assert response.status_code == 418
    assert response.json() == {"error": {"code": "TEAPOT", "message": "다른 안전한 문구"}}


def test_method_not_allowed_uses_error_format_and_keeps_allow_header(client: TestClient) -> None:
    response = client.post("/api/health")

    assert response.status_code == 405
    _assert_error_shape(response.json(), "METHOD_NOT_ALLOWED")
    assert "GET" in response.headers["allow"]


def test_unhandled_exception_500_keeps_cors_header_for_allowed_origin(
    app: FastAPI, client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    @app.get("/api/_test/boom-cors")
    def _boom() -> None:
        raise RuntimeError(INTERNAL_DETAIL)

    with caplog.at_level(logging.ERROR):
        response = client.get("/api/_test/boom-cors", headers={"Origin": "http://localhost:5173"})

    assert response.status_code == 500
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"
    _assert_error_shape(response.json(), "INTERNAL_ERROR")
    assert "secret-internal-detail" not in response.text
    # Logged exactly once with the traceback (no double logging).
    error_records = [r for r in caplog.records if r.levelno >= logging.ERROR]
    assert len(error_records) == 1
    assert error_records[0].exc_info is not None


def test_unhandled_exception_500_has_no_cors_header_for_disallowed_origin(
    app: FastAPI, client: TestClient
) -> None:
    @app.get("/api/_test/boom-evil")
    def _boom() -> None:
        raise RuntimeError(INTERNAL_DETAIL)

    response = client.get("/api/_test/boom-evil", headers={"Origin": "http://evil.example.com"})

    assert response.status_code == 500
    assert "access-control-allow-origin" not in response.headers
    _assert_error_shape(response.json(), "INTERNAL_ERROR")
