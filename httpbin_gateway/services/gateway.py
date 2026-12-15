"""Application service behind the four gateway endpoints."""

from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from dataclasses import dataclass
from typing import Final

from pydantic import JsonValue

from httpbin_gateway.httpbin.client import HttpbinClient
from httpbin_gateway.schemas import GetResponse, PostResponse
from httpbin_gateway.services.html import HtmlPatchService

__all__ = ("ByteStream", "HttpbinGatewayService")

_DEFAULT_STREAM_MEDIA_TYPE: Final = "application/octet-stream"


@dataclass(frozen=True, slots=True)
class ByteStream:
    """An upstream body that is still being received.

    ``close`` releases the upstream connection. It must be awaited whatever happens to
    ``chunks`` (fully read, abandoned, or never started); calling it twice is safe.
    """

    media_type: str
    chunks: AsyncIterator[bytes]
    close: Callable[[], Awaitable[None]]


class HttpbinGatewayService:
    """Calls httpbin and shapes its answers for the gateway API."""

    def __init__(self, *, client: HttpbinClient) -> None:
        self._client = client

    async def get(self, params: Sequence[tuple[str, str]]) -> GetResponse:
        """Upstream ``/get`` document with ``patched: true`` added."""
        upstream = await self._client.get(params)
        return GetResponse.model_validate(upstream.model_dump())

    async def post(self, body: JsonValue) -> PostResponse:
        """``form`` is the JSON body httpbin received, ``origin`` is the caller it saw.

        httpbin echoes a JSON body in ``json``; its own ``form`` field is only filled for
        form-encoded bodies, which cannot carry arbitrary JSON.
        """
        upstream = await self._client.post(body)
        return PostResponse(form=upstream.json_body, origin=upstream.origin)

    async def html(self) -> str:
        """Upstream ``/html`` with every word ``so`` replaced by ``#so#``."""
        return HtmlPatchService.mark_so(await self._client.html())

    async def stream(self, n: int) -> ByteStream:
        """Open upstream ``/stream-bytes/{n}``; its errors are raised before any byte is sent."""
        response = await self._client.open_stream(n)
        return ByteStream(
            media_type=response.headers.get("content-type", _DEFAULT_STREAM_MEDIA_TYPE),
            chunks=self._client.iter_stream(response),
            close=response.aclose,
        )
