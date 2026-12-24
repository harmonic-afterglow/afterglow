"""What the status bar says is one short sentence: no folders or file paths, no list
of events joined by ';'. Details go to the log. A long message still has the strip
to itself while it shows (test_choosing_made_plain)."""
from __future__ import annotations

import ast
from pathlib import Path

import pytest

GUI = Path(__file__).resolve().parents[1] / "src" / "afterglow" / "gui"
# names that hold a path or an exception's text, which may hold one
PATHLIKE = {"path", "folder", "target", "exc", "e", "error", "source", "directory"}


def _messages():
    for file in sorted(GUI.glob("*.py")):
        tree = ast.parse(file.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                    and node.func.attr == "showMessage" and node.args):
                yield f"{file.name}:{node.lineno}", node.args[0]


def test_there_are_messages_to_check():
    assert len(list(_messages())) >= 6


@pytest.mark.parametrize("where, text", list(_messages()), ids=lambda v: v
                         if isinstance(v, str) else "")
def test_a_status_message_names_no_path_and_joins_no_list(where, text):
    if isinstance(text, ast.Name):
        # the bar's own pass-through, and the start's sentence (tested below)
        assert (where.split(":")[0], text.id) in {("status_bar.py", "text"),
                                                  ("app.py", "said")}, where
        return
    for node in ast.walk(text):
        if isinstance(node, ast.FormattedValue):
            value = node.value
            # a file's name is fine; the path or an exception's words are not
            if isinstance(value, ast.Attribute) and value.attr == "name":
                continue
            assert not (isinstance(value, ast.Name) and value.id in PATHLIKE), where
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) \
                and node.func.attr == "join":
            pytest.fail(f"{where}: a joined list")
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            assert ";" not in node.value, where
            assert node.value.isascii(), where


@pytest.mark.parametrize("adopted, said", [
    ({}, ""),
    ({"themes": ["copied the example theme in /a/b/harmony-one/Example",
                 "copied the example theme in /a/b/harmony-900/Example"]},
     "Example themes copied"),
    ({"themes": ["updated the example theme in /a/Example"]}, "Example themes updated"),
    ({"themes": ["copied the example theme in /a", "could not copy the example theme to "
                 "/b: denied"]}, "An example theme could not be copied - Help > Show log file says why"),
    ({"library": ["moved 3 library files from /old to /new"],
      "themes": ["copied the example theme in /a"]},
     "Library brought over from an earlier version - Help > Show log file lists it"),
])
def test_the_start_is_said_in_one_sentence(adopted, said):
    from afterglow.gui.app import start_summary
    assert start_summary(adopted) == said
    assert "/" not in said and ";" not in said and len(said) <= 80


def test_a_field_gives_way_in_a_narrow_window(qapp_or_skip):
    """Qt 5's wider letters made the strip's fields, at their full widths, wider than an
    800-pixel screen: a field asks its own width but takes a few letters' if it must."""
    from afterglow.gui.status_bar import _Field, _field
    field = _field("tip")
    field.setText("harmony-1100-household-and-more.json")
    assert isinstance(field, _Field)
    assert field.minimumSizeHint().width() <= _Field.LEAST < field.sizeHint().width()
    field.resize(60, field.sizeHint().height())
    field.grab()                              # paints cut, without an error


def test_the_strip_fits_a_narrow_window(qapp_or_skip):
    from afterglow.gui.status_bar import ProjectStatusBar
    bar = ProjectStatusBar()
    for field in (bar.contents, bar.file, bar.remote):
        field.setText("A long enough text to need a good part of the strip " * 2)
    bar.saved.setText("Unsaved changes")
    assert bar.minimumSizeHint().width() < 600


def test_a_message_set_before_the_window_shows_hides_the_fields_under_it(qapp_or_skip):
    """What the start did is said before the window is on screen; Qt then left the counts
    drawn over it, which long texts showed."""
    from afterglow.gui.status_bar import ProjectStatusBar
    bar = ProjectStatusBar()
    bar.resize(900, 30)
    bar.showMessage("Example themes copied", 15000)
    bar.show()
    try:
        qapp_or_skip.processEvents()
        assert bar.currentMessage() == "Example themes copied"
        assert not any(field.isVisible() for field in (bar.contents, bar.file, bar.remote))
        bar.clearMessage()
        assert all(field.isVisible() for field in (bar.contents, bar.file, bar.remote))
    finally:
        bar.close()
