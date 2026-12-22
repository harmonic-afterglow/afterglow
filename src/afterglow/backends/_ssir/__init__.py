"""The SsIr family's shared code: the recorded-sequence IR store (`SsIr.bin`) the Harmony
1100 (backend harmony_pk) and the Harmony 1000 (harmony_1000) both play.

One text in `shared/` - source, not a package - run in each member's own package by a
module of the same name (`share(globals(), "ssir_sequence")`), so the shared code's
`from . import NAME` is that member's name. As `_gspm/`: not a backend, and gone with its
last member (tests/test_removability.py).
"""
from __future__ import annotations

from pathlib import Path

_CODE: dict[str, object] = {}


def share(namespace: dict, name: str) -> None:
    """Run the family's module ``name`` in a member's module ``namespace``."""
    code = _CODE.get(name)
    if code is None:
        path = Path(__file__).with_name("shared") / f"{name}.py"
        code = _CODE[name] = compile(path.read_text("utf-8"), str(path), "exec",
                                     dont_inherit=True)
    exec(code, namespace)
