"""The window's icons are the app's own Material Symbols (gui/symbols.py), never the
style's stock ones, which look different on every platform and unlike the rest."""
from __future__ import annotations

import re
from pathlib import Path

GUI = Path(__file__).resolve().parents[1] / "src" / "afterglow" / "gui"


def test_no_stock_icons_in_the_window():
    found = [f"{path.name}:{n}" for path in sorted(GUI.rglob("*.py"))
             for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
             if re.search(r"standardIcon|QIcon\.fromTheme", line)]
    assert found == []


def test_every_symbol_shipped_is_listed_in_its_notice():
    folder = GUI.parent / "symbols"
    notice = (folder / "NOTICE.md").read_text(encoding="utf-8")
    listed = set(re.search(r"Files: (.*?)\.\n", notice, re.S).group(1).replace("\n", " ")
                 .replace(" ", "").split(","))
    assert listed == {p.stem for p in folder.glob("*.svg")}
