"""The language of Afterglow's own window: which one, and choosing it.

Not the remote's language, which is the project's and on Remote Settings. This one is the
person's, kept with the application's settings: the system's language where there is a
translation of it, else English, until one is chosen under Settings > Window Language...
That entry is there only once there is more than English to choose, whether the
translation came with Afterglow or a translator put it in Documents/Afterglow/Translations.

The texts themselves, and how one is marked, are in `afterglow/i18n.py`.
"""
from __future__ import annotations

from ..i18n import tr
from .. import i18n
from ..qt.QtCore import QLibraryInfo, QLocale, QSettings, QTranslator
from ..qt.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLabel, QMessageBox, QVBoxLayout)

LANGUAGE_KEY = "ui/window_language"        # a gettext code; none: the system's
_qts_words = None                          # the translator installed for Qt's own words
_shown = i18n.ENGLISH                      # the language applied


def name_of(code: str) -> str:
    """A language as its own readers call it, with the country where the code has one."""
    if code == i18n.ENGLISH:
        return "English"                   # Qt says "American English"
    locale = QLocale(code)
    name = locale.nativeLanguageName()
    if not name or locale.language() == QLocale.Language.C:
        return code
    country = getattr(locale, "nativeTerritoryName", None) or locale.nativeCountryName
    return f"{name} ({country()})" if "_" in code else name


def chosen() -> str:
    """The code chosen, or "" for the system's language."""
    return str(QSettings("Afterglow", "Afterglow").value(LANGUAGE_KEY, "") or "")


def month_name(number: int) -> str:
    """A month as a date in the window's language has it: "24 December 2026"."""
    return QLocale(_shown).monthName(number)


def choose(code: str) -> None:
    settings = QSettings("Afterglow", "Afterglow")
    if code:
        settings.setValue(LANGUAGE_KEY, code)
    else:
        settings.remove(LANGUAGE_KEY)


def system_language() -> str:
    """The system's language, where there is a translation of it; else English."""
    return i18n.best(QLocale.system().uiLanguages())


def current() -> str:
    """The language the window opens in: the one chosen, unless its translation has gone."""
    code = chosen()
    return code if code == i18n.ENGLISH or code in i18n.translations() else system_language()


def apply(app, code: str | None = None) -> str:
    """Put the window's words, and Qt's own (Cancel, Save...), in `code`'s language or the
    one chosen. Before any window is made. A language Qt has no words for keeps Qt's
    English; one written right to left turns the window round by itself."""
    code = current() if code is None else code
    global _qts_words, _shown
    i18n.use(i18n.load(code))
    _shown = code
    if _qts_words is not None:
        app.removeTranslator(_qts_words)
        _qts_words = None
    if code != i18n.ENGLISH:
        path = getattr(QLibraryInfo, "path", None) or QLibraryInfo.location
        kinds = getattr(QLibraryInfo, "LibraryPath", None) or QLibraryInfo.LibraryLocation
        translator = QTranslator(app)
        if translator.load(QLocale(code), "qtbase", "_", path(kinds.TranslationsPath)):
            app.installTranslator(translator)
            _qts_words = translator
    return code


def offered() -> bool:
    """Whether there is a language to choose."""
    return bool(i18n.translations())


class LanguageDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Window Language"))
        layout = QVBoxLayout(self)
        intro = QLabel(tr("The language of Afterglow's own window. The language a remote "
                          "shows is chosen for each project, on Remote Settings."))
        intro.setWordWrap(True)
        layout.addWidget(intro)
        self.languages = QComboBox()
        self.languages.addItem(
            tr("The system's ({language})", language=name_of(system_language())), "")
        for code in (i18n.ENGLISH, *i18n.translations()):
            self.languages.addItem(name_of(code), code)
        self.languages.setCurrentIndex(max(0, self.languages.findData(chosen())))
        form = QFormLayout()
        form.addRow(tr("Language:"), self.languages)
        layout.addLayout(form)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                   | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)


def language_dialog(parent) -> None:
    before = current()
    dialog = LanguageDialog(parent)
    if not dialog.exec():
        return
    choose(dialog.languages.currentData())
    if current() != before:
        QMessageBox.information(
            parent, tr("Window Language"),
            tr("Afterglow's window will be in {language} the next time you open it.",
               language=name_of(current())))
