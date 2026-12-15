"""The screen sheet paints in the theme's own colours (2026-12-16): every colour is a
palette role of the widget's palette, never a hex value, a named Qt colour or a tint
computed from roles. Measured under four themes, from plain to deliberately odd."""
import os
import re
from pathlib import Path

import pytest

GUI = Path(__file__).resolve().parents[1] / "src" / "afterglow" / "gui"
FILES = ("screen_sheet.py", "device_screen.py", "activity_sheet.py", "symbols.py")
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


def test_every_pair_the_sheet_draws_reads_under_four_themes(qapp_or_skip):
    from afterglow.gui.screen_sheet import colours, contrast, pairs
    for name, palette in themes().items():
        for what, fore, back, needed in pairs(colours(palette)):
            assert contrast(fore, back) >= needed, (name, what, fore.name(),
                                                    back.name(), contrast(fore, back))


def test_the_list_s_quiet_rows_and_marks_read_under_four_themes(qapp_or_skip):
    from afterglow.qt.QtGui import QPalette
    from afterglow.gui.screen_sheet import TEXT_CONTRAST, colours, contrast
    for name, palette in themes().items():
        colour = colours(palette)
        base = palette.color(QPalette.ColorRole.Base)
        assert contrast(colour["caption"], base) >= TEXT_CONTRAST, name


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
    try:
        for name, palette in themes().items():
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
            app.processEvents()
            page.grab().save(str(Path(SHOTS) / f"{name}.png"))
            page.close()
    finally:
        app.setPalette(saved)
