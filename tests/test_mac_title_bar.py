"""macOS: the title bar takes the window's light or dark from its palette, and again
whenever the palette changes. A dark window's title bar stayed light.

No Mac here: the AppKit calls go to a recording stand-in, so these check which calls
are made, not how a Mac draws them.
"""
import sys

import pytest


class _Runtime:
    """Records what `_join_title_bar` sends; returns a non-zero handle for everything."""

    def __init__(self):
        self.calls = []

    def send(self, receiver, selector, *args, restype=None, argtypes=()):
        self.calls.append((receiver, selector, args))
        if selector == b"stringWithUTF8String:":
            return ("str", args[0])
        if selector == b"appearanceNamed:":
            return ("appearance", args[0][1])
        if selector == b"colorWithSRGBRed:green:blue:alpha:":
            return ("colour",) + tuple(round(v, 3) for v in args)
        return 1

    def cls(self, name):
        return ("class", name)

    def selector(self, name):
        return ("sel", name)

    def string(self, text):
        return self.send(self.cls(b"NSString"), b"stringWithUTF8String:", text)

    def sent(self, selector):
        return [args for _r, sel, args in self.calls if sel == selector]


def _palette(dark):
    from afterglow.qt.QtGui import QColor, QPalette
    palette = QPalette()
    window, text = ("#2b2b2b", "#eeeeee") if dark else ("#ececec", "#111111")
    palette.setColor(QPalette.ColorRole.Window, QColor(window))
    palette.setColor(QPalette.ColorRole.WindowText, QColor(text))
    return palette


@pytest.fixture
def window(qapp_or_skip):
    from afterglow.qt.QtWidgets import QWidget
    win = QWidget()
    yield win
    win.close()


def test_dark_window_gets_a_dark_title_bar(window, monkeypatch):
    from afterglow.gui import app
    monkeypatch.setattr(sys, "platform", "darwin")
    window.setPalette(_palette(dark=True))
    runtime = _Runtime()
    app._join_title_bar(window, runtime)
    assert runtime.sent(b"setAppearance:")[-1] == (("appearance",
                                                    b"NSAppearanceNameDarkAqua"),)
    colour = runtime.sent(b"setBackgroundColor:")[-1][0]
    assert colour[1] < 0.3                               # the dark window's own grey
    assert runtime.sent(b"setTitlebarAppearsTransparent:") == [(True,)]


def test_palette_turning_dark_later_repaints(window, monkeypatch):
    from afterglow.gui import app
    monkeypatch.setattr(sys, "platform", "darwin")
    window.setPalette(_palette(dark=False))
    runtime = _Runtime()
    app._join_title_bar(window, runtime)
    assert runtime.sent(b"setAppearance:")[-1][0][1] == b"NSAppearanceNameAqua"
    window.setPalette(_palette(dark=True))               # after the window first showed
    assert runtime.sent(b"setAppearance:")[-1][0][1] == b"NSAppearanceNameDarkAqua"
    assert runtime.sent(b"setBackgroundColor:")[-1][0][1] < 0.3


def test_no_dark_appearance_keeps_the_systems(window, monkeypatch):
    """macOS 10.13 (the legacy build) has no DarkAqua: nil, and nothing is set."""
    from afterglow.gui import app
    monkeypatch.setattr(sys, "platform", "darwin")
    window.setPalette(_palette(dark=True))
    runtime = _Runtime()
    real = runtime.send

    def send(receiver, selector, *args, **kwargs):
        if selector == b"appearanceNamed:":
            runtime.calls.append((receiver, selector, args))
            return None
        return real(receiver, selector, *args, **kwargs)
    runtime.send = send
    app._join_title_bar(window, runtime)
    assert runtime.sent(b"setAppearance:") == []
    assert runtime.sent(b"setBackgroundColor:")


def test_other_systems_untouched(window, monkeypatch):
    from afterglow.gui import app
    monkeypatch.setattr(sys, "platform", "linux")
    runtime = _Runtime()
    app._join_title_bar(window, runtime)
    assert runtime.calls == []
    assert not hasattr(window, "_title_bar_repaint")
