"""Gateway error hierarchy.

Every class carries a fixed HTTP status and a stable ``error_code``. The wire message is the
class-level ``message``; details about the upstream failure go to the logs only, never to the
caller.
"""

from typing import ClassVar

__all__ = (
    "GatewayError",
    "UpstreamBadStatusError",
    "UpstreamInvalidPayloadError",
    "UpstreamTimeoutError",
    "UpstreamUnavailableError",
)


class GatewayError(Exception):
    """Base class for errors the gateway answers with its error envelope."""

    status_code: ClassVar[int] = 500
    error_code: ClassVar[str] = "INTERNAL_ERROR"
    message: ClassVar[str] = "Internal error"


class UpstreamTimeoutError(GatewayError):
    """Upstream did not connect or answer within the configured timeout."""

    status_code = 504
    error_code = "UPSTREAM_TIMEOUT"
    message = "Upstream did not respond in time"


class UpstreamUnavailableError(GatewayError):
    """Upstream is unreachable or dropped the connection."""

    status_code = 503
    error_code = "UPSTREAM_UNAVAILABLE"
    message = "Upstream is unavailable"


class UpstreamBadStatusError(GatewayError):
    """Upstream answered with a non-2xx status."""

    status_code = 502
    error_code = "UPSTREAM_BAD_STATUS"
    message = "Upstream returned an error status"


class UpstreamInvalidPayloadError(GatewayError):
    """Upstream answered 2xx with a body that does not match the expected schema."""

    status_code = 502
    error_code = "UPSTREAM_INVALID_PAYLOAD"
    message = "Upstream returned an unexpected payload"
