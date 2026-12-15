"""The size gate in the window (gui/space_dialogs.py, gui/tabs.py, gui/flash_file.py):
nothing past the safe size is written or saved without the tick box, and nothing past
the true limit at all; Cancel writes nothing and leaves no file behind."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

import projects
from afterglow import remotes, space

SMALL_650 = {"measures": [{"id": "image", "true": 2000, "safe": 1000}]}


def _report(used):
    profile = replace(remotes.get("harmony-650"), space=SMALL_650)
    return space.judge(profile, b"x" * used)


# --- the tick box --------------------------------------------------------------------

def test_flash_stays_off_until_the_box_is_ticked_and_cancel_is_the_default(qapp_or_skip):
    from afterglow.gui.space_dialogs import OverSafeDialog
    from afterglow.qt.QtWidgets import QDialog, QDialogButtonBox
    report = _report(1500)
    assert report.zone == space.OVER_SAFE
    dialog = OverSafeDialog(None, report, "Harmony 650", "flash")
    cancel = dialog.findChild(QDialogButtonBox).button(
        QDialogButtonBox.StandardButton.Cancel)
    assert cancel.isDefault()
    assert not dialog.go.isEnabled()
    dialog.go.click()                          # a disabled button does nothing
    assert dialog.result() != QDialog.DialogCode.Accepted
    dialog.tick.setChecked(True)
    assert dialog.go.isEnabled()
    dialog.tick.setChecked(False)
    assert not dialog.go.isEnabled()
    dialog.tick.setChecked(True)
    dialog.go.click()
    assert dialog.result() == QDialog.DialogCode.Accepted


def test_cancel_in_the_tick_box_dialog_is_a_no(qapp_or_skip, tmp_path, monkeypatch):
    from afterglow.gui import space_dialogs
    from afterglow.qt.QtWidgets import QDialog
    built = tmp_path / "a.ezhex"
    built.write_bytes(b"built")
    monkeypatch.setattr(space, "judge_file", lambda profile, path: _report(1500))
    asked = []
    monkeypatch.setattr(space_dialogs.OverSafeDialog, "exec",
                        lambda self: asked.append(self) or QDialog.DialogCode.Rejected)
    profile = remotes.get("harmony-650")
    assert space_dialogs.fits(None, profile, built, "flash") is False
    assert len(asked) == 1
    monkeypatch.setattr(space_dialogs.OverSafeDialog, "exec",
                        lambda self: QDialog.DialogCode.Accepted)
    assert space_dialogs.fits(None, profile, built, "flash") is True


def test_past_the_true_limit_there_is_no_way_on(qapp_or_skip, tmp_path, monkeypatch):
    from afterglow.gui import space_dialogs
    monkeypatch.setattr(space, "judge_file", lambda profile, path: _report(2500))
    refused = []
    monkeypatch.setattr(space_dialogs, "refuse", lambda *args: refused.append(args))
    monkeypatch.setattr(space_dialogs.OverSafeDialog, "exec",
                        lambda self: pytest.fail("no tick box past the true limit"))
    assert space_dialogs.fits(None, remotes.get("harmony-650"), tmp_path / "a", "save") \
        is False
    assert refused and refused[0][3] == "saved"


# --- Flash and Export in the window ----------------------------------------------------

class _Settings:
    def save(self):
        pass

    def missing(self):
        return []


@pytest.fixture
def tab(qapp_or_skip, tmp_path, monkeypatch):
    """An Update tab whose builds write a small file (or refuse, `outcome`)."""
    from afterglow.gui import tabs

    outcome = {"refuse": None, "too_many": None, "builds": []}

    class Worker:
        def __init__(self, _root, project):
            self.out = Path(project["settings"]["out_file"])
            self.welcome = project["settings"].get("welcome")
            self._slots = {}
            outcome["builds"].append(self)
            for name in ("log", "success", "failure", "too_big", "too_many"):
                setattr(self, name, _Signal(self._slots, name))

        def start(self):
            if outcome["refuse"] is not None:
                self._slots["too_big"](outcome["refuse"])
                return
            if outcome["too_many"] is not None:
                self._slots["too_many"](outcome["too_many"])
                return
            self.out.write_bytes(b"built")
            self._slots["success"]()

    monkeypatch.setattr(tabs, "ConfigBuildWorker", Worker)
    monkeypatch.setattr(tabs, "user_folder", lambda kind: tmp_path / kind)
    (tmp_path / "generated").mkdir()
    monkeypatch.setattr(tabs.QMessageBox, "question",
                        lambda *a, **k: tabs.QMessageBox.StandardButton.Yes)
    project = projects.project_for("harmony-650")
    widget = tabs.UpdateTab(project, _Settings())
    monkeypatch.setattr(widget, "_confirm_experimental",
                        lambda profile: tmp_path / "backup.ezhex")
    monkeypatch.setattr(tabs.QMessageBox, "warning", lambda *a, **k: pytest.fail(
        f"a message box: {a[1:3]}"))
    widget.outcome = outcome
    yield widget
    from afterglow.gui import busy
    if busy.holder() is widget:
        busy.give(widget)


class _Signal:
    def __init__(self, slots, name):
        self.slots, self.name = slots, name

    def connect(self, slot):
        self.slots[self.name] = slot


def _answer(monkeypatch, fits_answer, why=None):
    """The space check's answer after a build: go on, or `why` not (DECLINED unless
    given)."""
    from afterglow.gui import space_dialogs
    asked = []
    verdict = space_dialogs.GO if fits_answer else (why or space_dialogs.DECLINED)
    monkeypatch.setattr(space_dialogs, "outcome",
                        lambda *args, **kw: asked.append(args) or verdict)
    return asked


def test_cancel_after_the_build_deletes_it_and_writes_nothing(tab, monkeypatch):
    asked = _answer(monkeypatch, False)
    written = []
    monkeypatch.setattr(tab, "_run", lambda op, **kw: written.append(op))
    tab.flash()
    assert len(asked) == 1 and asked[0][3] == "flash"
    assert written == []
    assert not any(build.out.exists() for build in tab.outcome["builds"])
    assert ("The configuration was not written: it is over the remote's safe size, and "
            "you chose not to go on.") in tab.log_box.toPlainText()
    from afterglow.gui import busy
    assert busy.holder() is None


def test_a_built_file_past_the_true_limit_is_logged_as_not_fitting(tab, monkeypatch):
    """Refused after the build (space_dialogs.outcome) is not the person's choice: the log
    says which happened."""
    from afterglow.gui import space_dialogs
    _answer(monkeypatch, False, space_dialogs.REFUSED)
    monkeypatch.setattr(tab, "_run", lambda op, **kw: None)
    tab.flash()
    log = tab.log_box.toPlainText()
    assert "The configuration was not written: it does not fit on the remote." in log
    assert "you chose" not in log


def test_a_build_the_remote_cannot_hold_is_refused_in_its_own_dialog(tab, monkeypatch):
    from afterglow.gui import space_dialogs
    report = _report(2500)
    tab.outcome["refuse"] = space.TooBig(report, "Harmony 650")
    refused = []
    monkeypatch.setattr(space_dialogs, "refuse", lambda *args: refused.append(args))
    written = []
    monkeypatch.setattr(tab, "_run", lambda op, **kw: written.append(op))
    tab.flash()
    assert written == []
    assert refused and refused[0][1] is report and refused[0][3] == "flashed"
    assert "The configuration was not built - nothing was sent to the remote." in (
        tab.log_box.toPlainText())
    from afterglow.gui import busy
    assert busy.holder() is None


def test_a_count_over_its_limit_gets_a_dialog_as_a_size_does(tab, monkeypatch):
    """limits.TooMuch at Flash: said in a dialog of its own, like space.TooBig, not as a
    failed build in the log."""
    from afterglow.gui import space_dialogs
    said = 'Device "TV" has 300 commands; this remote holds at most 255.'
    tab.outcome["too_many"] = said
    refused = []
    monkeypatch.setattr(space_dialogs, "refuse_counts",
                        lambda *args: refused.append(args))
    written = []
    monkeypatch.setattr(tab, "_run", lambda op, **kw: written.append(op))
    tab.flash()
    assert written == []
    assert refused and refused[0][1] == said and refused[0][3] == "flashed"
    assert "FAILED" not in tab.log_box.toPlainText()
    from afterglow.gui import busy
    assert busy.holder() is None


def test_the_build_worker_tells_a_count_limit_from_a_failure(qapp_or_skip, monkeypatch):
    from afterglow import build_service, limits
    from afterglow.gui.build_service import BuildWorker
    row = limits.Limit("commands_per_device", "commands", 300, 255, 'Device "TV"',
                       "Remove commands it does not need.")

    def over(self, project):
        raise limits.TooMuch([row])

    monkeypatch.setattr(build_service.ConfigBuildService, "build", over)
    worker = BuildWorker(Path("."), {})
    got = []
    worker.too_many.connect(got.append)
    worker.failure.connect(lambda text: got.append(("failure", text)))
    worker.run()
    assert got == [limits.message([row])]


def test_the_count_dialog_names_the_remote_and_what_did_not_happen():
    title, heading, body = space.count_refusal("Device \"TV\" has 300 commands.",
                                               "Harmony 650", "saved")
    assert title == "Too much for the remote"
    assert heading == ("This configuration has more than the Harmony 650 can hold, so "
                       "it was not saved.")
    assert body == "Device \"TV\" has 300 commands."


@pytest.mark.parametrize("fits_answer", [False, True])
def test_export_puts_a_file_where_asked_only_once_it_is_accepted(tab, monkeypatch,
                                                                tmp_path, fits_answer):
    _answer(monkeypatch, fits_answer)
    chosen = tmp_path / "chosen" / "mine.ezhex"
    chosen.parent.mkdir()
    tab.export_to(chosen)
    assert chosen.exists() is fits_answer
    staged = tab.outcome["builds"][0].out
    assert staged.parent == tmp_path / "generated" and staged != chosen
    assert not staged.exists()                    # moved, or deleted on Cancel


def test_export_refused_by_the_build_leaves_nothing_where_asked(tab, monkeypatch,
                                                               tmp_path):
    from afterglow.gui import space_dialogs
    tab.outcome["refuse"] = space.TooBig(_report(2500), "Harmony 650")
    refused = []
    monkeypatch.setattr(space_dialogs, "refuse", lambda *args: refused.append(args))
    chosen = tmp_path / "mine.ezhex"
    tab.export_to(chosen)
    assert not chosen.exists()
    assert refused[0][3] == "saved"


def test_an_export_refused_by_the_build_says_it_was_not_saved(tab, monkeypatch,
                                                              tmp_path):
    """An Export sends nothing to a remote: its log says the file was not saved, not
    that nothing was sent to the remote, as a refused write's does."""
    from afterglow.gui import space_dialogs
    tab.outcome["refuse"] = space.TooBig(_report(2500), "Harmony 650")
    monkeypatch.setattr(space_dialogs, "refuse", lambda *args: None)
    tab.export_to(tmp_path / "mine.ezhex")
    log = tab.log_box.toPlainText()
    assert "The configuration was not saved." in log
    assert "sent to the remote" not in log and "was not built" not in log


def test_an_export_over_a_count_limit_says_it_was_not_saved(tab, monkeypatch, tmp_path):
    from afterglow.gui import space_dialogs
    tab.outcome["too_many"] = 'Device "TV" has 300 commands; this remote holds at most 255.'
    monkeypatch.setattr(space_dialogs, "refuse_counts", lambda *args: None)
    tab.export_to(tmp_path / "mine.ezhex")
    log = tab.log_box.toPlainText()
    assert "The configuration was not saved." in log
    assert "sent to the remote" not in log


def test_a_flash_over_a_count_limit_still_says_nothing_was_sent(tab, monkeypatch):
    from afterglow.gui import space_dialogs
    tab.outcome["too_many"] = 'Device "TV" has 300 commands; this remote holds at most 255.'
    monkeypatch.setattr(space_dialogs, "refuse_counts", lambda *args: None)
    monkeypatch.setattr(tab, "_run", lambda op, **kw: None)
    tab.flash()
    assert "The configuration was not built - nothing was sent to the remote." in (
        tab.log_box.toPlainText())


# --- Flash a Configuration File -------------------------------------------------------

def test_a_file_flashed_as_it_is_is_judged_by_its_remote(qapp_or_skip, tmp_path,
                                                         monkeypatch):
    from afterglow import prewrite
    from afterglow.build_service import ConfigBuildService
    from afterglow.gui import flash_file, space_dialogs
    project = projects.project_for("harmony-650")
    project["settings"]["out_file"] = str(tmp_path / "a.ezhex")
    path = Path(ConfigBuildService(tmp_path, lambda _m: None, record=False).build(project))
    asked = []
    monkeypatch.setattr(space_dialogs, "fits", lambda parent, profile, p, action, skin:
                        asked.append((profile.id, p, action)) or False)
    assert flash_file._fits(None, path) is False
    assert asked == [("harmony-650", path, "flash")]
    # a file no profile names is left to the write's own checks
    monkeypatch.setattr(prewrite, "read", lambda p: prewrite.Plan(path=p, payload=b"x",
                                                                   profile=None))
    assert flash_file._fits(None, path) is True
    assert len(asked) == 1
