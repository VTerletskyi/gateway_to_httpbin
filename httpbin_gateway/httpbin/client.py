"""Thin async wrapper around a shared ``httpx.AsyncClient`` pointed at httpbin.

The client never decides what the caller sees: every httpx / validation failure is translated
into a ``GatewayError`` subclass by ``translate_upstream_errors`` and the HTTP status is chosen
by the app-level exception handler.
"""

from collections.abc import AsyncGenerator, AsyncIterator, Sequence
from contextlib import asynccontextmanager

import httpx
import structlog
from pydantic import JsonValue, ValidationError

from httpbin_gateway.exceptions import (
    UpstreamBadStatusError,
    UpstreamInvalidPayloadError,
    UpstreamTimeoutError,
    UpstreamUnavailableError,
)
from httpbin_gateway.httpbin.schemas import HttpbinGetResponse, HttpbinPostResponse
from httpbin_gateway.request_context import REQUEST_ID_HEADER, get_request_id
from httpbin_gateway.settings import UpstreamSettings

__all__ = (
    "HttpbinClient",
    "create_http_client",
    "translate_upstream_errors",
)

_log = structlog.get_logger(__name__)


async def _propagate_request_id(request: httpx.Request) -> None:
    """Forward the inbound request id so both sides log the same value."""
    request_id = get_request_id()
    if request_id:
        request.headers[REQUEST_ID_HEADER] = request_id


async def _log_response(response: httpx.Response) -> None:
    _log.info(
        "httpbin.response",
        upstream_method=response.request.method,
        upstream_path=response.request.url.path,
        status=response.status_code,
    )


def create_http_client(
    settings: UpstreamSettings,
    transport: httpx.AsyncBaseTransport | None = None,
) -> httpx.AsyncClient:
    """Build the process-wide upstream client.

    Args:
        settings: Upstream base URL and timeouts.
        transport: Replacement transport, for tests.
    """
    return httpx.AsyncClient(
        base_url=str(settings.base_url),
        timeout=httpx.Timeout(settings.request_timeout_s, connect=settings.connect_timeout_s),
        follow_redirects=False,
        trust_env=False,
        transport=transport,
        event_hooks={"request": [_propagate_request_id], "response": [_log_response]},
    )


@asynccontextmanager
async def translate_upstream_errors(path: str) -> AsyncGenerator[None, None]:
    """Translate httpx / pydantic failures of one upstream call into ``GatewayError``.

    ``TimeoutException`` is a ``TransportError`` subclass, so it is matched first.

    Args:
        path: Upstream path, for the log line.

    Raises:
        UpstreamTimeoutError: Connect / read / write / pool timeout.
        UpstreamBadStatusError: Upstream answered with a non-2xx status.
        UpstreamUnavailableError: Any other transport failure (refused, reset, protocol).
        UpstreamInvalidPayloadError: The 2xx body does not match the expected schema or its
            ``Content-Encoding``.
    """
    try:
        yield
    except httpx.TimeoutException as exc:
        _log.warning("httpbin.upstream_failed", upstream_path=path, error=type(exc).__name__)
        raise UpstreamTimeoutError from exc
    except httpx.HTTPStatusError as exc:
        _log.warning(
            "httpbin.upstream_failed",
            upstream_path=path,
            error=type(exc).__name__,
            status=exc.response.status_code,
        )
        raise UpstreamBadStatusError from exc
    except httpx.TransportError as exc:
        _log.warning("httpbin.upstream_failed", upstream_path=path, error=type(exc).__name__)
        raise UpstreamUnavailableError from exc
    except httpx.DecodingError as exc:
        _log.warning("httpbin.upstream_failed", upstream_path=path, error=type(exc).__name__)
        raise UpstreamInvalidPayloadError from exc
    except ValidationError as exc:
        _log.warning(
            "httpbin.upstream_failed",
            upstream_path=path,
            error=type(exc).__name__,
            error_count=exc.error_count(),
        )
        raise UpstreamInvalidPayloadError from exc


class HttpbinClient:
    """httpbin calls used by the gateway; one instance per process."""

    def __init__(self, http: httpx.AsyncClient) -> None:
        self._http = http

    async def get(self, params: Sequence[tuple[str, str]]) -> HttpbinGetResponse:
        """``GET /get`` with the given query parameters, order and repeats kept.

        Raises:
            GatewayError: See ``translate_upstream_errors``.
        """
        async with translate_upstream_errors("/get"):
            response = await self._http.get("/get", params=list(params))
            response.raise_for_status()
            return HttpbinGetResponse.model_validate_json(response.content)

    async def post(self, body: JsonValue) -> HttpbinPostResponse:
        """``POST /post`` with ``body`` sent as JSON.

        Raises:
            GatewayError: See ``translate_upstream_errors``.
        """
        async with translate_upstream_errors("/post"):
            response = await self._http.post("/post", json=body)
            response.raise_for_status()
            return HttpbinPostResponse.model_validate_json(response.content)

    async def html(self) -> str:
        """``GET /html`` decoded with the charset of the response.

        Raises:
            GatewayError: See ``translate_upstream_errors``.
        """
        async with translate_upstream_errors("/html"):
            response = await self._http.get("/html")
            response.raise_for_status()
            return response.text

    async def open_stream(self, n: int) -> httpx.Response:
        """Send ``GET /stream-bytes/{n}`` and return once the status line and headers arrive.

        The body is not read. The caller owns the returned response: it reads it with
        ``iter_stream`` and must ``aclose()`` it in every case, including when the body is never
        read. A non-2xx response is closed here.

        Raises:
            GatewayError: See ``translate_upstream_errors``.
        """
        path = f"/stream-bytes/{n}"
        async with translate_upstream_errors(path):
            response = await self._http.send(self._http.build_request("GET", path), stream=True)
            try:
                response.raise_for_status()
            except httpx.HTTPStatusError:
                await response.aclose()
                raise
            return response

    @staticmethod
    async def iter_stream(response: httpx.Response) -> AsyncIterator[bytes]:
        """Yield the body of an ``open_stream`` response chunk by chunk.

        Closing is not done here: a generator that is never started never reaches ``finally``,
        so the owner of the response closes it (see ``ByteStream.close``).

        A transport failure in the middle of the body is logged and re-raised: the status line
        is already sent, so the only honest signal left is to abort the downstream connection
        instead of ending the body as if it were complete.

        Raises:
            httpx.TransportError: Upstream failed after the first byte.
            httpx.DecodingError: The body does not match its ``Content-Encoding``.
        """
        sent_bytes = 0
        try:
            async for chunk in response.aiter_bytes():
                sent_bytes += len(chunk)
                yield chunk
        except (httpx.TransportError, httpx.DecodingError) as exc:
            _log.warning(
                "httpbin.stream_aborted",
                upstream_path=response.request.url.path,
                error=type(exc).__name__,
                sent_bytes=sent_bytes,
            )
            raise
