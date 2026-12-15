"""Response models of the httpbin endpoints the gateway calls.

``extra="allow"`` keeps fields this gateway does not model, so ``/get`` can return the
upstream document unchanged apart from ``patched``.
"""

from pydantic import BaseModel, ConfigDict, Field, JsonValue

__all__ = ("HttpbinGetResponse", "HttpbinPostResponse")


class HttpbinGetResponse(BaseModel):
    """``GET /get``. A query key repeated in the request comes back as a list."""

    model_config = ConfigDict(extra="allow")

    args: dict[str, str | list[str]]
    headers: dict[str, str]
    origin: str
    url: str


class HttpbinPostResponse(BaseModel):
    """``POST /post``. A JSON request body is echoed in ``json``; ``form`` is for form data."""

    model_config = ConfigDict(extra="allow")

    json_body: JsonValue = Field(alias="json")
    origin: str
