"""Which models in the IR database imported devices are (device_match), asked first.

A Harmony One, 650 or 5xx keeps a device's commands but not its maker or model, so an
import leaves "Humax DVR" knowing nothing of what it is. After such an import Afterglow
asks whether to look its devices up by the codes they send; a device whose codes and
name point at one model is set, and where many models send the same codes - one Panasonic
set is 459 models - the person picks from all of them, with a search. Find model... on a
device's menu opens the same window for one device. A remote whose configuration keeps
every device's model (the 900, the 1100: capability "device_models") is never asked.
A model picked is read from the database too, so the inputs the import numbered take its
names (device_match.name_inputs).
"""
from __future__ import annotations

import logging

from ..i18n import later, tr, translated, trn
from .. import device_match
from ..qt.QtCore import Qt
from ..qt.QtWidgets import (
    QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QLineEdit, QListWidget,
    QListWidgetItem, QMessageBox, QVBoxLayout, QWidget,
)

LEAVE = later("Leave as it is")
TITLE = later("Find models")


def _archive():
    from .. import harmony_archive, paths
    from ..corpus_provider import logitech_archive_url
    return harmony_archive.ApiArchive(
        logitech_archive_url(), paths.cache_dir() / "sources" / "harmony-ir-archive")


def _model_name(model: dict) -> str:
    """"Apple Apple TV" is "Apple TV": a model often names its maker already."""
    maker, name = str(model.get("manufacturer") or ""), str(model.get("model") or "")
    if name.casefold().startswith(maker.casefold() + " ") or not maker:
        return name
    return f"{maker} {name}".strip()


def _model_text(suggestion: dict, model: dict) -> str:
    kind = model.get("type") or ""
    return " - ".join(part for part in (
        _model_name(model), kind,
        tr("sends {matched} of {all} of its commands", matched=suggestion["matched"],
           all=suggestion["keyed"])) if part)


def _matches(query: str, model: dict) -> bool:
    said = " ".join(str(model.get(field) or "") for field in
                    ("manufacturer", "model", "type")).casefold()
    return all(word in said for word in query.casefold().split())


class MatchReview(QDialog):
    """One row a device, and for the one selected every model that sends its codes,
    searchable, with "Leave as it is" first. `chosen[i]` is ``(suggestion, model)`` or
    None for row i; a confident match starts chosen."""

    def __init__(self, rows, parent=None):
        """`rows`: ``(device, found, preset)`` each - the device, its suggestions
        (device_match.suggest) and the ``(suggestion, model)`` it starts as, or None."""
        super().__init__(parent)
        self.setWindowTitle(translated(TITLE))
        self.rows = rows
        self.options = [device_match.candidates(found) for _device, found, _preset in rows]
        self.chosen = [preset for _device, _found, preset in rows]
        self.resize(820 if len(rows) > 1 else 560, 480)

        layout = QVBoxLayout(self)
        intro = QLabel(
            tr("Many models send the same codes. Pick the model each device is, or leave it as it "
               "is. A picked model gives the device its maker and model, and names the commands "
               "the remote could not.") if len(rows) > 1 else
            tr("The models that send this device's codes, the closest first. A picked model gives "
               "the device its maker and model, and names the commands the remote could not."))
        intro.setWordWrap(True)
        layout.addWidget(intro)

        body = QHBoxLayout()
        self.devices = QListWidget()
        self.devices.setAccessibleName(tr("Devices"))
        for index in range(len(rows)):
            self.devices.addItem(QListWidgetItem(self._device_text(index)))
        self.devices.currentRowChanged.connect(self._show_device)
        self.devices.setMaximumWidth(300)
        self.devices.setVisible(len(rows) > 1)
        body.addWidget(self.devices)

        right = QWidget()
        side = QVBoxLayout(right)
        side.setContentsMargins(0, 0, 0, 0)
        self.question = QLabel()
        self.question.setWordWrap(True)
        side.addWidget(self.question)
        self.search = QLineEdit()
        self.search.setPlaceholderText(tr("Search makers and models"))
        self.search.setAccessibleName(tr("Search makers and models"))
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._filter)
        side.addWidget(self.search)
        self.models = QListWidget()
        self.models.setAccessibleName(tr("Models"))
        self.models.currentItemChanged.connect(self._pick)
        side.addWidget(self.models)
        self.count = QLabel()
        self.count.setStyleSheet("color: gray;")
        side.addWidget(self.count)
        body.addWidget(right, stretch=1)
        layout.addLayout(body, stretch=1)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                   | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText(tr("Apply"))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        first = next((i for i, preset in enumerate(self.chosen) if preset is None), 0)
        self.devices.setCurrentRow(first)
        self._show_device(first)

    def _device_text(self, index: int) -> str:
        device = self.rows[index][0]
        chosen = self.chosen[index]
        picked = _model_name(chosen[1]) if chosen else tr("leave as it is")
        return f"{device.get('label') or tr('Device')} - {picked}"

    def _show_device(self, index: int):
        if not 0 <= index < len(self.rows):
            return
        self._row = index
        device = self.rows[index][0]
        # a search is for one device: "e55" for the TV hid every model of the next one
        self.search.blockSignals(True)
        self.search.clear()
        self.search.blockSignals(False)
        self.question.setText(tr("Which model is {device}?",
                                 device=device.get("label") or tr("this device")))
        self.models.blockSignals(True)
        self.models.clear()
        leave = QListWidgetItem(translated(LEAVE))
        leave.setData(Qt.ItemDataRole.UserRole, None)
        self.models.addItem(leave)
        current = leave
        for number, (suggestion, model) in enumerate(self.options[index]):
            item = QListWidgetItem(_model_text(suggestion, model))
            item.setData(Qt.ItemDataRole.UserRole, number)
            self.models.addItem(item)
            if self.chosen[index] and self.chosen[index][1] is model:
                current = item
        self.models.setCurrentItem(current)
        self.models.blockSignals(False)
        self._filter(self.search.text())

    def _filter(self, text: str):
        options = self.options[self._row]
        shown = 0
        for row in range(1, self.models.count()):
            item = self.models.item(row)
            hidden = not _matches(text, options[item.data(Qt.ItemDataRole.UserRole)][1])
            item.setHidden(hidden)
            shown += not hidden
        self.count.setText(tr("{shown} of {all} models", shown=shown, all=len(options))
                           if text.strip() else trn("{n} model", "{n} models", len(options)))

    def _pick(self, item, _previous=None):
        if item is None:
            return
        number = item.data(Qt.ItemDataRole.UserRole)
        self.chosen[self._row] = None if number is None else self.options[self._row][number]
        self.devices.item(self._row).setText(self._device_text(self._row))


def look_up(parent, project: dict, indices, *, ask: bool) -> bool:
    """Look ``project``'s devices at ``indices`` up in the IR database and set those
    picked. ``ask``: an import's offer - asked first, and a confident match set without
    a window when nothing else needs choosing. Whether anything changed."""
    from . import background

    devices = [project["devices"][index] for index in indices]
    if not devices:
        return False
    if ask:
        names = ", ".join(device.get("label") or tr("Device") for device in devices)
        if QMessageBox.question(
                parent, translated(TITLE),
                trn("{n} imported device does not say what make or model it is: {names}.\n\nLook "
                    "it up in the IR database by the codes it sends? Afterglow reads the "
                    "database over the internet, a few seconds a device. A device whose codes "
                    "and name point at one model is set; where several models fit, you pick.\n\n"
                    "You can also do this later, one device at a time, with Find model... in a "
                    "device's menu.",
                    "{n} imported devices do not say what make or model they are: {names}.\n\n"
                    "Look them up in the IR database by the codes they send? Afterglow reads the "
                    "database over the internet, a few seconds a device. A device whose codes "
                    "and name point at one model is set; where several models fit, you pick.\n\n"
                    "You can also do this later, one device at a time, with Find model... in a "
                    "device's menu.",
                    len(devices), names=names),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        ) != QMessageBox.StandardButton.Yes:
            return False

    # the database's manifest is fetched afresh on opening it: on a thread, behind the
    # same "please wait" as the look-up, not with the window frozen until it answers (#34)
    try:
        archive = background.call(parent, tr("Opening the IR database..."), _archive,
                                  title=translated(TITLE))
    except background.Cancelled:
        return False
    except Exception as exc:                       # offline, or the archive is down
        from .problem_box import report
        report(parent, translated(TITLE), exc, "lookup")
        return False

    def work(device):
        try:
            return device_match.plausible(
                device_match.suggest(device, archive, limit=device_match.CONFIRMED))
        except Exception as exc:                   # offline, or the archive is down
            return exc

    # a cancelled look-up hands back what it found so far
    results = background.each(
        parent, devices, work,
        lambda index, device: tr("Looking up {device} ({number} of {all})...",
                                 device=device.get("label") or tr("a device"),
                                 number=index + 1, all=len(devices)), title=translated(TITLE))
    errors = [result for result in results if isinstance(result, Exception)]
    if errors and len(errors) == len(results):
        from .problem_box import report
        report(parent, translated(TITLE), errors[0], "lookup")
        return False

    rows, missing, failed = [], [], []
    for device, found in zip(devices, results):
        label = device.get("label") or tr("Device")
        if isinstance(found, Exception):
            logging.getLogger(__name__).warning("looking up %s: %s", label, found)
            failed.append(label)
        elif not found:
            missing.append(label)
        else:
            rows.append((device, found, device_match.confident(device, found)))
    unread = (tr("These could not be looked up, most likely because the online IR database did not "
                 "answer: {devices}. Try Find model on them later.", devices=", ".join(failed))
              if failed else "")
    if not rows:
        QMessageBox.information(
            parent, translated(TITLE), "\n\n".join(part for part in (
                "" if not missing else
                tr("No model in the database sends {device}'s codes.", device=missing[0])
                if len(missing) == 1 else
                tr("No model in the database sends these devices' codes: {devices}.",
                   devices=", ".join(missing)),
                unread) if part))
        return False

    chosen = [preset for _device, _found, preset in rows]
    if not ask or any(preset is None for preset in chosen):
        review = MatchReview(rows, parent)
        accepted = review.exec()
        chosen = review.chosen
        review.deleteLater()
        if not accepted:
            return False

    picked = [(device, pick) for (device, _found, _preset), pick in zip(rows, chosen)
              if pick is not None]
    records = _records(parent, archive, [model for _device, (_s, model) in picked])
    lines, named, inputs = [], 0, 0
    activities = project.get("activities") or []
    for (device, (suggestion, model)), record in zip(picked, records):
        named += len(device_match.apply(device, suggestion, model, activities))
        # its inputs and states as the model names them, once its commands are
        inputs += len(device_match.name_inputs(device, record, activities))
        lines.append(f"- {device.get('label') or tr('Device')}: {_model_name(model)}")
    if not lines and not missing and not failed:
        return False
    parts = []
    if lines:
        parts.append(tr("Set what these devices are:") + "\n" + "\n".join(lines))
    if named:
        parts.append(trn("{n} command the remote could not name is now called what its model "
                         "calls it.",
                         "{n} commands the remote could not name are now called what their model "
                         "calls them.",
                         named))
    if inputs:
        parts.append(trn("{n} input is now called what its model calls it; activities still "
                         "switch to the same one.",
                         "{n} inputs are now called what their model calls them; activities "
                         "still switch to the same ones.",
                         inputs))
    if missing:
        parts.append(tr("No model in the database sends the codes of: {devices}.",
                        devices=", ".join(missing)))
    if unread:
        parts.append(unread)
    QMessageBox.information(parent, translated(TITLE), "\n\n".join(parts))
    return bool(lines)


def _records(parent, archive, models: list[dict]) -> list:
    """Each picked model's record in the database - its inputs and states - or None
    where it cannot be read: the model is set all the same, its inputs left as they
    are."""
    from . import background

    if not models or not hasattr(archive, "device_record"):
        return [None] * len(models)

    def work(model):
        try:
            return archive.device_record(model["id"])
        except Exception as exc:                   # offline, or the archive is down
            logging.getLogger(__name__).warning("reading %s: %s", _model_name(model), exc)
            return None

    found = background.each(
        parent, models, work,
        lambda index, model: tr("Reading {model}'s inputs ({number} of {all})...",
                                model=_model_name(model), number=index + 1,
                                all=len(models)), title=translated(TITLE))
    return list(found) + [None] * (len(models) - len(found))


def offer_after_import(parent, project: dict) -> bool:
    """An import's offer to look its devices up: only on a remote whose configuration
    does not keep each device's model, and only for devices that say none and send
    enough codes to be matched by more than chance."""
    from .. import remotes

    try:
        if remotes.for_project(project).can("device_models"):
            return False
    except LookupError:
        return False
    indices = [index for index, device in enumerate(project.get("devices") or [])
               if device_match.worth_looking_up(device)]
    return look_up(parent, project, indices, ask=True) if indices else False
