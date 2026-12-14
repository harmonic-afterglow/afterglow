"""The macOS app keeps the icon its bundle carries: Qt's window icon would replace it in
the Dock (seen on the test Mac). Elsewhere, and from source on a Mac, it is set."""
import sys

import pytest


class _App:
    def __init__(self):
        self.icons = []

    def setWindowIcon(self, icon):
        self.icons.append(icon)


@pytest.mark.parametrize("platform, frozen, expected", [
    ("darwin", True, 0), ("darwin", False, 1), ("linux", True, 1), ("win32", True, 1)])
def test_the_window_icon_is_set_except_in_the_mac_app(qapp_or_skip, monkeypatch,
                                                      platform, frozen, expected):
    from afterglow.gui import app as gui
    monkeypatch.setattr(sys, "platform", platform)
    monkeypatch.setattr(sys, "frozen", frozen, raising=False)
    monkeypatch.setattr(gui, "_application_icon", lambda: "icon")
    app = _App()
    gui._set_application_icon(app)
    assert len(app.icons) == expected


def _bundle(tmp_path, with_icns):
    """A fake Afterglow.app: Contents/MacOS/afterglow, and the .icns if asked."""
    contents = tmp_path / "Afterglow.app" / "Contents"
    (contents / "MacOS").mkdir(parents=True)
    (contents / "Resources").mkdir()
    exe = contents / "MacOS" / "afterglow"
    exe.write_bytes(b"")
    if with_icns:
        from PIL import Image
        Image.new("RGBA", (128, 128), (200, 80, 30, 255)).save(
            contents / "Resources" / "afterglow.icns")
    return exe


def test_about_in_the_mac_app_shows_the_bundles_icon(qapp_or_skip, monkeypatch, tmp_path):
    """The bare mark in About read as another app's icon beside the Dock's (seen on the
    test Mac); the macOS app shows the .icns its bundle carries."""
    from afterglow.gui import app as gui
    exe = _bundle(tmp_path, with_icns=True)
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(exe))
    monkeypatch.setattr(gui, "_application_icon", lambda: "mark")
    icon = gui._about_icon()
    if icon == "mark":
        pytest.skip("this Qt has no icns image plugin")
    image = icon.pixmap(64, 64).toImage()
    colour = image.pixelColor(32, 32)
    assert (colour.red(), colour.green(), colour.blue()) == (200, 80, 30)


@pytest.mark.parametrize("platform, frozen, icns", [
    ("darwin", True, False), ("darwin", False, True), ("linux", True, True),
    ("win32", True, True)])
def test_about_shows_the_mark_elsewhere(qapp_or_skip, monkeypatch, tmp_path,
                                        platform, frozen, icns):
    """From source, on other systems, and in a Mac bundle without its .icns: the mark."""
    from afterglow.gui import app as gui
    exe = _bundle(tmp_path, with_icns=icns)
    monkeypatch.setattr(sys, "platform", platform)
    monkeypatch.setattr(sys, "frozen", frozen, raising=False)
    monkeypatch.setattr(sys, "executable", str(exe))
    monkeypatch.setattr(gui, "_application_icon", lambda: "mark")
    assert gui._about_icon() == "mark"
