"""The window of what takes the space and its build thread: stopped on close and on a new
project, never waited for on the window's thread, and a stale result never shown."""
from __future__ import annotations

import threading
import time

import pytest

import projects


def _settle(app, until, seconds=5.0):
    end = time.monotonic() + seconds
    while not until() and time.monotonic() < end:
        app.processEvents()
        time.sleep(0.01)
    return until()


def test_a_split_waiting_for_another_build_stops_when_cancelled(qapp_or_skip, tmp_path):
    """Waiting on BUILD_LOCK (the bar's measure, a Flash) takes the cancel at once
    rather than after the other build ends."""
    from afterglow import build_service
    from afterglow.gui.space_detail import _Split
    held, release = threading.Event(), threading.Event()

    def other_build():
        with build_service.BUILD_LOCK:
            held.set()
            release.wait(20)
    other = threading.Thread(target=other_build)
    other.start()
    try:
        assert held.wait(5)
        worker = _Split(projects.project_for("harmony-650"), tmp_path)
        shown = []
        worker.done.connect(lambda *a: shown.append(a))
        worker.start()
        time.sleep(0.3)                          # it is waiting for the lock now
        assert worker.isRunning()
        worker.cancel()
        assert worker.wait(2000), "the cancel waited for the other build to end"
        assert shown == []
    finally:
        release.set()
        other.join()


class _Thread:
    def __init__(self, log, name, ends_after_cancel=True):
        self.log, self.name, self.ends = log, name, ends_after_cancel
        self.running = True

    def isRunning(self):
        return self.running

    def cancel(self):
        self.log.append(("cancel", self.name))
        if self.ends:
            self.running = False

    def wait(self, msecs=None):
        self.log.append(("wait", self.name, msecs is None))
        if msecs is None:
            self.running = False
        return not self.running


def test_closing_cancels_both_builds_before_waiting_for_either():
    from types import SimpleNamespace

    from afterglow.gui.app import MainWindow
    log = []
    meter, split = _Thread(log, "meter"), _Thread(log, "split", ends_after_cancel=False)
    window = SimpleNamespace(
        space_meter=SimpleNamespace(cancel=lambda: (meter.cancel(), meter)[1]),
        _detail=SimpleNamespace(cancel_build=lambda: (split.cancel(), split)[1]),
        hide=lambda: log.append(("hide",)))
    MainWindow._stop_builds(window, msecs=50)
    assert log[:2] == [("cancel", "meter"), ("cancel", "split")]
    # the split did not end in time: the window hides, then waits without a limit
    assert ("hide",) in log
    assert log.index(("hide",)) < log.index(("wait", "split", True))


def _fake_breakdown(project):
    from afterglow import space_detail as sd
    used = 1_000 + len(project.get("devices") or [])
    return [sd.Breakdown("image", used, 10_000, 11_000, [
        sd.Part('Device "TV"', used, sd.DEVICE, key=("device", "tv")),
        sd.Part("Free, up to the safe size", 10_000 - used, sd.FREE)])]


@pytest.fixture
def stuck(monkeypatch):
    """Breakdowns that wait in a library call (where a stop cannot reach them) until
    the test lets them go; each returns a breakdown sized by the project's devices."""
    from afterglow import space_detail as sd
    gates, started = [], []

    def breakdown(project, root, built=None):
        gate = threading.Event()
        gates.append(gate)
        started.append(len(project.get("devices") or []))
        gate.wait(10)
        return _fake_breakdown(project)
    monkeypatch.setattr(sd, "breakdown", breakdown)
    return gates, started


def _dialog(tmp_path, devices=1):
    from afterglow.gui.space_detail import DetailDialog
    project = {"devices": [{"id": str(i)} for i in range(devices)], "settings": {}}
    return DetailDialog(None, project, tmp_path, "Harmony 650")


def test_an_edit_while_it_measures_never_waits_on_the_window_s_thread(
        qapp_or_skip, tmp_path, stuck):
    app = qapp_or_skip
    gates, started = stuck
    dialog = _dialog(tmp_path, devices=1)
    assert _settle(app, lambda: len(started) == 1)
    begun = time.monotonic()
    dialog.measure({"devices": [{"id": "a"}, {"id": "b"}], "settings": {}})
    assert time.monotonic() - begun < 0.5, "the window waited for the old build"
    gates[0].set()                       # the old one ends; the new one starts then
    assert _settle(app, lambda: len(started) == 2)
    assert started == [1, 2]
    gates[1].set()
    assert _settle(app, lambda: bool(dialog.views))
    # only the newest project's result is shown
    assert dialog.views[0].breakdown.used == 1_002
    dialog.close()


def test_it_splits_again_only_when_the_project_or_its_number_changed(
        qapp_or_skip, tmp_path, monkeypatch):
    """Every bar measure - the recheck on each focus change included - reaches the
    window; a second full build for each was the cost. A save's stamp is no change."""
    from afterglow import space, space_detail as sd
    from afterglow.gui import space_detail as window
    app = qapp_or_skip
    started = []

    def breakdown(project, root, built=None):
        started.append(project)
        return _fake_breakdown(project)
    monkeypatch.setattr(sd, "breakdown", breakdown)
    monkeypatch.setattr(window, "RESPLIT_MS", 50)
    project = {"devices": [{"id": "a"}], "settings": {}}
    dialog = window.DetailDialog(None, project, tmp_path, "Harmony 650")
    assert _settle(app, lambda: bool(dialog.views))

    def report(used):
        return space.Report((space.Reading("image", used, 10_000, 11_000),))

    def settle_quiet():
        end = time.monotonic() + 0.3
        while time.monotonic() < end:
            app.processEvents()
            time.sleep(0.01)
    dialog.refresh(project, report(1_001))                       # a recheck, same number
    dialog.refresh(dict(project, saved_by="9.9"), report(1_001))  # a save
    settle_quiet()
    assert len(started) == 1
    changed = {"devices": [{"id": "a"}, {"id": "b"}], "settings": {}}
    dialog.refresh(changed, report(1_002))
    dialog.refresh(changed, report(1_002))                       # twice: one build
    settle_quiet()
    assert len(started) == 2
    dialog.refresh(changed, report(1_500))      # a logo edited on disk: the number moved
    settle_quiet()
    assert len(started) == 3
    dialog.close()


def test_closing_the_window_during_a_breakdown_stops_it_and_shows_nothing(
        qapp_or_skip, tmp_path, monkeypatch):
    from afterglow import space_detail as sd
    app = qapp_or_skip
    started = threading.Event()

    def breakdown(project, root, built=None):
        started.set()
        from afterglow import cancel
        while True:                      # work with a checkpoint per step, as a build's
            cancel.checkpoint()          # limits.count is
            time.sleep(0.001)
    monkeypatch.setattr(sd, "breakdown", breakdown)
    dialog = _dialog(tmp_path)
    assert started.wait(5)
    worker = dialog.worker
    dialog.close()
    assert worker.wait(2000), "the breakdown went on after the window closed"
    for _ in range(10):
        app.processEvents()
    assert dialog.views == [] and dialog.worker is None


def test_while_it_measures_a_moving_bar_shows_it_is_working(qapp_or_skip, tmp_path, stuck):
    app = qapp_or_skip
    gates, started = stuck
    dialog = _dialog(tmp_path, devices=1)
    dialog.show()
    assert _settle(app, lambda: len(started) == 1)
    assert dialog.status.text() == "Measuring..." and dialog.busy.isVisible()
    assert dialog.busy.maximum() == 0                   # moving, no number
    gates[0].set()
    assert _settle(app, lambda: bool(dialog.views))
    assert not dialog.busy.isVisible() and not dialog.status.isVisible()
    assert dialog.status.text() == ""            # a screen reader finds no "Measuring..."
    dialog.close()


def test_one_measure_is_shown_without_a_tab_widget_and_several_with_one(
        qapp_or_skip, tmp_path, stuck):
    """The 650 has one measure; in a tab widget with its bar hidden, macOS left the
    tabs' band empty above it. It is shown on its own; several measures get tabs."""
    import types

    from afterglow import space_detail as sd
    app = qapp_or_skip
    gates, started = stuck
    dialog = _dialog(tmp_path, devices=1)
    assert _settle(app, lambda: len(started) == 1)
    gates[0].set()
    assert _settle(app, lambda: bool(dialog.views))
    assert dialog.pages.currentWidget() is dialog.single
    assert dialog.tabs.count() == 0 and dialog.current_view() is dialog.views[0]
    assert _settle(app, lambda: dialog.worker is None)
    two = _fake_breakdown({}) + [sd.Breakdown("zip", 10, 100, 110, [
        sd.Part('Device "TV"', 10, sd.DEVICE, key=("device", "tv"))])]
    worker = object()                     # as if this result came from the running one
    dialog.worker = worker
    dialog.sender = types.MethodType(lambda self: worker, dialog)
    dialog._shown(two, "")
    assert dialog.pages.currentWidget() is dialog.tabs and dialog.tabs.count() == 2
    assert dialog.single.layout().count() == 0
    dialog.worker = None
    dialog.close()


def test_opened_again_on_the_same_project_it_shows_the_last_breakdown_at_once(
        qapp_or_skip, tmp_path, stuck):
    """A big 1100 took 30 s to split again each time the window was opened. The same
    project with the same numbers shows the last breakdown without building; a changed
    project, or changed numbers (a picture edited on disk), splits again."""
    from afterglow.gui.space_detail import DetailDialog
    app = qapp_or_skip
    gates, started = stuck
    DetailDialog._last = None
    project = {"devices": [{"id": "1"}], "settings": {}}
    first = DetailDialog(None, project, tmp_path, "Harmony 650", numbers={"image": 1_001})
    assert _settle(app, lambda: len(started) == 1)
    gates[0].set()
    assert _settle(app, lambda: bool(first.views))
    first.close()
    again = DetailDialog(None, project, tmp_path, "Harmony 650", numbers={"image": 1_001})
    again.resize(980, 620)
    again.show()
    assert _settle(app, lambda: bool(again.views))
    assert again.views[0].breakdown.used == 1_001
    heading = again.views[0].heading
    app.processEvents()
    # sized for the width it got, not a narrow one; and the line under it, when it has
    # nothing to say, takes no room: no blank space around the heading
    assert heading.height() <= heading.heightForWidth(heading.width()) + 4
    assert again.views[0].left_out.isHidden() == (again.views[0].left_out.text() == "")
    assert len(started) == 1 and again.worker is None            # nothing built
    again.close()
    moved = DetailDialog(None, project, tmp_path, "Harmony 650", numbers={"image": 2_000})
    assert _settle(app, lambda: len(started) == 2)                 # split again
    gates[1].set()
    assert _settle(app, lambda: moved.worker is None)
    moved.close()
    DetailDialog._last = None


def test_a_window_opened_while_the_bar_measures_takes_the_bar_s_build(
        qapp_or_skip, tmp_path, stuck, monkeypatch):
    """Clicked while the bar still said Measuring..., the window opens on its Measuring
    page and builds; once the bar's build of the same project arrives, the window drops
    its own and splits the bar's."""
    from afterglow.gui import space_meter
    app = qapp_or_skip
    gates, started = stuck
    dialog = _dialog(tmp_path, devices=1)
    assert _settle(app, lambda: len(started) == 1)
    assert dialog.status.text() == "Measuring..." and not dialog._using_built
    project = {"devices": [{"id": "0"}], "settings": {}}
    monkeypatch.setattr(space_meter, "built_for", lambda p: tmp_path / "bar.ezhex")
    dialog.refresh(project, None)
    assert dialog._pending is not None           # its own split stopped for the bar's
    gates[0].set()
    assert _settle(app, lambda: len(started) == 2)
    assert dialog._using_built
    gates[1].set()
    assert _settle(app, lambda: bool(dialog.views))
    dialog.close()


def test_a_superseded_split_that_fails_says_nothing(qapp_or_skip, tmp_path, monkeypatch):
    """A split copying the bar's kept build while a newer measure replaces it can fail;
    stopped already, it emits nothing and logs nothing."""
    from afterglow import space_detail as sd
    from afterglow.gui.space_detail import _Split
    monkeypatch.setattr(sd, "breakdown", lambda project, root, built=None: (_ for _ in ())
                        .throw(FileNotFoundError("replaced")))
    split = _Split({"devices": [], "settings": {}}, tmp_path)
    said = []
    split.done.connect(lambda *args: said.append(args))
    split.cancel()
    split.run()
    qapp_or_skip.processEvents()
    assert said == []


def test_a_kept_build_replaced_meanwhile_is_built_instead(tmp_path):
    """Not superseded: the copy of a kept build that has gone falls back to building."""
    import contextlib
    import io

    import projects
    from afterglow import space_detail as sd
    project = projects.project_for("harmony-900")
    with contextlib.redirect_stdout(io.StringIO()):
        parts = sd.breakdown(project, tmp_path, built=tmp_path / "gone.ezhex")
    assert parts


def test_a_split_s_uncaught_error_still_says_it_failed(qapp_or_skip, tmp_path,
                                                        monkeypatch):
    from afterglow.gui import space_detail as gsd
    monkeypatch.setattr(gsd._Split, "work", lambda self: (_ for _ in ()).throw(
        RuntimeError("outside the try")))
    split = gsd._Split({"devices": []}, tmp_path)
    said = []
    split.done.connect(lambda *args: said.append(args))
    split.run()
    qapp_or_skip.processEvents()
    assert said == [(None, "outside the try")]
