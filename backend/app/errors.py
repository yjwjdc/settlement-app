"""Common error response format `{"error": {"code", "message"}}` and handlers."""

import logging
from collections.abc import Mapping
from typing import cast

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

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


class UnauthenticatedError(DomainError):
    """Actor headers missing, malformed or naming an unknown actor (spec 8.2)."""

    status_code = 401
    code = "UNAUTHENTICATED"
    message = "사용자를 확인할 수 없습니다. 사용자를 다시 선택해 주세요."


class ForbiddenError(DomainError):
    status_code = 403
    code = "FORBIDDEN"
    message = "요청한 데이터에 접근할 권한이 없습니다."


class NotFoundError(DomainError):
    status_code = 404
    code = "NOT_FOUND"
    message = "요청한 리소스를 찾을 수 없습니다."


class ConfirmTooEarlyError(DomainError):
    """The month's confirmable time (15th of the next month, 00:00 KST) has not come yet."""

    status_code = 409
    code = "CONFIRM_TOO_EARLY"
    message = "아직 정산을 확정할 수 있는 시각이 아닙니다."


class AlreadyConfirmedError(DomainError):
    """The (month, dealer) is already confirmed (also for a concurrent duplicate request)."""

    status_code = 409
    code = "ALREADY_CONFIRMED"
    message = "이미 확정된 정산입니다."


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


class UnhandledErrorMiddleware:
    """Convert unhandled exceptions into the INTERNAL_ERROR 500 response.

    It must be added *before* CORSMiddleware so that it sits inside the CORS layer
    and the 500 response still receives CORS headers. (A plain `Exception` handler
    runs in Starlette's outermost ServerErrorMiddleware, outside CORS.)
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        response_started = False

        async def send_wrapper(message: Message) -> None:
            nonlocal response_started
            if message["type"] == "http.response.start":
                response_started = True
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        except Exception as exc:
            if response_started:
                # Too late to send a JSON body; let the server close the connection.
                raise
            # Full detail goes to the server log only (logged once here, not re-raised).
            logger.error(
                "Unhandled error on %s %s",
                scope.get("method", ""),
                scope.get("path", ""),
                exc_info=exc,
            )
            response = error_response(500, "INTERNAL_ERROR", "서버 오류가 발생했습니다.")
            await response(scope, receive, send)


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(DomainError, _domain_error_handler)
    app.add_exception_handler(RequestValidationError, _validation_error_handler)
    app.add_exception_handler(StarletteHTTPException, _http_error_handler)
