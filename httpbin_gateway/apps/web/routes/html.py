"""``GET /html`` — upstream ``/html`` with every word ``so`` replaced by ``#so#``."""

from typing import Annotated

from fastapi import APIRouter, Depends
from fastapi.responses import HTMLResponse

from httpbin_gateway.apps.web.dependencies import get_gateway_service
from httpbin_gateway.schemas import UPSTREAM_ERROR_RESPONSES
from httpbin_gateway.services.gateway import HttpbinGatewayService

__all__ = ("router",)

router = APIRouter(tags=["httpbin"])


@router.get("/html", response_class=HTMLResponse, responses=UPSTREAM_ERROR_RESPONSES)
async def get_html(
    service: Annotated[HttpbinGatewayService, Depends(get_gateway_service)],
) -> HTMLResponse:
    return HTMLResponse(content=await service.html())
