"""Common error response format `{"error": {"code", "message"}}` and handlers."""

import logging
from collections.abc import Mapping
from typing import cast

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger(__name__)

_HTTP_ERROR_CODES: dict[int, tuple[str, str]] = {
    404: ("NOT_FOUND", "요청한 리소스를 찾을 수 없습니다."),
    405: ("METHOD_NOT_ALLOWED", "허용되지 않은 요청 방식입니다."),
}


class DomainError(Exception):
    """Base class for expected business errors.

    Subclasses set `status_code`, `code` and a safe, user-facing `message`.
    """

    status_code: int = 400
    code: str = "BAD_REQUEST"
    message: str = "요청을 처리할 수 없습니다."

    def __init__(self, message: str | None = None) -> None:
        if message is not None:
            self.message = message
        super().__init__(self.message)


def error_response(
    status_code: int, code: str, message: str, headers: Mapping[str, str] | None = None
) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={"error": {"code": code, "message": message}},
        headers=headers,
    )


async def _domain_error_handler(_: Request, exc: Exception) -> JSONResponse:
    error = cast(DomainError, exc)
    return error_response(error.status_code, error.code, error.message)


async def _validation_error_handler(_: Request, exc: Exception) -> JSONResponse:
    return error_response(422, "VALIDATION_ERROR", "요청 값이 올바르지 않습니다.")


async def _http_error_handler(_: Request, exc: Exception) -> JSONResponse:
    http_exc = cast(StarletteHTTPException, exc)
    code, message = _HTTP_ERROR_CODES.get(
        http_exc.status_code, ("HTTP_ERROR", "요청을 처리할 수 없습니다.")
    )
    # Keep protocol headers such as `Allow` on 405; never echo `detail` to the client.
    return error_response(http_exc.status_code, code, message, headers=http_exc.headers)


async def _unhandled_error_handler(request: Request, exc: Exception) -> JSONResponse:
    # Full detail goes to the server log only; the client gets a generic message.
    logger.error(
        "Unhandled error on %s %s",
        request.method,
        request.url.path,
        exc_info=exc,
    )
    return error_response(500, "INTERNAL_ERROR", "서버 오류가 발생했습니다.")


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(DomainError, _domain_error_handler)
    app.add_exception_handler(RequestValidationError, _validation_error_handler)
    app.add_exception_handler(StarletteHTTPException, _http_error_handler)
    app.add_exception_handler(Exception, _unhandled_error_handler)
