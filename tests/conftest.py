"""Shared fixtures: a fresh app per test whose upstream is an in-memory ``httpx.MockTransport``."""

from collections.abc import AsyncIterator, Iterator

import httpx
import pytest
import structlog
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from httpbin_gateway.apps.web.app import create_app
from httpbin_gateway.settings import Settings, UpstreamSettings
from tests.helpers import UPSTREAM_URL, UpstreamStub


@pytest.fixture(autouse=True)
def _reset_structlog() -> Iterator[None]:
    """No contextvars or cached logger config leak between tests."""
    structlog.contextvars.clear_contextvars()
    structlog.reset_defaults()
    yield
    structlog.contextvars.clear_contextvars()


@pytest.fixture
def settings() -> Settings:
    return Settings(_env_file=None, upstream=UpstreamSettings(base_url=UPSTREAM_URL))  # type: ignore[call-arg]


@pytest.fixture
def upstream() -> UpstreamStub:
    return UpstreamStub()


@pytest.fixture
async def app(settings: Settings, upstream: UpstreamStub) -> AsyncIterator[FastAPI]:
    """App with its lifespan entered; ``ASGITransport`` does not run the lifespan itself."""
    application = create_app(settings, transport=httpx.MockTransport(upstream))
    async with application.router.lifespan_context(application):
        yield application


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[AsyncClient]:
    """``raise_app_exceptions=False`` lets the catch-all 500 handler answer instead of raising."""
    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://testserver") as ac:
        yield ac
