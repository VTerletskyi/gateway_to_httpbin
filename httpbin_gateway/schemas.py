"""Request and response models of the gateway API."""

import math
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, JsonValue
from pydantic.alias_generators import to_camel

from httpbin_gateway.httpbin.schemas import HttpbinGetResponse

__all__ = (
    "UPSTREAM_ERROR_RESPONSES",
    "VALIDATION_ERROR_RESPONSES",
    "ErrorBodySchema",
    "ErrorResponse",
    "FiniteJsonValue",
    "GetResponse",
    "HealthcheckResponse",
    "PostResponse",
)


def _ensure_finite(value: JsonValue) -> JsonValue:
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError("NaN and Infinity are not valid JSON numbers")
    if isinstance(value, dict):
        for item in value.values():
            _ensure_finite(item)
    elif isinstance(value, list):
        for item in value:
            _ensure_finite(item)
    return value


FiniteJsonValue = Annotated[JsonValue, AfterValidator(_ensure_finite)]
"""Any JSON value except ``NaN`` / ``Infinity``: the request parser accepts them, but they
are not JSON and cannot be sent upstream."""


class GetResponse(HttpbinGetResponse):
    """httpbin ``/get`` document plus the gateway marker."""

    patched: Literal[True] = True


class PostResponse(BaseModel):
    """What was sent (``form``) and who sent it (``origin``), as seen by httpbin."""

    form: JsonValue
    origin: str


class HealthcheckResponse(BaseModel):
    status: bool
    timestamp: datetime


class ErrorBodySchema(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)

    error_code: str
    error_message: str
    error_details: list[Any] | None = None
    trace_id: str | None = None
    """The request id of the failed request (``X-Request-ID``)."""

    timestamp: datetime


class ErrorResponse(BaseModel):
    """Error envelope: ``{"error": {"errorCode", "errorMessage", ...}}``."""

    error: ErrorBodySchema


UPSTREAM_ERROR_RESPONSES: dict[int | str, dict[str, Any]] = {
    502: {"model": ErrorResponse, "description": "Upstream error status or unexpected payload"},
    503: {"model": ErrorResponse, "description": "Upstream unavailable"},
    504: {"model": ErrorResponse, "description": "Upstream timeout"},
}
"""OpenAPI documentation of the errors every proxied endpoint can return."""

VALIDATION_ERROR_RESPONSES: dict[int | str, dict[str, Any]] = {
    422: {"model": ErrorResponse, "description": "Invalid path parameter or body"},
}
"""Replaces FastAPI's default 422 schema, which is not what the gateway returns."""
