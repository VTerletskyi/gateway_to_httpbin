"""HTTP process: application factory and entry point."""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from datetime import UTC, datetime

import httpx
import uvicorn
from fastapi import FastAPI

from httpbin_gateway.apps.web.exception_handlers import register_exception_handlers
from httpbin_gateway.apps.web.middleware import RequestContextMiddleware
from httpbin_gateway.apps.web.routes import get, html, post, stream
from httpbin_gateway.httpbin.client import HttpbinClient, create_http_client
from httpbin_gateway.logging import setup_structlog
from httpbin_gateway.schemas import HealthcheckResponse
from httpbin_gateway.services.gateway import HttpbinGatewayService
from httpbin_gateway.settings import Settings

__all__ = ("create_app", "run")


async def _healthcheck() -> HealthcheckResponse:
    return HealthcheckResponse(status=True, timestamp=datetime.now(tz=UTC))


def create_app(
    settings: Settings,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> FastAPI:
    """Build the application.

    Args:
        settings: Settings of the process.
        transport: Upstream transport, for tests.
    """

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
        # One pooled client per process; closed after the server has drained.
        async with create_http_client(settings.upstream, transport) as http:
            app.state.gateway_service = HttpbinGatewayService(client=HttpbinClient(http))
            yield

    app = FastAPI(title="httpbin_gateway", lifespan=lifespan)
    register_exception_handlers(app)

    app.include_router(get.router, prefix=settings.web.root_path)
    app.include_router(post.router, prefix=settings.web.root_path)
    app.include_router(html.router, prefix=settings.web.root_path)
    app.include_router(stream.router, prefix=settings.web.root_path)

    app.add_api_route("/", _healthcheck, methods=["GET"], include_in_schema=False)
    app.add_api_route("/healthcheck", _healthcheck, methods=["GET"], tags=["health"])

    app.add_middleware(RequestContextMiddleware)
    return app


def run() -> None:
    """Console entry point ``web``."""
    settings = Settings()
    setup_structlog(level=settings.log.level, render_json=settings.log.render_json)
    uvicorn.run(
        create_app(settings),
        host=settings.web.host,
        port=settings.web.port,
        # uvicorn records propagate to the structlog root handler; the access log is
        # replaced by the ``request`` event of RequestContextMiddleware.
        log_config=None,
        access_log=False,
    )
