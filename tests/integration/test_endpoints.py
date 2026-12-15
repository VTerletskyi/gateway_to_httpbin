"""``/get``, ``/post``, ``/html`` and the error envelope, through the whole app."""

import json
import socket

import httpx
import pytest
from httpx import ASGITransport, AsyncClient

from httpbin_gateway.apps.web.app import create_app
from httpbin_gateway.settings import Settings, UpstreamSettings
from tests.helpers import UpstreamStub

_GET_DOCUMENT = {
    "args": {"foo": ["bar", "baz"], "x": "1"},
    "headers": {"Host": "upstream.test"},
    "origin": "10.0.0.1",
    "url": "http://upstream.test/get?foo=bar&foo=baz&x=1",
}


def _closed_port() -> int:
    """A port that was just free: connecting to it is refused, not filtered."""
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class TestGet:
    async def test_forwards_query_and_adds_patched(
        self, client: AsyncClient, upstream: UpstreamStub
    ) -> None:
        upstream.handler = lambda _request: httpx.Response(200, json=_GET_DOCUMENT)

        response = await client.get("/get?foo=bar&foo=baz&x=1")

        assert response.status_code == 200
        assert response.headers["content-type"] == "application/json"
        assert response.json() == {**_GET_DOCUMENT, "patched": True}
        assert upstream.requests[0].url.path == "/get"
        assert upstream.requests[0].url.params.multi_items() == [
            ("foo", "bar"),
            ("foo", "baz"),
            ("x", "1"),
        ]

    async def test_keeps_fields_it_does_not_model(
        self, client: AsyncClient, upstream: UpstreamStub
    ) -> None:
        upstream.handler = lambda _request: httpx.Response(
            200, json={**_GET_DOCUMENT, "extra": {"a": 1}}
        )

        response = await client.get("/get")

        assert response.json()["extra"] == {"a": 1}
        assert response.json()["patched"] is True


class TestPost:
    async def test_returns_sent_body_as_form_and_origin(
        self, client: AsyncClient, upstream: UpstreamStub
    ) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            sent = json.loads(request.content)
            return httpx.Response(
                200, json={"json": sent, "form": {}, "origin": "10.0.0.1", "data": "..."}
            )

        upstream.handler = handler
        body = {"name": "gateway", "nested": {"list": [1, 2, None]}}

        response = await client.post("/post", json=body)

        assert response.status_code == 200
        assert response.json() == {"form": body, "origin": "10.0.0.1"}
        assert upstream.requests[0].headers["content-type"] == "application/json"

    async def test_accepts_any_json_value(
        self, client: AsyncClient, upstream: UpstreamStub
    ) -> None:
        upstream.handler = lambda request: httpx.Response(
            200, json={"json": json.loads(request.content), "origin": "10.0.0.1"}
        )

        response = await client.post("/post", json=[1, "two", {"three": 3}])

        assert response.json()["form"] == [1, "two", {"three": 3}]

    @pytest.mark.parametrize("raw", [b'{"a": NaN}', b"[1, Infinity]", b'{"a": {"b": [-Infinity]}}'])
    async def test_rejects_non_finite_numbers(
        self, client: AsyncClient, upstream: UpstreamStub, raw: bytes
    ) -> None:
        response = await client.post(
            "/post", content=raw, headers={"content-type": "application/json"}
        )

        assert response.status_code == 422
        error = response.json()["error"]
        assert error["errorCode"] == "REQUEST_VALIDATION_ERROR"
        assert error["errorDetails"][0]["type"] == "value_error"
        assert "NaN and Infinity" in error["errorDetails"][0]["msg"]
        assert upstream.requests == []

    async def test_rejects_invalid_json(self, client: AsyncClient, upstream: UpstreamStub) -> None:
        response = await client.post(
            "/post", content=b"{not json", headers={"content-type": "application/json"}
        )

        assert response.status_code == 422
        error = response.json()["error"]
        assert error["errorCode"] == "REQUEST_VALIDATION_ERROR"
        assert error["errorDetails"][0]["type"] == "json_invalid"
        assert error["errorDetails"][0]["loc"][0] == "body"
        assert upstream.requests == []


class TestHtml:
    async def test_marks_so_and_returns_html(
        self, client: AsyncClient, upstream: UpstreamStub
    ) -> None:
        upstream.handler = lambda _request: httpx.Response(
            200,
            text="<html><body><p>So it was so, and also so.</p></body></html>",
            headers={"content-type": "text/html; charset=utf-8"},
        )

        response = await client.get("/html")

        assert response.status_code == 200
        assert response.headers["content-type"] == "text/html; charset=utf-8"
        assert response.text == "<html><body><p>So it was #so#, and also #so#.</p></body></html>"


class TestUpstreamFailures:
    async def test_unreachable_upstream_is_503(
        self, client: AsyncClient, upstream: UpstreamStub
    ) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("connection refused", request=request)

        upstream.handler = handler

        response = await client.get("/get")

        assert response.status_code == 503
        error = response.json()["error"]
        assert error["errorCode"] == "UPSTREAM_UNAVAILABLE"
        assert error["errorMessage"] == "Upstream is unavailable"
        assert error["traceId"] == response.headers["x-request-id"]
        assert "timestamp" in error

    async def test_timeout_is_504(self, client: AsyncClient, upstream: UpstreamStub) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ReadTimeout("timed out", request=request)

        upstream.handler = handler

        response = await client.get("/html")

        assert response.status_code == 504
        assert response.json()["error"]["errorCode"] == "UPSTREAM_TIMEOUT"

    async def test_upstream_5xx_is_502(self, client: AsyncClient, upstream: UpstreamStub) -> None:
        upstream.handler = lambda _request: httpx.Response(500, text="upstream secret trace")

        response = await client.post("/post", json={"a": 1})

        assert response.status_code == 502
        assert response.json()["error"]["errorCode"] == "UPSTREAM_BAD_STATUS"
        assert "secret" not in response.text

    async def test_broken_content_encoding_is_502(
        self, client: AsyncClient, upstream: UpstreamStub
    ) -> None:
        upstream.handler = lambda _request: httpx.Response(
            200,
            content=b"not gzip at all",
            headers={"content-type": "application/json", "content-encoding": "gzip"},
        )

        response = await client.get("/get")

        assert response.status_code == 502
        assert response.json()["error"]["errorCode"] == "UPSTREAM_INVALID_PAYLOAD"

    async def test_unexpected_payload_is_502(
        self, client: AsyncClient, upstream: UpstreamStub
    ) -> None:
        upstream.handler = lambda _request: httpx.Response(200, json={"unexpected": True})

        response = await client.get("/get")

        assert response.status_code == 502
        assert response.json()["error"]["errorCode"] == "UPSTREAM_INVALID_PAYLOAD"

    async def test_real_refused_connection_is_503(self) -> None:
        """No mock: a closed local port, the way a stopped httpbin container looks."""
        settings = Settings(
            _env_file=None, upstream=UpstreamSettings(base_url=f"http://127.0.0.1:{_closed_port()}")
        )  # type: ignore[call-arg]
        app = create_app(settings)
        async with (
            app.router.lifespan_context(app),
            AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client,
        ):
            response = await client.get("/get")

        assert response.status_code == 503
        assert response.json()["error"]["errorCode"] == "UPSTREAM_UNAVAILABLE"


class TestRequestId:
    async def test_inbound_id_is_echoed_and_forwarded(
        self, client: AsyncClient, upstream: UpstreamStub
    ) -> None:
        upstream.handler = lambda _request: httpx.Response(200, json=_GET_DOCUMENT)

        response = await client.get("/get", headers={"X-Request-ID": "abc-123"})

        assert response.headers["x-request-id"] == "abc-123"
        assert upstream.requests[0].headers["x-request-id"] == "abc-123"

    async def test_unsafe_inbound_id_is_replaced(
        self, client: AsyncClient, upstream: UpstreamStub
    ) -> None:
        upstream.handler = lambda _request: httpx.Response(200, json=_GET_DOCUMENT)

        response = await client.get("/get", headers={"X-Request-ID": "bad id\twith spaces"})

        request_id = response.headers["x-request-id"]
        assert request_id != "bad id\twith spaces"
        assert len(request_id) == 32
        assert upstream.requests[0].headers["x-request-id"] == request_id


class TestRouting:
    async def test_unknown_path_uses_envelope(self, client: AsyncClient) -> None:
        response = await client.get("/nope")

        assert response.status_code == 404
        assert response.json()["error"]["errorCode"] == "NOT_FOUND"

    async def test_healthcheck(self, client: AsyncClient) -> None:
        response = await client.get("/healthcheck")

        assert response.status_code == 200
        assert response.json()["status"] is True


class TestInternalError:
    async def test_own_bug_is_500_with_envelope(
        self, client: AsyncClient, upstream: UpstreamStub
    ) -> None:
        def handler(_request: httpx.Request) -> httpx.Response:
            raise RuntimeError("bug, not an upstream failure")

        upstream.handler = handler

        response = await client.get("/get", headers={"X-Request-ID": "bug-1"})

        assert response.status_code == 500
        assert response.json()["error"]["errorCode"] == "INTERNAL_ERROR"
        assert response.json()["error"]["traceId"] == "bug-1"
        assert response.headers["x-request-id"] == "bug-1"
        assert "bug, not" not in response.text
