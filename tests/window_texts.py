"""Every text Afterglow's window draws, written down: to prove that English says the same
after a change as before it, and to see what a translation does not reach.

    PYTHONPATH=<checkout>/src python3 tests/window_texts.py OUT [REMOTE...]
    PYTHONPATH=<checkout>/src python3 tests/window_texts.py OUT --language xx [REMOTE...]

For each remote a household (projects.py) is opened in the real window, and every menu
entry and button is pressed, those of the dialogs that open included. Nothing is asked,
sent, built or opened outside: questions, file choosers, the remote and the browser are
stubs that write down what they were given, and no program can be started. OUT gets one line per text, sorted, so two
runs are compared with `diff`. Run it from anywhere with the user folders set to a
scratch place (AFTERGLOW_HOME, XDG_*), never on the real ones.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import sys

DEEP = 3               # the window, a dialog it opens, a dialog that opens
NOT_PRESSED = re.compile(r"^(Exit|Flash to Remote|Read from Remote|Check Connection)$")


class Texts:
    """What was drawn, as (where, what, text)."""

    def __init__(self):
        self.seen = set()
        self.where = ""

    def add(self, what: str, text) -> None:
        text = str(text or "")
        if re.search(r"[^\W\d_]", text):
            self.seen.add((self.where, what, _settled(text)))

    def lines(self) -> list[str]:
        return [json.dumps(entry, ensure_ascii=False) for entry in sorted(self.seen)]


def _settled(text: str) -> str:
    """Without what differs from run to run: folders, stamps, measured sizes."""
    for name in ("AFTERGLOW_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME", "HOME"):
        if os.environ.get(name):
            text = text.replace(os.environ[name], f"<{name}>")
    text = re.sub(r"\d{8}-\d{6}", "<stamp>", text)
    text = re.sub(r"0x[0-9a-f]{6,}", "<address>", text)
    return re.sub(r"\b\d+(\.\d+)?( of [\d.]+)? (MB|KB|kB)\b", "<size>", text)


def walk(widget, texts: Texts) -> None:
    """Every text of `widget` and what it holds, shown or not."""
    from afterglow.qt import QtWidgets as Q
    from afterglow.qt.QtGui import QAction
    for w in [widget, *widget.findChildren(Q.QWidget)]:
        kind = type(w).__name__
        for getter in ("text", "windowTitle", "toolTip", "statusTip", "whatsThis",
                       "placeholderText", "title", "accessibleName", "informativeText",
                       "detailedText", "suffix", "prefix", "specialValueText", "format"):
            call = getattr(w, getter, None)
            if callable(call):
                try:
                    texts.add(f"{kind}.{getter}", call())
                except TypeError:
                    pass
        if isinstance(w, Q.QComboBox):
            for i in range(w.count()):
                texts.add(f"{kind}.item", w.itemText(i))
        elif isinstance(w, Q.QTabWidget):
            for i in range(w.count()):
                texts.add(f"{kind}.tab", w.tabText(i))
        elif isinstance(w, Q.QTextEdit):
            texts.add(f"{kind}.text", w.toPlainText())
        elif isinstance(w, Q.QListWidget):
            for i in range(w.count()):
                texts.add(f"{kind}.item", w.item(i).text())
                texts.add(f"{kind}.item.toolTip", w.item(i).toolTip())
        elif isinstance(w, Q.QTreeWidget) or isinstance(w, Q.QTableWidget):
            model = w.model()
            _model(model, texts, kind)
    for action in widget.findChildren(QAction):
        texts.add("QAction.text", action.text())
        texts.add("QAction.toolTip", action.toolTip())


def _model(model, texts, kind, parent=None, depth=0):
    from afterglow.qt.QtCore import QModelIndex, Qt
    parent = QModelIndex() if parent is None else parent
    for column in range(model.columnCount(parent)):
        texts.add(f"{kind}.header", model.headerData(column, Qt.Orientation.Horizontal))
        for row in range(min(model.rowCount(parent), 200)):
            index = model.index(row, column, parent)
            texts.add(f"{kind}.cell", model.data(index))
            if depth < 3 and column == 0:
                _model(model, texts, kind, index, depth + 1)


def _no_programs() -> None:
    """Nothing the window presses may start a program: one of its buttons asks for the
    administrator's password to install a USB rule, on the desktop of whoever runs this.
    Refused where every start of one passes, before Afterglow is imported."""
    import subprocess

    def refused(*args, **_kwargs):
        raise OSError(f"not started while the window's texts are read: {args[1:2]}")
    subprocess.Popen.__init__ = refused
    for name in ("system", "popen", "startfile", "posix_spawn", "posix_spawnp", "execv",
                 "execve", "execvp", "execvpe"):
        if hasattr(os, name):
            setattr(os, name, refused)


def _stub(texts: Texts, opened) -> None:
    """Nothing asks, blocks, or reaches the remote or the outside."""
    from afterglow.qt import QtWidgets as Q
    from afterglow.qt.QtGui import QDesktopServices, QPainter
    from afterglow.gui import remote_ops, space_meter
    from afterglow import concord

    def said(kind, answer):
        def box(_parent=None, title="", text="", *_a, **_k):
            texts.add(f"{kind}.title", title)
            texts.add(f"{kind}.text", text)
            return answer
        return staticmethod(box)
    B = Q.QMessageBox.StandardButton
    Q.QMessageBox.information = said("information", B.Ok)
    Q.QMessageBox.warning = said("warning", B.Cancel)
    Q.QMessageBox.critical = said("critical", B.Ok)
    Q.QMessageBox.question = said("question", B.No)

    def chooser(answer):
        def ask(_parent=None, title="", _folder="", filters="", *_a, **_k):
            texts.add("QFileDialog.title", title)
            texts.add("QFileDialog.filter", filters)
            return answer
        return staticmethod(ask)
    Q.QFileDialog.getOpenFileName = chooser(("", ""))
    Q.QFileDialog.getOpenFileNames = chooser(([], ""))
    Q.QFileDialog.getSaveFileName = chooser(("", ""))
    Q.QFileDialog.getExistingDirectory = chooser("")
    Q.QInputDialog.getText = chooser(("", False))
    Q.QInputDialog.getItem = chooser(("", False))
    Q.QMenu.exec = lambda self, *_a: walk(self, texts)
    Q.QMenu.popup = lambda self, *_a: walk(self, texts)

    def run(self, *_a):
        opened(self)
        return 0
    Q.QDialog.exec = run
    Q.QMessageBox.exec = run
    QDesktopServices.openUrl = staticmethod(lambda *_a: True)
    draw = QPainter.drawText

    def drawn(self, *args):
        for value in args:
            if isinstance(value, str):
                texts.add("drawn", value)
        return draw(self, *args)
    QPainter.drawText = drawn
    space_meter.SpaceMeter._start = lambda self: None      # a build of its own, in a thread
    remote_ops.RemoteWorker.start = lambda self, *_a: None

    def absent(*_a, **_k):
        raise concord.NotAvailable("no remote here")
    concord._load = absent


def crawl(remote: str, texts: Texts, windows=None) -> None:
    """The window with a household for `remote`, and what can be opened from it."""
    import copy

    import projects
    from afterglow.qt import QtWidgets as Q
    from afterglow.gui.app import MainWindow
    been = set()
    trail = [f"{remote}/window"]

    def press(owner):
        """Every button and menu entry of `owner`, once."""
        for button in owner.findChildren(Q.QAbstractButton):
            if isinstance(button, (Q.QCheckBox, Q.QRadioButton)) or \
                    isinstance(button.parent(), Q.QDialogButtonBox):
                continue
            try:
                name = button.text() or button.toolTip()
                menu = button.menu() if hasattr(button, "menu") else None
            except RuntimeError:                 # went as an earlier press redrew the page
                continue
            if menu is not None:                 # a click would wait for a choice
                for action in menu.actions():
                    go(action.trigger)
            elif button.isEnabled() and not NOT_PRESSED.match(name.replace("&", "")):
                go(button.click)

    def go(call):
        try:
            call()
        except RuntimeError as exc:
            if "deleted" not in str(exc):
                raise
        texts.where = trail[-1]

    def opened(dialog):
        name = type(dialog).__name__
        key = (name, dialog.windowTitle()) if name != "QMessageBox" else (name, dialog.text())
        before = texts.where
        texts.where = f"{remote}/{name}"
        walk(dialog, texts)
        dialog.grab()                             # what it paints itself
        if windows is not None:
            windows(dialog)
        if key not in been and len(trail) < DEEP and name != "QMessageBox":
            been.add(key)
            trail.append(texts.where)
            press(dialog)
            walk(dialog, texts)                   # and what a press changed
            trail.pop()
        texts.where = before

    _stub(texts, opened)
    texts.where = trail[0]
    window = MainWindow()
    project = projects.project_for(remote)

    def load():
        window.project.clear()
        window.project.update(copy.deepcopy(project))
        window._reload_tabs()
    walk(window, texts)                           # with nothing in it
    load()
    for index in range(window.tabs.count()):
        window.tabs.setCurrentIndex(index)
        walk(window, texts)
        window.grab()
        if windows is not None:
            windows(window)
        press(window.tabs.widget(index))
        texts.where = trail[0]
        load()
    window.tabs.setCurrentIndex(0)
    for menu in window.menuBar().findChildren(Q.QMenu):
        for action in menu.actions():
            if action.text() and not NOT_PRESSED.match(action.text().replace("&", "")):
                go(action.trigger)
                load()
    window.space_meter.cancel()
    window._mark_clean()
    window._stop_builds()
    window.close()


def main(argv) -> int:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    _no_programs()
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    out, names, language = Path(argv[0]), argv[1:], None
    if names[:1] == ["--language"]:
        language, names = names[1], names[2:]
    from afterglow.qt.QtWidgets import QApplication
    import faulthandler
    faulthandler.dump_traceback_later(int(os.environ.get("STUCK", 300)), exit=True)
    app = QApplication([])
    from afterglow import remotes
    if language:
        from afterglow.gui import language as window_language
        window_language.apply(app, language)
    texts = Texts()
    for remote in names or [profile.id for profile in remotes.load_all()]:
        crawl(remote, texts)
    out.write_text("\n".join(texts.lines()) + "\n", encoding="utf-8")
    print(f"{len(texts.seen)} texts in {out}")
    sys.stdout.flush()
    os._exit(0)                                   # no waiting for a window's threads


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
