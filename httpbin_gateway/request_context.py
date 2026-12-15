"""Request id: header name and access to the value bound for the current request.

``RequestContextMiddleware`` binds the id into ``structlog.contextvars``; the httpbin client
forwards it upstream and the error handlers put it into ``traceId``.
"""

from typing import Final

import structlog

__all__ = ("REQUEST_ID_HEADER", "REQUEST_ID_KEY", "get_request_id")

REQUEST_ID_HEADER: Final = "X-Request-ID"
REQUEST_ID_KEY: Final = "request_id"
"""Key of the id in ``structlog.contextvars`` and in every log line."""


def get_request_id() -> str | None:
    """Id of the request being handled, or ``None`` outside a request."""
    request_id: str | None = structlog.contextvars.get_contextvars().get(REQUEST_ID_KEY)
    return request_id
