"""``/stream/{n}`` — pass-through without buffering, upstream errors, aborts and disconnects.

``ASGITransport`` collects the whole body before returning, so it cannot show *when* bytes
leave the app. The incremental tests call the ASGI app directly and watch the ``send``
messages, middleware included.
"""

import asyncio
from collections.abc import AsyncIterator

import httpx
import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from starlette.requests import ClientDisconnect
from starlette.types import Message, Scope
from structlog.testing import capture_logs

from tests.helpers import UpstreamStub

_TIMEOUT_S = 2.0


def _scope(path: str, *, spec_version: str = "2.3") -> Scope:
    return {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": spec_version},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "query_string": b"",
        "root_path": "",
        "headers": [(b"host", b"testserver")],
        "client": ("127.0.0.1", 50000),
        "server": ("testserver", 80),
    }


class _AsgiCall:
    """Runs one request against the app; ``send`` messages land in ``messages``."""

    def __init__(self, app: FastAPI, path: str) -> None:
        self.messages: asyncio.Queue[Message] = asyncio.Queue()
        self.disconnect = asyncio.Event()
        self.task = asyncio.create_task(app(_scope(path), self._receive, self._send))

    async def _receive(self) -> Message:
        await self.disconnect.wait()
        return {"type": "http.disconnect"}

    async def _send(self, message: Message) -> None:
        await self.messages.put(message)

    async def next_message(self) -> Message:
        return await asyncio.wait_for(self.messages.get(), _TIMEOUT_S)


class _GatedBody(httpx.AsyncByteStream):
    """Upstream body: the first chunk at once, the rest only after ``release`` is set.

    ``closed`` is set only by ``aclose()``, i.e. when the gateway releases the upstream
    response, not when the generator happens to be finalized.
    """

    def __init__(self) -> None:
        self.release = asyncio.Event()
        self.closed = False

    async def __aiter__(self) -> AsyncIterator[bytes]:
        yield b"a" * 10
        await self.release.wait()
        yield b"b" * 10

    async def aclose(self) -> None:
        self.closed = True


class _TrackedStream(httpx.AsyncByteStream):
    """Upstream body that records whether the gateway closed it."""

    def __init__(self) -> None:
        self.closed = False

    async def __aiter__(self) -> AsyncIterator[bytes]:
        yield b"a" * 10

    async def aclose(self) -> None:
        self.closed = True


class TestStream:
    async def test_passes_bytes_through(self, client: AsyncClient, upstream: UpstreamStub) -> None:
        payload = bytes(range(256)) * 4
        upstream.handler = lambda _request: httpx.Response(
            200, content=payload, headers={"content-type": "application/octet-stream"}
        )

        response = await client.get("/stream/1024")

        assert response.status_code == 200
        assert response.content == payload
        assert response.headers["content-type"] == "application/octet-stream"
        assert "content-length" not in response.headers
        assert upstream.requests[0].url.path == "/stream-bytes/1024"

    async def test_first_chunk_leaves_before_upstream_finishes(
        self, app: FastAPI, upstream: UpstreamStub
    ) -> None:
        body = _GatedBody()
        upstream.handler = lambda _request: httpx.Response(200, stream=body)
        call = _AsgiCall(app, "/stream/20")

        start = await call.next_message()
        first = await call.next_message()

        assert start["type"] == "http.response.start"
        assert start["status"] == 200
        assert first == {"type": "http.response.body", "body": b"a" * 10, "more_body": True}
        assert not body.release.is_set()

        body.release.set()
        second = await call.next_message()
        assert second["body"] == b"b" * 10
        await asyncio.wait_for(call.task, _TIMEOUT_S)
        assert body.closed

    async def test_client_disconnect_closes_upstream(
        self, app: FastAPI, upstream: UpstreamStub
    ) -> None:
        body = _GatedBody()
        upstream.handler = lambda _request: httpx.Response(200, stream=body)
        call = _AsgiCall(app, "/stream/20")
        await call.next_message()
        await call.next_message()

        call.disconnect.set()
        await asyncio.wait_for(call.task, _TIMEOUT_S)

        assert body.closed
        assert not body.release.is_set()

    async def test_client_gone_before_first_byte_closes_upstream(
        self, app: FastAPI, upstream: UpstreamStub
    ) -> None:
        """The body generator never starts here, so only the response class can close it."""
        body = _TrackedStream()
        upstream.handler = lambda _request: httpx.Response(200, stream=body)

        async def receive() -> Message:
            await asyncio.Event().wait()
            return {"type": "http.disconnect"}

        async def send(_message: Message) -> None:
            raise OSError("client gone")

        with pytest.raises(ClientDisconnect):
            await app(_scope("/stream/10", spec_version="2.4"), receive, send)

        assert body.closed

    @pytest.mark.parametrize(
        "failure",
        [httpx.ReadError("connection reset"), httpx.DecodingError("bad gzip")],
        ids=["transport", "decoding"],
    )
    async def test_upstream_abort_mid_stream_aborts_response(
        self, app: FastAPI, upstream: UpstreamStub, failure: httpx.HTTPError
    ) -> None:
        async def broken_body() -> AsyncIterator[bytes]:
            yield b"a" * 10
            raise failure

        upstream.handler = lambda _request: httpx.Response(200, content=broken_body())
        call = _AsgiCall(app, "/stream/20")

        with capture_logs() as logs, pytest.raises(type(failure)):
            await asyncio.wait_for(call.task, _TIMEOUT_S)

        aborted = [log for log in logs if log["event"] == "httpbin.stream_aborted"]
        assert aborted == [
            {
                "event": "httpbin.stream_aborted",
                "log_level": "warning",
                "upstream_path": "/stream-bytes/20",
                "error": type(failure).__name__,
                "sent_bytes": 10,
            }
        ]

        messages = [call.messages.get_nowait() for _ in range(call.messages.qsize())]
        bodies = [m for m in messages if m["type"] == "http.response.body"]
        assert [m.get("more_body") for m in bodies] == [True]

    async def test_upstream_error_before_first_byte_is_json(
        self, client: AsyncClient, upstream: UpstreamStub
    ) -> None:
        upstream.handler = lambda _request: httpx.Response(503)

        response = await client.get("/stream/10")

        assert response.status_code == 502
        assert response.headers["content-type"] == "application/json"
        assert response.json()["error"]["errorCode"] == "UPSTREAM_BAD_STATUS"

    async def test_unreachable_upstream_is_503(
        self, client: AsyncClient, upstream: UpstreamStub
    ) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("connection refused", request=request)

        upstream.handler = handler

        response = await client.get("/stream/10")

        assert response.status_code == 503
        assert response.json()["error"]["errorCode"] == "UPSTREAM_UNAVAILABLE"

    @pytest.mark.parametrize(
        ("n", "error_type"),
        [
            ("0", "greater_than_equal"),
            ("-1", "greater_than_equal"),
            ("102401", "less_than_equal"),
            ("abc", "int_parsing"),
        ],
    )
    async def test_rejects_invalid_n(
        self, client: AsyncClient, upstream: UpstreamStub, n: str, error_type: str
    ) -> None:
        response = await client.get(f"/stream/{n}")

        assert response.status_code == 422
        error = response.json()["error"]
        assert error["errorCode"] == "REQUEST_VALIDATION_ERROR"
        assert error["errorDetails"][0]["loc"] == ["path", "n"]
        assert error["errorDetails"][0]["type"] == error_type
        assert upstream.requests == []
