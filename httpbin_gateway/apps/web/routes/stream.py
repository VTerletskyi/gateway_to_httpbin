"""``GET /stream/{n}`` — stream upstream ``/stream-bytes/{n}`` without buffering the body."""

from typing import Annotated, Final

from fastapi import APIRouter, Depends, Path
from fastapi.responses import StreamingResponse

from httpbin_gateway.apps.web.dependencies import get_gateway_service
from httpbin_gateway.apps.web.responses import UpstreamStreamingResponse
from httpbin_gateway.schemas import UPSTREAM_ERROR_RESPONSES, VALIDATION_ERROR_RESPONSES
from httpbin_gateway.services.gateway import HttpbinGatewayService

__all__ = ("MAX_STREAM_BYTES", "router")

MAX_STREAM_BYTES: Final = 100 * 1024
"""httpbin caps ``/stream-bytes`` at 100 KiB; larger values are rejected here, not truncated."""

router = APIRouter(tags=["httpbin"])


@router.get(
    "/stream/{n}",
    response_class=StreamingResponse,
    responses={
        200: {"content": {"application/octet-stream": {}}},
        **UPSTREAM_ERROR_RESPONSES,
        **VALIDATION_ERROR_RESPONSES,
    },
)
async def stream_bytes(
    n: Annotated[int, Path(ge=1, le=MAX_STREAM_BYTES)],
    service: Annotated[HttpbinGatewayService, Depends(get_gateway_service)],
) -> UpstreamStreamingResponse:
    """Upstream errors are answered as JSON: the status is checked before the first byte."""
    return UpstreamStreamingResponse(await service.stream(n))
