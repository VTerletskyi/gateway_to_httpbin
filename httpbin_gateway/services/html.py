"""HTML rewriting."""

import re
from typing import Final

__all__ = ("HtmlPatchService",)

_WORD_SO: Final = re.compile(r"\bso\b")
"""Whole word ``so``, case-sensitive: ``also`` and ``So`` are left alone."""


class HtmlPatchService:
    """Domain service for rewriting upstream HTML."""

    @staticmethod
    def mark_so(html: str) -> str:
        """Wrap every whole word ``so`` in ``#``: ``so`` → ``#so#``.

        The document is a few KB, so a single compiled regex pass in the event loop costs
        microseconds and does not need a thread.
        """
        return _WORD_SO.sub(r"#\g<0>#", html)
