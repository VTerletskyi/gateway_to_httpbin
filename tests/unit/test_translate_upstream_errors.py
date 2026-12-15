"""``translate_upstream_errors`` — each upstream failure maps to its own ``GatewayError``."""

import httpx
import pytest
from pydantic import BaseModel, ValidationError

from httpbin_gateway.exceptions import (
    GatewayError,
    UpstreamBadStatusError,
    UpstreamInvalidPayloadError,
    UpstreamTimeoutError,
    UpstreamUnavailableError,
)
from httpbin_gateway.httpbin.client import translate_upstream_errors

_REQUEST = httpx.Request("GET", "http://upstream.test/get")


class _Model(BaseModel):
    value: int


def _validation_error() -> ValidationError:
    try:
        _Model.model_validate({"value": "x"})
    except ValidationError as exc:
        return exc
    raise AssertionError("unreachable")


@pytest.mark.parametrize(
    ("raised", "expected"),
    [
        (httpx.ConnectTimeout("t", request=_REQUEST), UpstreamTimeoutError),
        (httpx.ReadTimeout("t", request=_REQUEST), UpstreamTimeoutError),
        (httpx.PoolTimeout("t", request=_REQUEST), UpstreamTimeoutError),
        (httpx.ConnectError("refused", request=_REQUEST), UpstreamUnavailableError),
        (httpx.RemoteProtocolError("reset", request=_REQUEST), UpstreamUnavailableError),
        (httpx.ReadError("eof", request=_REQUEST), UpstreamUnavailableError),
        (
            httpx.HTTPStatusError(
                "500", request=_REQUEST, response=httpx.Response(500, request=_REQUEST)
            ),
            UpstreamBadStatusError,
        ),
        (httpx.DecodingError("bad gzip", request=_REQUEST), UpstreamInvalidPayloadError),
        (_validation_error(), UpstreamInvalidPayloadError),
    ],
)
async def test_maps_failure(raised: Exception, expected: type[GatewayError]) -> None:
    with pytest.raises(expected) as exc_info:
        async with translate_upstream_errors("/get"):
            raise raised

    assert exc_info.value.__cause__ is raised


async def test_other_errors_pass_through() -> None:
    with pytest.raises(KeyError):
        async with translate_upstream_errors("/get"):
            raise KeyError("bug")


def test_error_codes_are_unique() -> None:
    classes = [
        UpstreamBadStatusError,
        UpstreamInvalidPayloadError,
        UpstreamTimeoutError,
        UpstreamUnavailableError,
    ]
    assert len({cls.error_code for cls in classes}) == len(classes)
    assert all(cls.status_code != 500 for cls in classes)
