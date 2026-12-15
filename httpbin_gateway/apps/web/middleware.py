"""Pure-ASGI request context + access-log middleware.

Deliberately NOT ``BaseHTTPMiddleware``: that runs the app in a separate task, which breaks
``structlog.contextvars`` propagation back to the log call, and it wraps streaming responses.
Here ``send`` is only wrapped, so chunks of ``/stream`` pass through as they come.

Per request:

- the inbound ``X-Request-ID`` is reused when it is a short, safe token, otherwise a new one
  is generated;
- ``request_id`` / ``method`` / ``path`` are bound into ``structlog.contextvars`` (cleared
  first: keep-alive connections reuse the task);
- the id is echoed in the ``X-Request-ID`` response header and forwarded upstream by the
  httpbin client;
- one ``request`` event is logged after the last byte, with ``status`` and ``duration_ms``.
"""

import re
import time
import uuid
from typing import Final

import structlog
from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from httpbin_gateway.request_context import REQUEST_ID_HEADER, REQUEST_ID_KEY

__all__ = ("RequestContextMiddleware",)

_SKIP_PATHS: Final = frozenset({"/", "/healthcheck"})
"""Liveness probes: no context, no access log."""

_REQUEST_ID_HEADER_RAW: Final = REQUEST_ID_HEADER.lower().encode("latin-1")
_SAFE_REQUEST_ID: Final = re.compile(r"[A-Za-z0-9._-]{1,128}")
"""A caller-supplied id goes into every log line, so only short, plain tokens are trusted."""

_log = structlog.get_logger(__name__)


class RequestContextMiddleware:
    """Bind the request id, echo it back and log one ``request`` event per request."""

    def __init__(self, app: ASGIApp) -> None:
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["path"] in _SKIP_PATHS:
            await self._app(scope, receive, send)
            return

        request_id = _inbound_request_id(scope) or uuid.uuid4().hex
        structlog.contextvars.clear_contextvars()
        structlog.contextvars.bind_contextvars(
            **{REQUEST_ID_KEY: request_id},
            method=scope["method"],
            path=scope["path"],
        )

        status = 0

        async def send_wrapper(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                MutableHeaders(scope=message)[REQUEST_ID_HEADER] = request_id
            await send(message)

        error: str | None = None
        start_ns = time.perf_counter_ns()
        try:
            await self._app(scope, receive, send_wrapper)
        except Exception as exc:
            error = type(exc).__name__
            raise
        finally:
            duration_ms = round((time.perf_counter_ns() - start_ns) / 1_000_000, 2)
            level = "error" if error else _level_for_status(status)
            fields: dict[str, object] = {"status": status, "duration_ms": duration_ms}
            if error:
                fields["error"] = error
            getattr(_log, level)("request", **fields)


def _inbound_request_id(scope: Scope) -> str | None:
    for name, value in scope["headers"]:
        if name == _REQUEST_ID_HEADER_RAW:
            candidate = value.decode("latin-1")
            return candidate if _SAFE_REQUEST_ID.fullmatch(candidate) else None
    return None


def _level_for_status(status: int) -> str:
    if status == 0 or status >= 500:
        return "error"
    if status >= 400:
        return "warning"
    return "info"
