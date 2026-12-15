"""An editor opens wide enough for its widest section, never bigger than the screen, and
all of it on the screen. On the test Mac the device editor's Screen page (wider native
controls) was cut off at the right edge, its sideways scroll bar hidden by macOS until
one scrolls; a page the screen is too narrow for keeps its scroll bar showing."""
from types import SimpleNamespace

import pytest


def _dialog(page_width):
    from afterglow.gui.sections import SectionDialog
    from afterglow.qt.QtWidgets import QWidget
    dialog = SectionDialog("Edit")
    narrow, wide = QWidget(), QWidget()
    narrow.setMinimumWidth(200)
    wide.setMinimumWidth(page_width)
    dialog.add_section("a", "A", narrow)
    dialog.add_section("b", "B", wide)
    return dialog


def _screen(monkeypatch, width, height):
    """A screen of this free area for the dialogs (offscreen's own is 800 x 600)."""
    from afterglow.gui.sections import SectionDialog
    from afterglow.qt.QtCore import QRect
    area = QRect(0, 0, width, height)
    monkeypatch.setattr(SectionDialog, "screen",
                        lambda self: SimpleNamespace(availableGeometry=lambda: area))
    return area


@pytest.fixture
def shown():
    dialogs = []

    def show(dialog):
        dialogs.append(dialog)
        dialog.show()
        return dialog
    yield show
    for dialog in dialogs:
        dialog.close()


def test_a_section_wider_than_the_editor_widens_it(qapp_or_skip, monkeypatch, shown):
    _screen(monkeypatch, 1920, 1080)
    dialog = shown(_dialog(1000))
    assert dialog.stack.width() >= 1000


def test_sections_that_fit_leave_the_size_alone(qapp_or_skip, monkeypatch, shown):
    _screen(monkeypatch, 1920, 1080)
    dialog = shown(_dialog(300))
    assert (dialog.width(), dialog.height()) == (900, 640)


@pytest.mark.parametrize("page", [300, 1500])
def test_never_bigger_than_the_screen_and_all_on_it(qapp_or_skip, page, shown):
    """offscreen's screen is 800 x 600: smaller than the 900 x 640 editors open at."""
    from afterglow.qt.QtWidgets import QApplication
    area = QApplication.primaryScreen().availableGeometry()
    dialog = shown(_dialog(page))
    frame = dialog.frameGeometry()
    assert frame.width() <= area.width() and frame.height() <= area.height()
    assert area.contains(frame)


def test_moved_back_onto_the_screen(qapp_or_skip, monkeypatch, shown):
    """Widened while centred on a window near the right edge, it would run off it."""
    area = _screen(monkeypatch, 1280, 800)
    dialog = _dialog(1000)
    dialog.move(900, 300)
    shown(dialog)
    assert area.contains(dialog.frameGeometry())


@pytest.mark.parametrize("platform", ["darwin", "linux"])
def test_a_page_that_does_not_fit_shows_its_scroll_bar(qapp_or_skip, monkeypatch,
                                                       platform, shown):
    """macOS overlay scroll bars hide until one scrolls: a section's are solid there."""
    import sys

    from afterglow.qt.QtWidgets import QStyle
    monkeypatch.setattr(sys, "platform", platform)
    dialog = shown(_dialog(1500))                     # wider than offscreen's 800
    dialog.show_section("b")
    scroll = dialog.stack.widget(1)
    hint = QStyle.StyleHint.SH_ScrollBar_Transient
    for bar in (scroll.horizontalScrollBar(), scroll.verticalScrollBar()):
        if platform == "darwin":
            assert bar.style().styleHint(hint, None, bar) == 0
        else:
            assert bar.style() is dialog.style()
    assert scroll.horizontalScrollBar().maximum() > 0
