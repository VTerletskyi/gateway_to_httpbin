"""Typed application settings — Pydantic v2 BaseSettings with nested models.

Nested fields are set with ``__`` as the delimiter, e.g.
``UPSTREAM__BASE_URL=http://localhost:8080`` or ``WEB__PORT=9000``.
"""

from pydantic import BaseModel, HttpUrl
from pydantic_settings import BaseSettings, SettingsConfigDict

__all__ = ("LogSettings", "Settings", "UpstreamSettings", "WebSettings")


class WebSettings(BaseModel):
    """Inbound HTTP server."""

    host: str = "0.0.0.0"
    port: int = 8000
    root_path: str = ""
    """Prefix for every gateway route; empty serves them at ``/get``, ``/post``, ..."""


class UpstreamSettings(BaseModel):
    """Outbound httpbin."""

    base_url: HttpUrl = HttpUrl("http://httpbin:80")
    """Default is the httpbin service from ``docker-compose.yml``."""

    connect_timeout_s: float = 3.0
    request_timeout_s: float = 10.0
    """Read / write / pool timeout. For ``/stream`` it bounds the pause between two chunks,
    not the whole transfer."""


class LogSettings(BaseModel):
    """structlog output."""

    level: str = "INFO"
    render_json: bool = True
    """``False`` renders human-readable console lines for local development."""


class Settings(BaseSettings):
    """Process settings, read from the environment and an optional ``.env`` file."""

    model_config = SettingsConfigDict(env_file=".env", env_nested_delimiter="__", extra="ignore")

    web: WebSettings = WebSettings()
    upstream: UpstreamSettings = UpstreamSettings()
    log: LogSettings = LogSettings()
