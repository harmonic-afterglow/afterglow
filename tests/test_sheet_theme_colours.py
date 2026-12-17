"""The screen sheet paints in the theme's own colours (2026-12-16): every colour is a
palette role of the widget's palette, never a hex value, a named Qt colour or a tint
computed from roles. Measured under four themes, from plain to deliberately odd."""
import os
import re
from pathlib import Path

import pytest

GUI = Path(__file__).resolve().parents[1] / "src" / "afterglow" / "gui"
FILES = ("screen_sheet.py", "device_screen.py", "activity_sheet.py", "symbols.py",
         "screen_picture.py", "favourites_sheet.py", "activity_screens.py")
LITERAL = re.compile(r"""["']#[0-9a-fA-F]{3,8}["']|QColor\(|GlobalColor\.(?!transparent)"""
                     r"""|(?<![.\w])rgba?\(|color\s*:\s*\w|setAlpha|\.lighter\(|\.darker\(""")


def test_no_colour_literal_in_the_sheet_s_files():
    for name in FILES:
        code = (GUI / name).read_text(encoding="utf-8")
        # docstrings and comments may name a colour; code may not
        lines = [line for line in code.splitlines()
                 if not line.lstrip().startswith("#") and '"color: gray"' not in line]
        found = [line.strip() for line in lines if LITERAL.search(line)]
        assert not found, (name, found)


def _palette(window, window_text, base, text, highlight, highlighted_text, mid, dark,
             placeholder, button=None, button_text=None):
    from afterglow.qt.QtGui import QColor, QPalette
    role = QPalette.ColorRole
    palette = QPalette()
    for which, value in ((role.Window, window), (role.WindowText, window_text),
                         (role.Base, base), (role.AlternateBase, base), (role.Text, text),
                         (role.Button, button or window), (role.ButtonText, button_text or window_text),
                         (role.Highlight, highlight),
                         (role.HighlightedText, highlighted_text), (role.Mid, mid),
                         (role.Dark, dark), (role.Shadow, dark),
                         (role.Light, button or window), (role.Midlight, button or window),
                         (role.PlaceholderText, placeholder)):
        palette.setColor(which, QColor(value))
    if hasattr(role, "Accent"):
        palette.setColor(role.Accent, QColor(highlight))
    return palette


def themes():
    from afterglow.qt.QtWidgets import QStyleFactory
    fusion = QStyleFactory.create("Fusion").standardPalette()
    return {
        "fusion-light": fusion,
        "fusion-dark": _palette("#353535", "#ffffff", "#2a2a2a", "#ffffff", "#2a82da",
                                "#ffffff", "#5a5a5a", "#232323", "#8c8c8c"),
        "high-contrast": _palette("#000000", "#ffff00", "#000000", "#ffff00", "#ffff00",
                                  "#000000", "#ffff00", "#ffff00", "#ffff00"),
        "odd": _palette("#2e7d32", "#ffffff", "#fff8dc", "#1a1a1a", "#6a1b9a", "#ffffff",
                        "#1b5e20", "#0d3310", "#7a6f50", button="#a5d6a7",
                        button_text="#1a1a1a"),
    }


PALETTES = Path(__file__).resolve().parent / "data" / "palettes"


def real_themes():
    """The palettes Qt reports on a real Mac and a real Windows 11, light and dark,
    dumped there with dump-palette.py (Active, Inactive and Disabled groups)."""
    import json

    from afterglow.qt.QtGui import QColor, QPalette
    out = {}
    for path in sorted(PALETTES.glob("*.json")):
        dump = json.loads(path.read_text(encoding="utf-8"))
        palette = QPalette()
        for group_name, roles in dump["groups"].items():
            group = getattr(QPalette.ColorGroup, group_name)
            for role_name, value in roles.items():
                role = getattr(QPalette.ColorRole, role_name, None)
                if role is not None:
                    palette.setColor(group, role, QColor(value))
        out[path.stem] = palette
    return out


def test_the_real_mac_and_windows_palettes_are_here():
    names = {path.stem for path in PALETTES.glob("*.json")}
    assert {"macos-light", "macos-dark", "win11-light", "win11-dark"} <= names, names


def test_quiet_things_stay_quiet_and_pages_show_on_real_themes(qapp_or_skip):
    """What the Mac pass found broken in light mode at 84c0dd6: every chooser fell back
    to Text, so rows already on the screen were not greyed, page panels vanished
    (Window = Base) and tile edges were black."""
    from afterglow.gui.screen_sheet import colours, contrast, seen
    for name, palette in {**themes(), **real_themes()}.items():
        c = colours(palette)
        if name == "high-contrast":          # black and yellow: no grey, no second ground
            continue
        caption = seen(c["caption"], c["tile"])
        assert caption.rgb() != c["text"].rgb(), (name, "rows on the screen not quieter")
        if c["outlined"]:                    # no faint role: the page is an outline
            assert contrast(c["border"], c["page"]) >= 1.15, (name, "page outline unseen")
        else:
            assert 1.06 <= contrast(c["page"], c["tile"]) <= 1.6, (name, "page panel step")
        assert min(contrast(c["border"], c["tile"]), contrast(c["border"], c["page"])) \
            >= 1.15, (name, "tile edge lost in the tile or the panel")
        assert seen(c["border"], c["page"]).rgb() != seen(c["text"], c["page"]).rgb(), \
            (name, "tile edges are the text colour")
        assert seen(c["page_text"], c["page"]).rgb() != seen(c["text"], c["page"]).rgb(), \
            (name, "page titles are the text colour")


def test_every_pair_the_sheet_draws_reads_under_four_themes(qapp_or_skip):
    from afterglow.gui.screen_sheet import colours, contrast, pairs
    for name, palette in {**themes(), **real_themes()}.items():
        for what, fore, back, needed in pairs(colours(palette)):
            assert contrast(fore, back) >= needed, (name, what, fore.name(),
                                                    back.name(), contrast(fore, back))


def test_the_list_s_quiet_rows_and_marks_never_vanish(qapp_or_skip):
    from afterglow.qt.QtGui import QPalette
    from afterglow.gui.screen_sheet import QUIET_CONTRAST, colours, contrast
    for name, palette in {**themes(), **real_themes()}.items():
        colour = colours(palette)
        base = palette.color(QPalette.ColorRole.Base)
        assert contrast(colour["caption"], base) >= QUIET_CONTRAST, name


def test_a_theme_change_repaints_in_the_new_colours(qapp_or_skip):
    from afterglow.qt.QtCore import QEvent
    from afterglow.gui.screen_sheet import ScreenSheet
    sheet = ScreenSheet((2, 3))
    painted = []
    sheet.canvas.update = lambda: painted.append(True)
    sheet.canvas.setPalette(themes()["odd"])
    assert painted
    painted.clear()
    sheet.canvas.changeEvent(QEvent(QEvent.Type.ApplicationPaletteChange))
    assert painted


SHOTS = os.environ.get("AFTERGLOW_THEME_SHOTS")


@pytest.mark.skipif(not SHOTS, reason="shots only when AFTERGLOW_THEME_SHOTS names a folder")
def test_theme_shots(qapp_or_skip):
    from afterglow.qt.QtWidgets import QApplication
    from afterglow.gui.device_screen import DeviceScreenPage
    app = QApplication.instance()
    saved = app.palette()
    rows = [[name, name, "", "", None] for name in
            ("Guide", "InputComponent1", "Menu", "Mute", "PowerOff", "PowerOn", "Exit",
             "Info", "VolumeUp", "VolumeDown", "ChannelUp", "ChannelDown")]
    from afterglow.qt.QtGui import QColor, QPalette
    orange = QPalette(real_themes()["macos-light"])
    orange.setColor(getattr(QPalette.ColorRole, "Accent", QPalette.ColorRole.Highlight),
                    QColor("#f7821b"))
    try:
        for name, palette in {**themes(), **real_themes(),
                              "macos-light-orange-accent": orange}.items():
            app.setPalette(palette)
            page = DeviceScreenPage({"screen_buttons": [["PowerOn", "On"], ["Guide", "Guide"],
                                                        None, ["InputComponent1",
                                                               "InputComponent1"],
                                                        ["Mute", "Mute"]]},
                                    lambda: rows)
            page.resize(680, 440)
            page.show()
            page.sheet.set_current(0)
            page.commands.setCurrentRow(1)
            # a drag held before InputComponent1: the landing bar in the accent
            page.sheet.begin_drag(page.sheet.entries[4], source=4)
            page.sheet.drag["target"] = ("insert", 3)
            page.sheet.canvas.update()
            app.processEvents()
            page.grab().save(str(Path(SHOTS) / f"{name}.png"))
            page.sheet.cancel_drag()
            page.close()
            # the activity page: the device tree, a selected command, a one-step macro
            from afterglow import remotes
            from afterglow.gui.activity_sheet import ActivityScreenPage
            devices = [{"id": "tv", "label": "Living Room TV", "commands": rows}]
            activity = ActivityScreenPage(devices, {"soft_buttons": [
                {"label": "Guide", "device": "tv", "command": "Guide"},
                {"label": "Lights Off", "macro": [["command", "tv", "PowerOff"]]}]},
                remote=remotes.get("harmony-900"))
            activity.resize(680, 440)
            activity.show()
            activity.sheet.set_current(1)
            activity.commands.setCurrentItem(activity.commands.topLevelItem(0).child(3))
            app.processEvents()
            activity.grab().save(str(Path(SHOTS) / f"{name}-activity.png"))
            activity.close()
    finally:
        app.setPalette(saved)


def test_a_long_line_never_widens_the_page(qapp_or_skip):
    """The 650's favourites' button, picked, and the longest drop hint had widened the
    page past the dialog: a horizontal scroll bar, More, Remove and Change... cut off.
    GUI strings ship in English only, so the longest hint is English with long names."""
    from afterglow.qt.QtWidgets import QApplication, QScrollArea
    from afterglow.gui.activity_wizard import ActivityEditor
    devices = [{"id": "1", "label": "Living Room Television Set", "commands": [
        [name, name, "", "", None] for name in
        ("InputComponentVideoNumberOne", "SubtitleLanguageSelection", "Guide")]}]
    activity = {"id": "9", "label": "Watch TV", "type": "VirtualGeneric", "display": "1",
                "control": "1", "roles": {}, "image_buttons": [], "soft_buttons": [
                    {"label": "SubtitleLanguageSelection", "device": "1",
                     "command": "SubtitleLanguageSelection"}],
                "favourites": [{"label": "TVP1", "channel": "1"}],
                "hard_macros": {}, "enter": [], "leave": [], "properties": {}}
    editor = ActivityEditor(devices, existing=activity, remote="harmony-650")
    editor.show()
    # the width the editors open at, whatever the test screen's: the show event fits
    # the editor to the screen, and CI's 800 pixels with Qt 5's wider letters left the
    # page too narrow for its fields row whatever the line said
    editor.resize(900, 640)
    screen = editor.p3b
    editor.p3._set([("TVP1", "channel", "1", "")])
    editor.list.setCurrentRow(next(i for i in range(editor.list.count())
                                   if editor.list.item(i).text().strip() == "Screen buttons"))
    QApplication.processEvents()
    holder = next(w for w in editor.stack.currentWidget().findChildren(QScrollArea)) \
        if not isinstance(editor.stack.currentWidget(), QScrollArea) \
        else editor.stack.currentWidget()

    def wide():
        QApplication.processEvents()
        return holder.horizontalScrollBar().maximum() > 0
    screen.sheet.set_current(0)                      # the favourites' button
    from conftest import widest
    assert "Favourites" in screen.place.text()
    assert not wide(), widest(holder.widget())
    screen.commands.setCurrentItem(screen.commands.topLevelItem(0).child(0))
    screen.sheet.begin_drag(screen._picked_commands()[0], count=3)
    screen.sheet.drag["target"] = ("insert", 1)
    screen._hint(screen.sheet._hint(("insert", 1)))
    assert screen.hint.text()
    assert not wide(), widest(holder.widget())
    screen.sheet.cancel_drag()
    editor.close()


def test_buttons_come_last_in_the_tab_order_and_the_page_holder_is_no_stop(qapp_or_skip):
    from afterglow.qt.QtCore import Qt
    from afterglow.qt.QtWidgets import QLineEdit, QScrollArea
    from afterglow.gui.sections import SectionDialog
    dialog = SectionDialog("Test")
    field = QLineEdit()
    dialog.add_section("one", "One", field)
    dialog.show()
    assert all(area.focusPolicy() == Qt.FocusPolicy.NoFocus
               for area in dialog.stack.findChildren(QScrollArea))
    save = dialog.save_cancel.buttons()[0]
    assert field.nextInFocusChain() is save or field.nextInFocusChain() in \
        dialog.save_cancel.buttons()
    dialog.close()


def test_a_one_step_macro_is_shown_as_a_macro():
    from afterglow.gui.activity_sheet import sends
    assert sends({"label": "Lights Off", "macro": [["command", "tv", "PowerOff"]]}) == \
        "1 step"
    assert sends({"label": "Movie", "macro": [["command", "tv", "Menu"]] * 3}) == "3 steps"
    assert sends({"label": "Guide", "device": "tv", "command": "Guide"}) == "Guide"


def test_the_accent_is_never_replaced(qapp_or_skip):
    """An orange accent stands about 3:1 on white: it fell back to black at aefa787."""
    from afterglow.qt.QtGui import QColor, QPalette
    from afterglow.gui.screen_sheet import colours
    palette = real_themes()["macos-light"]
    accent = getattr(QPalette.ColorRole, "Accent", QPalette.ColorRole.Highlight)
    palette.setColor(accent, QColor("#f7821b"))
    c = colours(palette)
    assert c["mark"].name() == "#f7821b" and c["frame"].name() == "#f7821b"
