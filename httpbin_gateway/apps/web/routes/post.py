"""``POST /post`` — forward a JSON body to upstream ``/post``, return ``form`` + ``origin``."""

from typing import Annotated

from fastapi import APIRouter, Body, Depends

from httpbin_gateway.apps.web.dependencies import get_gateway_service
from httpbin_gateway.schemas import (
    UPSTREAM_ERROR_RESPONSES,
    VALIDATION_ERROR_RESPONSES,
    FiniteJsonValue,
    PostResponse,
)
from httpbin_gateway.services.gateway import HttpbinGatewayService

__all__ = ("router",)

router = APIRouter(tags=["httpbin"])


@router.post("/post", responses={**UPSTREAM_ERROR_RESPONSES, **VALIDATION_ERROR_RESPONSES})
async def post_json(
    body: Annotated[FiniteJsonValue, Body()],
    service: Annotated[HttpbinGatewayService, Depends(get_gateway_service)],
) -> PostResponse:
    """Any JSON value is accepted as the body: object, array or scalar (``NaN`` / ``Infinity``
    are rejected with 422)."""
    return await service.post(body)
