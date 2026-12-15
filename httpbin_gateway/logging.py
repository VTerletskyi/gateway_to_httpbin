"""structlog configuration — one JSON (or console) line per event on stdout.

Request-scoped fields (``request_id``, ``method``, ``path``) are bound by
``RequestContextMiddleware`` into ``structlog.contextvars`` and merged into every event.
Records from stdlib loggers (uvicorn) go through the same renderer.
"""

import logging
import sys
from typing import Any, Final

import structlog

__all__ = ("setup_structlog",)

_NOISY_LOGGERS: Final = ("httpx", "httpcore")


def setup_structlog(*, level: str = "INFO", render_json: bool = True) -> None:
    """Configure structlog and the stdlib root logger process-wide.

    Idempotent — safe to call more than once.

    Args:
        level: Root log level name, e.g. ``"INFO"``.
        render_json: ``True`` → single-line JSON, ``False`` → coloured console output.
    """
    renderer: Any = (
        structlog.processors.JSONRenderer()
        if render_json
        else structlog.dev.ConsoleRenderer(colors=True)
    )
    shared_processors: list[Any] = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_log_level,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
    ]

    structlog.configure(
        processors=[
            *shared_processors,
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=True,
    )

    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(
        structlog.stdlib.ProcessorFormatter(
            processor=renderer,
            foreign_pre_chain=shared_processors,
        )
    )

    root_logger = logging.getLogger()
    root_logger.handlers = [handler]
    root_logger.setLevel(level.upper())
    # httpx logs every request at INFO; ``httpbin.response`` already covers it with the request id.
    for name in _NOISY_LOGGERS:
        logging.getLogger(name).setLevel(logging.WARNING)
