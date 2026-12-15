"""The suite never touches the developer's own settings (the registry on Windows, a plist
on macOS, ~/.config on Linux): every QSettings the code makes lands in the sandbox."""
from __future__ import annotations

import re
from pathlib import Path

import pytest

import conftest

SRC = Path(__file__).resolve().parent.parent / "src"


def test_the_application_s_settings_are_a_file_in_the_sandbox():
    qtcore = pytest.importorskip("afterglow.qt.QtCore")
    for settings in (qtcore.QSettings("Afterglow", "Afterglow"), qtcore.QSettings()):
        assert settings.format() == qtcore.QSettings.Format.IniFormat
        assert Path(settings.fileName()).is_relative_to(conftest._SANDBOX)


def test_a_setting_written_through_the_window_s_code_stays_in_the_sandbox(qapp_or_skip):
    from afterglow.gui import app
    from afterglow.qt.QtCore import QSettings
    QSettings("Afterglow", "Afterglow").setValue(app.LAST_PROJECT_KEY, "sandboxed.json")
    path = conftest.SETTINGS_FOLDER / "Afterglow" / "Afterglow.ini"
    QSettings("Afterglow", "Afterglow").sync()
    assert "sandboxed.json" in path.read_text()
    QSettings("Afterglow", "Afterglow").remove(app.LAST_PROJECT_KEY)


def test_the_code_takes_qsettings_only_from_the_binding_shim():
    """The sandbox replaces afterglow.qt.QtCore.QSettings; one imported straight from
    PyQt would go past it to the real registry."""
    straight = [str(path.relative_to(SRC)) for path in SRC.rglob("*.py")
                if path.parent.name != "qt"
                and re.search(r"from PyQt[56]\\.QtCore import[^\\n]*QSettings|PyQt[56]\\.QtCore"
                              r"\\.QSettings", path.read_text(encoding="utf-8"))]
    assert straight == []
