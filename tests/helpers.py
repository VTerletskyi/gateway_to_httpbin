"""Test helpers shared across modules (fixtures live in ``conftest.py``)."""

from collections.abc import Awaitable, Callable

import httpx

UPSTREAM_URL = "http://upstream.test"

UpstreamHandler = Callable[[httpx.Request], httpx.Response | Awaitable[httpx.Response]]


class UpstreamStub:
    """Plays httpbin. Tests replace ``handler``; every request reaching it is recorded."""

    def __init__(self) -> None:
        self.handler: UpstreamHandler = lambda _request: httpx.Response(404)
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response | Awaitable[httpx.Response]:
        self.requests.append(request)
        return self.handler(request)
