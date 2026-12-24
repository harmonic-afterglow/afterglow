"""A text of Afterglow's window that is not marked for translation (afterglow/i18n.py)
fails here, so that it is not found by the first person to read the window in their own
language.

Three things are looked for in the source: a literal handed to something that shows it - a
label, a tooltip, a message box; in the window's modules any literal that reads as a phrase,
other than where only a programmer or the log meets it; and in the backends any literal that
reads as a whole sentence. What must stay as it is, is in ALLOWED with why."""
from __future__ import annotations

import ast
from pathlib import Path
import re

import pytest

PACKAGE = Path(__file__).resolve().parent.parent / "src" / "afterglow"
# modules outside gui/ that say something in the window
OUTSIDE = [
    "activity_layouts.py", "afterglow_sources.py", "backend_notes.py", "build_service.py",
    "concord.py", "device_json.py", "folder_access.py", "hao.py", "imaging.py", "library.py",
    "limits.py", "migrate.py", "prewrite.py", "problems.py", "project_bundle.py",
    "project_devices.py", "project_references.py", "properties.py", "space.py",
    "space_detail.py", "themes.py", "updates.py", "usb_link.py", "welcome.py",
    "windows_awake.py", "windows_driver.py"]
FILES = sorted(path.relative_to(PACKAGE).as_posix() for path in (PACKAGE / "gui").glob("*.py")
               ) + OUTSIDE
# their notes and refusals are sentences; the rest of what they hold is the format's. What
# a remote itself says is in the remotes' own catalogues (backends/*/locale), not here
REMOTES_WORDS = {"catalogue.py", "help_inputs.py", "help_states.py"}
BACKENDS = sorted(path.relative_to(PACKAGE).as_posix()
                  for path in (PACKAGE / "backends").rglob("*.py")
                  if path.name not in REMOTES_WORDS)

# {file: {why it is not translated: texts}}
ALLOWED = {
    "gui/activity_buttons.py": {"a file name": ["{}.png"]},
    "gui/activity_wizard.py": {"the name the project gets": ["New Activity"]},
    "gui/app.py": {
        "the program's name": ["Afterglow"],
        "a line of the log": ["new device", "new protocol", "new capture", "known device",
                              "protocol with assumed fields"]},
    "gui/busy.py": {"the exception's own words; the window says its operation": [
        "the remote is busy: {}"]},
    "gui/device_editor.py": {"the name the project gets": ["Unnamed Device"]},
    "gui/device_inputs.py": {"a unit": [" ms"], "the name the project gets": ["Input {}"]},
    "gui/device_timing.py": {"a unit": [" ms"]},
    "gui/device_wizard.py": {"the name the project gets": ["Unnamed Device"]},
    "gui/macro.py": {"a unit": [" ms"]},
    "gui/problem_report.py": {"names and versions": ["Qt {} - PyQt {}"]},
    "gui/remote_pictures.py": {"which of three texts": ["remote", "theme", "both"]},
    "gui/screen_sheet.py": {"what a colour is for, said by a test": [
        "Window, outlined", "tile text", "tile caption", "page title", "empty place",
        "picked text", "tile edge", "free place"]},
    "gui/space_meter.py": {"what a problem starts with, looked for": [
        "over a limit: ", "no room: "]},
    "afterglow_sources.py": {"a message's details": ["git exited with status {}"]},
    "build_service.py": {"a line of the log": ["{} bytes, payload {}", "none declared",
                                               "not read back"]},
    "concord.py": {
        "what differs, for the log and a message's details": [
            "remote family", "circuit board version", "memory chip", "software type",
            "it is not a Harmony configuration file", "it does not say which {} it is for",
            "{}: the file is for {}, the remote is {}", "{} differs: file {}, remote {}",
            "{} changed from {} to {}", "skin {} is a {}", "error {}", "raised {}",
            "it needs {}, which this system does not have",
            "libconcord was not found in the package", "could not connect",
            "AFTERGLOW_LIBCONCORD could not be loaded: {}", "... (more calls left out)",
            "session failed"],
        "the developer's first write": [
            "the development write path requires an experimental profile, got {}",
            "the attached remote no longer matches the prepared first-write report: "],
        "no window offers it": ["{} does not support configuration updates"],
        "where a signal came from, in the project": ["libconcord learn_from_remote"]},
    "device_json.py": {
        "the name the project gets": ["Unnamed Device"],
        "the command line": ["  commands : {} ({} on physical keys)", "  known as : {}\n",
                             "summarise a device definition"]},
    "hao.py": {"the command line": [
        "HAO event channel", "system settings channel",
        "LTCP command service (libconcord uses this)",
        "HTTP - configuration and /system/* endpoints"]},
    "imaging.py": {"a PNG's kind, for a programmer": ["greyscale with alpha",
                                                      "truecolour with alpha"]},
    "migrate.py": {"looked for in a backend's reason": [
        "without a carrier", "sender state", "each press", "too long", "too many",
        "does not fit", "no signal", "nothing to play", "renders to nothing"]},
    "prewrite.py": {"for the log": ["no profile"]},
    "project_devices.py": {
        "a malformed device, for a programmer": ["missing signals for {}",
                                                 "signals without commands {}"],
        "a kind of reference, looked up by it": ["extra roles"]},
    "project_references.py": {"a kind of reference, looked up by it": [
        "layout steps", "off steps", "extra roles"]},
    "properties.py": {"what the translator is told": ["a setting on the Advanced page"],
                      "the command line": ["List the known configuration properties."]},
    "space.py": {"which state, looked up by it": ["over safe", "over true"]},
    "themes.py": {"a folder's name": ["{} (yours, {})", "{} (yours, {}) {}"]},
    "updates.py": {"for the log": ["the answer names no release"]},
    "usb_link.py": {
        "what a program printed, looked for": [
            "no authentication agent", "authentication agent found", "cannot open display"],
        "a message's details": ["sudo {}", "sudo {} direct", "sudo with {}",
                                "{}: nothing available to show a prompt"]},
    "windows_awake.py": {"a name in the registry": ["Device Parameters"],
                         "for a programmer": ["unknown action {}"]},
    "windows_driver.py": {
        "a message's details": ["nothing (error {})", "ShellExecuteEx error {}", "no IDs",
                                "the elevated helper left no result (exit {})",
                                "unknown action {}"],
        "a command": ['{} --usb-driver {} --result "{}"'],
        "the driver's own file": ["; Afterglow WinUSB driver for Logitech Harmony remotes",
                                  "%Remote% = Remote_Install, USB\\{}"]},
    "backends/harmony_650/importing.py": {"a question as the remote has it": [
        "Is the {device} set to the {input} input?",
        "Now is the {device} set to the {input} input?",
        "Is your {device} set to the {input} input?"]},
    "backends/harmony_one/importing.py": {"a question as the remote has it": [
        "Is the {device} set to the {input} input?",
        "Now is the {device} set to the {input} input?"]},
    "backends/harmony_880/importing.py": {"a question as the remote has it": [
        "Ist f\u00fcr {device} jetzt der Eingang {input} gew\u00e4hlt?",
        "Ist f\u00fcr {device} der Eingang {input} gew\u00e4hlt?"]},
}
# a program or a file's whole text, and a table of letters, known by how they start
STARTS = ("{}\n; Points the Harmony", "import sys; sys.path", "HyGo tWebsiupdang")

MARKERS = {"tr", "trn", "trc", "later", "translated"}
SHOWS = {
    "QLabel", "QPushButton", "QToolButton", "QCheckBox", "QRadioButton", "QGroupBox",
    "QAction", "QListWidgetItem", "QTreeWidgetItem", "QTableWidgetItem", "QProgressDialog",
    "bold", "bold_label", "_add_heading", "icon_button",
    "setText", "setWindowTitle", "setToolTip", "setStatusTip", "setWhatsThis", "setTitle",
    "setPlaceholderText", "setAccessibleName", "setInformativeText", "setDetailedText",
    "setSuffix", "setPrefix", "setSpecialValueText", "setFormat", "setLabelText",
    "setTabText", "setHeaderLabels", "setHorizontalHeaderLabels", "setItemText",
    "addItem", "addItems", "set_items", "insertItem", "addAction", "addMenu", "addTab", "addRow",
    "addButton", "showMessage", "information", "warning", "critical", "question", "about",
    "getOpenFileName", "getOpenFileNames", "getSaveFileName", "getExistingDirectory",
    "getText", "getItem",
}
# what these are given is for the program or the log, not for the person at the window
SILENT = re.compile(r"(^|\.)(debug|info|warning|error|exception|getLogger|setStyleSheet|"
                    r"compile|sub|match|search|fullmatch|split|strftime|setObjectName|"
                    r"connect|setProperty|value|setValue|startswith|endswith|get)$")
LOGS = re.compile(r"(\bLOG|\blog|getLogger\(.*\))\.\w+$")
# errors a programmer meets; one that reads as a sentence is looked at all the same
TECHNICAL = {"ValueError", "TypeError", "KeyError", "LookupError", "RuntimeError",
             "NotSplit", "Cancelled"}
STYLE = re.compile(r"[\w-]+: [^;]*;|^\w+ \{ .*\}$|^<")
SENTENCE = re.compile(r"^[A-Z{'\"].*[A-Za-z']{2} .*[A-Za-z')}][.!?]$", re.DOTALL)
PHRASE = re.compile(r"[A-Za-z][A-Za-z']+[,.:;]? +\(?[A-Za-z{']")


def _said(node) -> str:
    """A literal's text; an f-string's with {} for what it puts in."""
    if isinstance(node, ast.Constant):
        return node.value if isinstance(node.value, str) else ""
    return "".join(part.value if isinstance(part, ast.Constant) else "{}"
                   for part in node.values)


def _name(call) -> str:
    return ast.unparse(call.func).rsplit(".", 1)[-1]


def _for_a_programmer(node, chain) -> bool:
    """Whether only the log, a terminal or a message's details get to say this."""
    below = node
    for up in chain:
        if isinstance(up, ast.keyword) and up.arg == "details":
            return True
        if isinstance(up, ast.Assign) and ast.unparse(up.targets[0]).endswith("details"):
            return True
        if isinstance(up, ast.Assert) and below is up.msg:
            return True
        if isinstance(up, ast.Call):
            if _name(up) == "print" or _name(up) == "Problem" and below in up.args[1:]:
                return True
            if _name(up) in ("addItem", "insertItem") and below is up.args[-1] \
                    and len(up.args) > 1:
                return True                    # the key of the item, beside its text
            if _name(up) in TECHNICAL and not SENTENCE.search(_said(node)):
                return True
        below = up
    return False


def unmarked(source: str, reads=PHRASE):
    """(line, text) of each literal that looks shown and is not marked: handed to what
    shows it, or one that `reads` like a text for a person."""
    tree = ast.parse(source)
    parents = {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
    for node in ast.walk(tree):
        if not isinstance(node, (ast.Constant, ast.JoinedStr)):
            continue
        text, parent = _said(node), parents.get(node)
        if not re.search(r"[A-Za-z]{2}", text) or isinstance(parent, (ast.JoinedStr, ast.Expr)):
            continue                           # no words; part of an f-string; a docstring
        if isinstance(parent, (ast.FormattedValue, ast.Subscript, ast.Compare)):
            continue                           # a key or something compared
        chain, at = [], node
        while at in parents:
            at = parents[at]
            chain.append(at)
        names = [ast.unparse(up.func) for up in chain if isinstance(up, ast.Call)]
        if any(name in MARKERS for name in names) or \
                any(LOGS.search(name) for name in names) or \
                _for_a_programmer(node, chain) or STYLE.search(text):
            continue
        nearest = next((name for name in names if not name.endswith((".join", ".format"))), "")
        shows = nearest.rsplit(".", 1)[-1] in SHOWS
        if not shows and (SILENT.search(nearest) or not reads.search(text)):
            continue
        yield node.lineno, text


def _found(file: str) -> list:
    source = (PACKAGE / file).read_text("utf-8")
    return list(unmarked(source, SENTENCE if file in BACKENDS else PHRASE))


def _left(file: str) -> list:
    allowed = {text for texts in ALLOWED.get(file, {}).values() for text in texts}
    return [entry for entry in _found(file)
            if entry[1] not in allowed and not entry[1].startswith(STARTS)]


@pytest.mark.parametrize("file", FILES + BACKENDS)
def test_every_text_of_the_window_is_marked_for_translation(file):
    left = [f"{file}:{line}: {text!r}" for line, text in _left(file)]
    assert not left, ("not marked for translation - see afterglow/i18n.py, or add it to "
                      "ALLOWED here with the reason:\n" + "\n".join(left))


def test_the_exceptions_are_still_there():
    for file, reasons in ALLOWED.items():
        found = {said for _line, said in _found(file)}
        assert not {text for texts in reasons.values() for text in texts} - found, file


@pytest.mark.parametrize("line, found", [
    ('QLabel("Devices")', True), ('QLabel(tr("Devices"))', False),
    ('box.setText(f"Saved {name}")', True), ('box.setText(tr("Saved {n}", n=name))', False),
    ('WORDS = {"none": "Not saved yet"}', True),
    ('WORDS = {"none": later("Not saved yet")}', False),
    ('LOG.info("opening the file %s", path)', False),
    ('box.setText(" - ".join([name, "commands"]))', True),
    ('QPushButton(symbol("add"), tr("Add Device"))', False),
    ('label.setStyleSheet("color: gray; padding: 2px")', False),
    ('if kind == "Not this one": pass', False),
    ('raise ValueError("no such row: 3")', False),
    ('raise ValueError("Choose a picture first.")', True),
    ('raise Problem(say("write.busy"), f"held by {name} now")', False),
    ('raise Problem("Not saved yet")', True),
    ('box.addItem(tr("Remote"), "remote")', False), ('box.addItem("Remote")', True)])
def test_the_check_itself(line, found):
    assert bool(list(unmarked(line))) == found
