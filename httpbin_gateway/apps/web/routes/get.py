"""``GET /get`` — upstream ``/get`` with the same query string, plus ``patched: true``."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request

from httpbin_gateway.apps.web.dependencies import get_gateway_service
from httpbin_gateway.schemas import UPSTREAM_ERROR_RESPONSES, GetResponse
from httpbin_gateway.services.gateway import HttpbinGatewayService

__all__ = ("router",)

router = APIRouter(tags=["httpbin"])


@router.get("/get", responses=UPSTREAM_ERROR_RESPONSES)
async def get_json(
    request: Request,
    service: Annotated[HttpbinGatewayService, Depends(get_gateway_service)],
) -> GetResponse:
    """Query parameters are forwarded as received, repeated keys included."""
    return await service.get(request.query_params.multi_items())
