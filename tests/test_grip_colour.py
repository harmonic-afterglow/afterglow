"""Drag grips are drawn from the palette in use: they read on light and dark themes,
follow a theme changed while the window is open, and stand out a little more on the row
under the pointer. They were the Mid role (or a fixed grey) baked into a pixmap once,
near-black on a dark theme."""
from __future__ import annotations

from pathlib import Path

import pytest

THEMES = {"white": ("#ffffff", "#000000"), "windows light": ("#ffffff", "#000000"),
          "Fusion dark": ("#2d2d2d", "#ffffff"), "Breeze dark": ("#232629", "#fcfcfc"),
          "near-black": ("#121212", "#e0e0e0"), "grey light": ("#f0f0f0", "#202020")}


def _palette(base, text, mid=None):
    from afterglow.qt.QtGui import QColor, QPalette
    palette = QPalette()
    for group in (QPalette.ColorGroup.Active, QPalette.ColorGroup.Inactive):
        palette.setColor(group, QPalette.ColorRole.Base, QColor(base))
        palette.setColor(group, QPalette.ColorRole.Window, QColor(base))
        palette.setColor(group, QPalette.ColorRole.Text, QColor(text))
        palette.setColor(group, QPalette.ColorRole.WindowText, QColor(text))
        if mid:
            palette.setColor(group, QPalette.ColorRole.Mid, QColor(mid))
    return palette


@pytest.mark.parametrize("theme", sorted(THEMES))
def test_a_grip_reads_against_the_background_and_more_so_under_the_pointer(
        qapp_or_skip, theme):
    from afterglow.gui.drag_rows import GRIP_CONTRAST, contrast, grip_colour
    from afterglow.qt.QtGui import QColor
    base, text = THEMES[theme]
    palette = _palette(base, text)
    plain, strong = grip_colour(palette), grip_colour(palette, strong=True)
    assert contrast(plain, QColor(base)) >= GRIP_CONTRAST
    assert contrast(strong, QColor(base)) > contrast(plain, QColor(base))
    # and still quieter than the text itself
    assert contrast(plain, QColor(base)) < contrast(QColor(text), QColor(base))


def test_a_card_s_grip_follows_a_palette_change_and_the_row_hover(qapp_or_skip):
    import projects
    from afterglow.gui import tabs
    from afterglow.gui.drag_rows import Grip, grip_colour
    project = projects.project_for("harmony-650")
    card = tabs.DeviceCard(project["devices"][0], lambda *a: None, lambda *a: None)
    grip = card.findChild(Grip)
    assert grip is not None
    light, dark = _palette(*THEMES["white"]), _palette(*THEMES["Fusion dark"],
                                                       mid="#1b1b1b")
    card.setPalette(light)
    assert grip.colour() == grip_colour(light)
    card.setPalette(dark)                    # as a theme change while the app runs
    assert grip.colour() == grip_colour(dark)
    card.hovered = True
    assert grip.colour() == grip_colour(dark, strong=True)


def test_the_row_header_grip_is_drawn_in_the_application_s_palette(qapp_or_skip):
    from afterglow.gui.drag_rows import grip_colour, grip_icon
    from afterglow.qt.QtGui import QGuiApplication
    from afterglow.qt.QtCore import QSize
    before = QGuiApplication.palette()
    try:
        for theme in ("white", "Breeze dark"):
            palette = _palette(*THEMES[theme])
            QGuiApplication.setPalette(palette)
            image = grip_icon().pixmap(QSize(32, 32)).toImage()
            colours = {image.pixelColor(x, y).name() for x in range(32) for y in range(32)
                       if image.pixelColor(x, y).alpha() == 255}
            assert grip_colour(palette).name() in colours
    finally:
        QGuiApplication.setPalette(before)


def test_no_grip_or_tree_line_is_drawn_in_a_fixed_or_dark_role():
    src = Path(__file__).resolve().parent.parent / "src" / "afterglow" / "gui"
    for path in src.glob("*.py"):
        text = path.read_text(encoding="utf-8")
        assert 'symbol("drag_indicator", QPalette.ColorRole.Mid)' not in text, path.name
        assert "QColor(140, 140, 140)" not in text, path.name
