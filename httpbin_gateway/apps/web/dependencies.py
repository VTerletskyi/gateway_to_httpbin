"""FastAPI dependencies that hand out the singletons the lifespan put on ``app.state``."""

from fastapi import Request

from httpbin_gateway.services.gateway import HttpbinGatewayService

__all__ = ("get_gateway_service",)


def get_gateway_service(request: Request) -> HttpbinGatewayService:
    service: HttpbinGatewayService = request.app.state.gateway_service
    return service
