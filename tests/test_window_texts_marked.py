"""A text of Afterglow's window that is not marked for translation (afterglow/i18n.py)
fails here, so that it is not found by the first person to read the window in their own
language.

Two things are looked for in the source: a literal handed to something that shows it - a
label, a tooltip, a message box - and any literal that reads as a phrase. What must stay
as it is, is in ALLOWED with why; what is not converted yet, in NOT_YET, which only gets
shorter: a new file or class is checked from the start."""
from __future__ import annotations

import ast
from pathlib import Path
import re

import pytest

PACKAGE = Path(__file__).resolve().parent.parent / "src" / "afterglow"
# modules outside gui/ that say something in the window
OUTSIDE = ["project_devices.py"]
FILES = sorted(path.relative_to(PACKAGE).as_posix() for path in (PACKAGE / "gui").glob("*.py")
               ) + OUTSIDE

# {file: "*", or the classes and functions still to do; "" is the file's own level}
NOT_YET = {
    "gui/activity_buttons.py": "*", "gui/activity_layouts_dialog.py": "*",
    "gui/activity_power.py": "*", "gui/activity_screens.py": "*",
    "gui/activity_sheet.py": "*", "gui/activity_wizard.py": "*", "gui/app.py": "*",
    "gui/background.py": "*", "gui/blaster_scan.py": "*", 
    "gui/busy.py": "*", "gui/code_entry.py": "*", "gui/constants.py": "*",
    "gui/default_remote.py": "*", "gui/device_commands.py": "*",
    "gui/device_editor.py": "*", "gui/device_identity.py": "*",
    "gui/device_inputs.py": "*", "gui/device_layout_page.py": "*",
    "gui/device_lookup.py": "*", "gui/device_own_work.py": "*",
    "gui/device_screen.py": "*", "gui/device_search.py": "*", 
    "gui/device_timing.py": "*", "gui/device_wizard.py": "*", 
    "gui/favourites_sheet.py": "*", "gui/flash_file.py": "*", "gui/icon_picker.py": "*",
    "gui/icons.py": "*", "gui/keys_view.py": "*", 
    "gui/log_style.py": "*", "gui/macro.py": "*", "gui/problem_box.py": "*",
    "gui/problem_report.py": "*", "gui/project.py": "*", "gui/properties_editor.py": "*",
    "gui/remote_bar.py": "*", "gui/remote_ops.py": "*", "gui/remote_pictures.py": "*",
    "gui/screen_picture.py": "*", "gui/screen_preview.py": "*",
    "gui/screen_sheet.py": "*", "gui/sections.py": "*", "gui/source_settings.py": "*",
    "gui/space_bar.py": "*", "gui/space_detail.py": "*", "gui/space_dialogs.py": "*",
    "gui/space_meter.py": "*", "gui/status_bar.py": "*", "gui/symbols.py": "*",
    "gui/device_not_saved.py": "*", "gui/protocol_names.py": "*",
    "gui/tabs.py": {"ActivityCard", "ActivitiesTab", "SettingsTab", "UpdateTab",
                    "text_keeps_bar_whole", "_select_keeping"},
    "gui/ui_helpers.py": "*", "gui/update_check.py": "*", "gui/usb_driver.py": "*",
    "gui/widgets.py": "*",
    "project_devices.py": {"", "validate", "inputs_from_commands"},
}

# {(file, text): why it is not translated}
ALLOWED = {
    ("project_devices.py", "extra roles"): "a kind of reference, looked up by it",
}

MARKERS = {"tr", "trn", "trc", "later", "translated"}
SHOWS = {
    "QLabel", "QPushButton", "QToolButton", "QCheckBox", "QRadioButton", "QGroupBox",
    "QAction", "QListWidgetItem", "QTreeWidgetItem", "QTableWidgetItem", "QProgressDialog",
    "bold", "bold_label", "_add_heading", "icon_button",
    "setText", "setWindowTitle", "setToolTip", "setStatusTip", "setWhatsThis", "setTitle",
    "setPlaceholderText", "setAccessibleName", "setInformativeText", "setDetailedText",
    "setSuffix", "setPrefix", "setSpecialValueText", "setFormat", "setLabelText",
    "setTabText", "setHeaderLabels", "setHorizontalHeaderLabels", "setItemText",
    "addItem", "addItems", "insertItem", "addAction", "addMenu", "addTab", "addRow",
    "addButton", "showMessage", "information", "warning", "critical", "question", "about",
    "getOpenFileName", "getOpenFileNames", "getSaveFileName", "getExistingDirectory",
    "getText", "getItem",
}
# what these are given is for the program or the log, not for the person at the window
SILENT = re.compile(r"(^|\.)(debug|info|warning|error|exception|getLogger|setStyleSheet|"
                    r"compile|sub|match|search|fullmatch|split|strftime|setObjectName|"
                    r"connect|setProperty|value|setValue)$")
LOGS = re.compile(r"(\bLOG|\blog|getLogger\(.*\))\.\w+$")
PHRASE = re.compile(r"[A-Za-z][A-Za-z']+[,.:;]? +\(?[A-Za-z{']")


def _said(node) -> str:
    """A literal's text; an f-string's with {} for what it puts in."""
    if isinstance(node, ast.Constant):
        return node.value if isinstance(node.value, str) else ""
    return "".join(part.value if isinstance(part, ast.Constant) else "{}"
                   for part in node.values)


def unmarked(source: str):
    """(line, class or function, text) of each literal that looks shown and is not
    marked."""
    tree = ast.parse(source)
    parents = {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
    for node in ast.walk(tree):
        if not isinstance(node, (ast.Constant, ast.JoinedStr)):
            continue
        text, parent = _said(node), parents.get(node)
        if not re.search(r"[A-Za-z]{2}", text) or isinstance(parent, (ast.JoinedStr, ast.Expr)):
            continue                           # no words; part of an f-string; a docstring
        chain, at = [], node
        while at in parents:
            at = parents[at]
            chain.append(at)
        if any(isinstance(up, (ast.FormattedValue, ast.Subscript, ast.Compare))
               for up in chain[:1]):
            continue                           # a key or something compared
        inside = [up for up in chain if isinstance(up, ast.Call)]
        names = [ast.unparse(call.func) for call in inside]
        if any(name in MARKERS for name in names) or \
                any(LOGS.search(name) for name in names):
            continue
        nearest = next((name for name in names if not name.endswith((".join", ".format"))), "")
        shows = nearest.rsplit(".", 1)[-1] in SHOWS
        if not shows and (SILENT.search(nearest) or not PHRASE.search(text)):
            continue
        owner = next((up.name for up in reversed(chain) if isinstance(
            up, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))), "")
        yield node.lineno, owner, text


def _left(file: str) -> list:
    source = (PACKAGE / file).read_text("utf-8")
    return [entry for entry in unmarked(source) if (file, entry[2]) not in ALLOWED]


@pytest.mark.parametrize("file", FILES)
def test_every_text_of_the_window_is_marked_for_translation(file):
    later = NOT_YET.get(file, set())
    left = [f"{file}:{line}: {text!r}" for line, owner, text in _left(file)
            if later != "*" and owner not in later]
    assert not left, ("not marked for translation - see afterglow/i18n.py, or add it to "
                      "ALLOWED here with the reason:\n" + "\n".join(left))


@pytest.mark.parametrize("file", sorted(NOT_YET))
def test_what_is_converted_is_taken_off_the_list(file):
    later, owners = NOT_YET[file], {owner for _line, owner, _text in _left(file)}
    done = [] if later == "*" and owners else ["*"] if later == "*" else later - owners
    assert not done, f"{file}: nothing left to mark in {sorted(done)}: take it off NOT_YET"


def test_the_exceptions_are_still_there():
    for file, text in ALLOWED:
        assert text in {said for _l, _o, said in unmarked((PACKAGE / file).read_text("utf-8"))}


@pytest.mark.parametrize("line, found", [
    ('QLabel("Devices")', True), ('QLabel(tr("Devices"))', False),
    ('box.setText(f"Saved {name}")', True), ('box.setText(tr("Saved {n}", n=name))', False),
    ('WORDS = {"none": "Not saved yet"}', True),
    ('WORDS = {"none": later("Not saved yet")}', False),
    ('LOG.info("opening the file %s", path)', False),
    ('box.setText(" - ".join([name, "commands"]))', True),
    ('QPushButton(symbol("add"), tr("Add Device"))', False),
    ('label.setStyleSheet("color: gray; padding: 2px")', False),
    ('if kind == "Not this one": pass', False)])
def test_the_check_itself(line, found):
    assert bool(list(unmarked(line))) == found
