"""Window text is plain ASCII: "..." on a button that opens a dialog, never the Unicode
ellipsis character, which sat beside "..." in the same windows. Every string literal of
the window's code is checked; docstrings and comments may use what they like, and the
one place that reads Qt's own elided text is allowed."""
from __future__ import annotations

import io
import tokenize
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src" / "afterglow"


def _strings_with_ellipsis(path: Path) -> list[str]:
    source = path.read_text(encoding="utf-8")
    lines = source.splitlines()
    found, previous = [], None
    for token in tokenize.generate_tokens(io.StringIO(source).readline):
        if token.type == tokenize.STRING and "…" in token.string:
            docstring = previous is None or previous.type in (
                tokenize.NEWLINE, tokenize.INDENT, tokenize.DEDENT, tokenize.NL)
            if not docstring and "endswith" not in lines[token.start[0] - 1]:
                found.append(f"{path.name}:{token.start[0]}")
        if token.type not in (tokenize.COMMENT, tokenize.NL):
            previous = token
    return found


def test_no_window_string_uses_the_ellipsis_character():
    found = []
    for path in [*sorted((SRC / "gui").glob("*.py")), SRC / "library.py"]:
        found += _strings_with_ellipsis(path)
    assert not found, found
