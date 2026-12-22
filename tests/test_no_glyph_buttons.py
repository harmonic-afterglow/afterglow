"""A button says what it does in words or shows an icon from symbols/, never a bare
typed glyph - "<", ">", "...", "+", "x", an arrow character. The main window, and the
device and activity editors with every page shown, for each remote family's household.

The paged screen previews (screen_preview, device_screen, activity_buttons' pages,
activity_layouts_dialog) are being rebuilt elsewhere and are not walked here.
"""
from __future__ import annotations

import copy
import json
import re

import pytest

import projects

# a button text with no letter and no digit in it: a glyph, not a word
GLYPH = re.compile(r"^[^A-Za-z0-9]+$")
REMOTES = ("harmony-one", "harmony-650", "harmony-700", "harmony-900", "harmony-1100",
           "harmony-555")
# the paged previews, being rebuilt in their own worktree (see the module docstring)
NOT_HERE = ("ScreenPreview", "DeviceScreenPage", "ActivityLayoutsDialog", "_PreviewCell")


def _glyph_buttons(root) -> list[str]:
    from afterglow.qt.QtWidgets import QAbstractButton
    out = []
    for button in root.findChildren(QAbstractButton):
        owners, widget = [], button
        while widget is not None:
            owners.append(type(widget).__name__)
            widget = widget.parentWidget()
        # the paged previews; and a tab bar's own scroll arrows, which Qt draws itself
        if any(name in NOT_HERE for name in owners) or owners[1:2] == ["QTabBar"]:
            continue
        text = button.text().replace("&", "").strip()
        if text and GLYPH.match(text):
            out.append(f"{' < '.join(owners[:3])}: {text!r}")
        elif not text and button.icon().isNull() and type(button).__name__ in (
                "QPushButton", "QToolButton") and not button.toolTip():
            out.append(f"{' < '.join(owners[:3])}: no text, icon or tooltip")
    return out


def _every_page(editor) -> None:
    """Show each section of an editor once, so the buttons it makes on entering exist."""
    for row in range(editor.list.count()):
        editor.list.setCurrentRow(row)


@pytest.mark.parametrize("remote", REMOTES)
def test_no_button_is_a_bare_glyph(remote, qapp_or_skip, monkeypatch, tmp_path):
    from afterglow import remotes
    from afterglow.gui import usb_driver
    from afterglow.gui.activity_wizard import ActivityEditor
    from afterglow.gui.app import MainWindow
    from afterglow.gui.device_editor import DeviceEditor
    monkeypatch.setattr(usb_driver, "offer_before_operation", lambda *_a, **_k: None)
    project = projects.project_for(remote)
    profile = remotes.get(remote)
    found = []

    path = tmp_path / "p.json"
    path.write_text(json.dumps(project))
    window = MainWindow()
    window._load_project_file(str(path), rewrite=False)
    found += _glyph_buttons(window)

    for device in project["devices"]:
        editor = DeviceEditor([], existing=copy.deepcopy(device), project=project)
        _every_page(editor)
        found += _glyph_buttons(editor)
        editor.deleteLater()
    for activity in project.get("activities") or []:
        editor = ActivityEditor(project["devices"], existing=copy.deepcopy(activity),
                                remote=profile)
        _every_page(editor)
        found += _glyph_buttons(editor)
        editor.deleteLater()
    window.close()
    assert not sorted(set(found)), sorted(set(found))
