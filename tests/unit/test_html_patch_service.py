"""``HtmlPatchService.mark_so`` — whole word, case-sensitive."""

import pytest

from httpbin_gateway.services.html import HtmlPatchService


@pytest.mark.parametrize(
    ("html", "expected"),
    [
        ("so", "#so#"),
        ("and so on", "and #so# on"),
        ("so, so. (so)", "#so#, #so#. (#so#)"),
        ("<p>so</p>", "<p>#so#</p>"),
        ("so\nso", "#so#\n#so#"),
    ],
)
def test_marks_whole_word(html: str, expected: str) -> None:
    assert HtmlPatchService.mark_so(html) == expected


@pytest.mark.parametrize("html", ["also", "soon", "isomorphic", "So", "SO", "so_called"])
def test_leaves_other_words(html: str) -> None:
    assert HtmlPatchService.mark_so(html) == html
