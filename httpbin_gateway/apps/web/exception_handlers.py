"""Exception → error envelope handlers.

Every error leaves the gateway as ``ErrorResponse``. ``traceId`` is the request id bound by
``RequestContextMiddleware``, so a caller can quote it and it matches the log lines. The id is
also set as the ``X-Request-ID`` header here: the catch-all handler runs outside the middleware.
"""

from datetime import UTC, datetime
from http import HTTPStatus
from typing import Any

import structlog
from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from httpbin_gateway.exceptions import GatewayError
from httpbin_gateway.request_context import REQUEST_ID_HEADER, get_request_id
from httpbin_gateway.schemas import ErrorBodySchema, ErrorResponse

__all__ = ("register_exception_handlers",)

_log = structlog.get_logger(__name__)


def _error_response(
    *,
    status_code: int,
    error_code: str,
    error_message: str,
    error_details: list[Any] | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    request_id = get_request_id()
    body = ErrorResponse(
        error=ErrorBodySchema(
            error_code=error_code,
            error_message=error_message,
            error_details=error_details,
            trace_id=request_id,
            timestamp=datetime.now(tz=UTC),
        )
    )
    response_headers = dict(headers or {})
    if request_id:
        response_headers[REQUEST_ID_HEADER] = request_id
    return JSONResponse(
        content=body.model_dump(mode="json", by_alias=True),
        status_code=status_code,
        headers=response_headers,
    )


async def _handle_gateway_error(_request: Request, exc: GatewayError) -> JSONResponse:
    return _error_response(
        status_code=exc.status_code,
        error_code=exc.error_code,
        error_message=exc.message,
    )


async def _handle_request_validation_error(
    _request: Request, exc: RequestValidationError
) -> JSONResponse:
    return _error_response(
        status_code=422,
        error_code="REQUEST_VALIDATION_ERROR",
        error_message="Request validation failed",
        error_details=jsonable_encoder(exc.errors()),
    )


async def _handle_http_exception(_request: Request, exc: StarletteHTTPException) -> JSONResponse:
    """Router-level errors (unknown path → 404, wrong method → 405)."""
    status = HTTPStatus(exc.status_code)
    return _error_response(
        status_code=status.value,
        error_code=status.name,
        error_message=status.phrase,
        headers=exc.headers,
    )


async def _handle_unhandled_exception(_request: Request, exc: Exception) -> JSONResponse:
    """Our own bug: logged with the traceback, answered without it."""
    _log.error("unhandled_exception", error=type(exc).__name__, exc_info=exc)
    return _error_response(
        status_code=500,
        error_code="INTERNAL_ERROR",
        error_message="Internal error",
    )


def register_exception_handlers(app: FastAPI) -> None:
    """Register the gateway handlers on ``app``."""
    app.add_exception_handler(GatewayError, _handle_gateway_error)  # type: ignore[arg-type]
    app.add_exception_handler(RequestValidationError, _handle_request_validation_error)  # type: ignore[arg-type]
    app.add_exception_handler(StarletteHTTPException, _handle_http_exception)  # type: ignore[arg-type]
    app.add_exception_handler(Exception, _handle_unhandled_exception)
