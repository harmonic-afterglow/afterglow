"""The row of the Devices or Activities list under the pointer is highlighted, its Edit
and menu buttons included (issue #45). The colour is the theme's own selection colour
blended faintly into the list's background, so it shows in light and dark and never
looks like a selected row."""
from __future__ import annotations

import pytest


def _palette(base: str, highlight: str):
    from afterglow.qt.QtGui import QColor, QPalette
    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Base, QColor(base))
    palette.setColor(QPalette.ColorRole.Highlight, QColor(highlight))
    return palette


def _distance(a, b) -> int:
    return abs(a.red() - b.red()) + abs(a.green() - b.green()) + abs(a.blue() - b.blue())


@pytest.mark.parametrize("base, highlight", [("#ffffff", "#3584e4"),   # light
                                             ("#2d2d2d", "#3584e4"),   # dark
                                             ("#ffffff", "#000080")])  # Windows' navy
def test_the_hover_colour_is_faint_and_far_from_the_selection(qapp_or_skip, base,
                                                              highlight):
    from afterglow.gui.tabs import hover_colour
    from afterglow.qt.QtGui import QColor
    palette = _palette(base, highlight)
    shown = hover_colour(palette)
    to_base = _distance(shown, QColor(base))
    to_selection = _distance(shown, QColor(highlight))
    assert 0 < to_base < to_selection / 4


def test_a_row_is_highlighted_while_the_pointer_is_over_it(qapp_or_skip):
    from afterglow.gui.tabs import DeviceCard
    from afterglow.qt.QtCore import QEvent, QPointF
    from afterglow.qt.QtGui import QEnterEvent
    project = {"settings": {"remote": "harmony-900"}, "devices": [], "activities": []}
    card = DeviceCard({"id": "d1", "label": "TV", "type": "Television", "commands": []},
                      lambda *_: None, lambda *_: None, project=project)
    assert not card.hovered
    card.enterEvent(QEnterEvent(QPointF(5, 5), QPointF(5, 5), QPointF(5, 5)))
    assert card.hovered
    card.leaveEvent(QEvent(QEvent.Type.Leave))
    assert not card.hovered


def test_both_card_lists_use_the_highlighted_row():
    from afterglow.gui import tabs
    assert issubclass(tabs.DeviceCard, tabs._RowCard)
    assert issubclass(tabs.ActivityCard, tabs._RowCard)
