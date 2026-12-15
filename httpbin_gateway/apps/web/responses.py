"""Response classes of the web app."""

from fastapi.responses import StreamingResponse
from starlette.types import Receive, Scope, Send

from httpbin_gateway.services.gateway import ByteStream

__all__ = ("UpstreamStreamingResponse",)


class UpstreamStreamingResponse(StreamingResponse):
    """Streams an upstream body and always releases the upstream connection.

    Closing in the body generator is not enough: when the client is gone before the first chunk
    (the start message fails, or the disconnect listener cancels the stream), the generator never
    starts and its ``finally`` never runs. ``BackgroundTask`` does not help either, it only runs
    after a successful send.
    """

    def __init__(self, stream: ByteStream) -> None:
        super().__init__(stream.chunks, media_type=stream.media_type)
        self._close = stream.close

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        try:
            await super().__call__(scope, receive, send)
        finally:
            await self._close()
