"""The space bar's background measure (gui/space_meter.py): one build at a time, a stale
result dropped, and a build never deleted while it runs."""
from __future__ import annotations

import threading
import time
from dataclasses import replace

import pytest

import projects


@pytest.fixture
def held_builds(monkeypatch, tmp_path):
    """Builds that run until the test lets them go, each answering with no artifact. Only
    the test's own meter's: a window an earlier test left can still start its measure, and
    that one counted here made two builds of one, now and then."""
    from afterglow import build_service, space

    gates: list[threading.Event] = []

    def build_result(self, project):
        if self.root != tmp_path:
            raise RuntimeError("another test's build")
        gate = threading.Event()
        gates.append(gate)
        gate.wait(10)
        raise RuntimeError("held build")

    monkeypatch.setattr(build_service.ConfigBuildService, "build_result", build_result)
    monkeypatch.setattr(space, "judge_file", lambda profile, path: None)
    return gates


def _settle(app, until, seconds=5.0):
    end = time.monotonic() + seconds
    while not until() and time.monotonic() < end:
        app.processEvents()
        time.sleep(0.01)
    return until()


def _meter(tmp_path):
    from afterglow import remotes
    from afterglow.gui.space_meter import SpaceMeter
    project = projects.project_for("harmony-650")
    meter = SpaceMeter(tmp_path)
    meter.consider(project, remotes.for_project(project))
    meter._timer.stop()
    return meter, project


def test_a_build_ending_does_not_take_the_next_one_with_it(qapp_or_skip, tmp_path,
                                                            held_builds):
    """Qt says a thread is not running before its `finished` reaches the window's thread;
    a build started in that gap must not be the one the first build's `finished` deletes."""
    app = qapp_or_skip
    meter, _project = _meter(tmp_path)
    meter._start()
    first = meter._worker
    assert _settle(app, lambda: len(held_builds) == 1)
    held_builds[0].set()
    first.wait(5000)                     # ended; its `finished` not yet delivered
    assert not first.isRunning()
    meter._start()                        # the debounce fires in the gap
    second = meter._worker
    assert second is not first
    assert _settle(app, lambda: len(held_builds) == 2)
    for _ in range(20):                   # first's queued `finished` arrives now
        app.processEvents()
    assert meter._worker is second
    assert second.isRunning()
    held_builds[1].set()
    assert second.wait(5000)
    assert _settle(app, lambda: meter._worker is None)


def test_a_result_for_a_project_since_changed_is_dropped(qapp_or_skip, tmp_path,
                                                        held_builds):
    from afterglow import remotes
    app = qapp_or_skip
    meter, project = _meter(tmp_path)
    shown, stale = [], []
    meter.measured.connect(lambda *args: shown.append(args))
    meter.stale.connect(lambda: stale.append(1))
    meter._start()
    assert _settle(app, lambda: len(held_builds) == 1)
    changed = dict(project, name="Changed while it was measured")
    meter.consider(changed, remotes.for_project(changed))
    meter._timer.stop()
    assert stale == [1]
    held_builds[0].set()
    assert _settle(app, lambda: meter._worker is None)
    assert shown == []                    # the old project's number is never shown
    meter._start()
    assert _settle(app, lambda: len(held_builds) == 2)
    held_builds[1].set()
    assert _settle(app, lambda: len(shown) == 1)
    assert shown[0][1] == "held build"


def test_the_same_project_again_is_not_measured_again(qapp_or_skip, tmp_path):
    from afterglow import remotes
    meter, project = _meter(tmp_path)
    stale = []
    meter.stale.connect(lambda: stale.append(1))
    saved = dict(project, saved_by="9.9.9")       # a save stamps the version only
    meter.consider(saved, remotes.for_project(saved))
    assert stale == []
    assert not meter._timer.isActive()


def test_closing_stops_a_long_build_at_once(qapp_or_skip, tmp_path, monkeypatch):
    """A big project's build takes most of a minute; closing the window stops it rather
    than waiting for it, and nothing is shown for it."""
    from afterglow import build_service
    app = qapp_or_skip
    started, steps = threading.Event(), []

    def long_build(self, project):
        started.set()
        from afterglow import cancel
        with build_service.build_lock():
            for step in range(60_000):       # a minute of work, a checkpoint per step
                cancel.checkpoint()          # as limits.count is, per command
                steps.append(step)
                time.sleep(0.001)
        raise AssertionError("the build was not stopped")

    monkeypatch.setattr(build_service.ConfigBuildService, "build_result", long_build)
    meter, _project = _meter(tmp_path)
    shown = []
    meter.measured.connect(lambda *args: shown.append(args))
    meter._start()
    worker = meter._worker
    assert started.wait(5)
    begun = time.monotonic()
    assert meter.stop()
    assert time.monotonic() - begun < 2
    assert not worker.isRunning()
    assert len(steps) < 10_000
    assert build_service.BUILD_LOCK.acquire(timeout=1)   # let go on the way out
    build_service.BUILD_LOCK.release()
    for _ in range(20):
        app.processEvents()
    assert shown == []


@pytest.mark.parametrize("remote", ["harmony-900", "harmony-1100"])
def test_a_build_leaves_the_application_s_working_folder_alone(remote, tmp_path,
                                                               monkeypatch):
    """The meter builds in a thread 1.2 s after every edit; a working folder changed for
    the build would be changed for the whole window meanwhile."""
    import os

    from afterglow.build_service import ConfigBuildService
    moved = []
    monkeypatch.setattr(os, "chdir", lambda path: moved.append(path))
    project = projects.project_for(remote)
    project["settings"]["out_file"] = "relative.ezhex"
    artifact = ConfigBuildService(tmp_path, record=False).build(project)
    assert moved == []
    assert artifact == tmp_path / "relative.ezhex" and artifact.is_file()


def test_switching_to_a_remote_without_limits_drops_the_running_measure(
        qapp_or_skip, tmp_path, held_builds):
    from afterglow import remotes
    app = qapp_or_skip
    meter, project = _meter(tmp_path)
    shown = []
    meter.measured.connect(lambda *args: shown.append(args))
    meter._start()
    assert _settle(app, lambda: len(held_builds) == 1)
    meter.consider(project, replace(remotes.for_project(project), space={}))
    held_builds[0].set()
    assert _settle(app, lambda: meter._worker is None)
    assert shown == []          # the old remote's counts never reach the Limits marker


def test_coming_back_to_the_window_measures_again_without_greying(qapp_or_skip,
                                                                  tmp_path,
                                                                  held_builds):
    """A logo or theme file edited in another program changes no project JSON; the bar
    measures again when the window is used again, and keeps its number meanwhile."""
    app = qapp_or_skip
    meter, _project = _meter(tmp_path)
    shown, stale = [], []
    meter.measured.connect(lambda *args: shown.append(args))
    meter.stale.connect(lambda: stale.append(1))
    meter.recheck()
    assert _settle(app, lambda: len(held_builds) == 1)
    meter.recheck()                       # already measuring: not a second build
    held_builds[0].set()
    assert _settle(app, lambda: len(shown) == 1)
    assert stale == [] and len(held_builds) == 1


def test_a_project_opened_after_another_is_never_shown_with_the_other_s_number(
        qapp_or_skip, tmp_path, monkeypatch):
    """Opening the 222-device 900 after a small one, the bar greyed the small one's
    "Memory 22%" for the minute the new one took; it says Measuring... instead."""
    from afterglow.gui import app as app_module
    window = app_module.MainWindow.__new__(app_module.MainWindow)
    window._space = {"report": object(), "problem": "x", "stale": True, "remote": "r",
                     "limits": [1]}
    forgotten = []
    window.space_meter = type("M", (), {"forget": lambda self: forgotten.append(1)})()
    for name in ("_show_state", "_show_tabs"):
        monkeypatch.setattr(window, name, lambda: None, raising=False)
    for tab in ("devices_tab", "activities_tab", "settings_tab"):
        setattr(window, tab, type("T", (), {"refresh": lambda self: None})())
    window.update_tab = type("U", (), {"refresh": lambda self: None,
                                       "log_box": type("L", (), {"clear": lambda s: None})()})()
    app_module.MainWindow._reload_tabs(window)
    assert window._space["report"] is None and window._space["problem"] == ""
    assert window._space["limits"] == [] and forgotten == [1]


def test_a_theme_chosen_on_remote_settings_is_measured_before_a_save(qapp_or_skip,
                                                                    monkeypatch):
    """The tab's choices reached the project only with a save, and the bar kept the number
    of the theme before."""
    from afterglow.gui import app as app_module
    project = {"settings": {}}
    window = app_module.MainWindow.__new__(app_module.MainWindow)
    window.project = project
    window.settings_tab = type("S", (), {
        "save": lambda self: project["settings"].update(theme_folder="Dusk")})()
    measured = []
    monkeypatch.setattr(window, "_show_state", lambda: measured.append(
        dict(project["settings"])), raising=False)
    app_module.MainWindow._settings_changed(window)
    assert window._dirty and measured == [{"theme_folder": "Dusk"}]


def test_forget_measures_the_same_project_again(qapp_or_skip, tmp_path):
    meter, project = _meter(tmp_path)
    from afterglow import remotes
    profile = remotes.for_project(project)
    meter.consider(project, profile)
    generation = meter._generation
    meter.consider(project, profile)
    assert meter._generation == generation            # the same: not measured again
    meter.forget()
    meter.consider(project, profile)
    assert meter._generation == generation + 1
    meter.cancel()


def test_a_new_project_stops_the_measure_of_the_old_one(qapp_or_skip, tmp_path,
                                                         monkeypatch):
    """The 222-device 900's measure ran on for a minute after another project was opened,
    and the new one's waited for it. Its number would be dropped, so it is stopped."""
    from afterglow import build_service, cancel, remotes
    app = qapp_or_skip
    started = []

    def build_result(self, project):
        started.append(len(project.get("devices") or []))
        while True:                       # a long build, checking as builds do
            cancel.checkpoint()
            time.sleep(0.01)
    monkeypatch.setattr(build_service.ConfigBuildService, "build_result", build_result)
    meter, project = _meter(tmp_path)
    meter._start()
    old = meter._worker
    assert _settle(app, lambda: len(started) == 1)
    other = dict(project, devices=list(project["devices"])[:1])
    meter.consider(other, remotes.for_project(other))
    assert _settle(app, lambda: not old.isRunning(), seconds=2.0)
    meter.cancel()
    meter.wait()


def test_the_measure_keeps_its_build_for_the_same_project_only(tmp_path):
    from afterglow.gui import space_meter
    artifact = tmp_path / "m.ezhex"
    artifact.write_bytes(b"built")
    project = {"devices": [{"id": "1"}], "settings": {}}
    space_meter._keep(project, artifact)
    kept = space_meter.built_for(project)
    assert kept is not None and kept.read_bytes() == b"built" and kept != artifact
    assert space_meter.built_for(dict(project, devices=[])) is None
    space_meter._keep(dict(project, devices=[]), artifact)
    assert not kept.exists()                     # the older build is not kept
    space_meter._forget_built()
    assert space_meter.built_for(project) is None


def test_a_project_past_the_true_limit_still_leaves_its_build_for_the_window(
        qapp_or_skip, tmp_path):
    """A refused build's file is removed; the bar's measure is not refused (it only
    measures), so the 222-device 900's breakdown could use it instead of building."""
    from afterglow import remotes, space
    from afterglow.gui import space_meter
    app = qapp_or_skip
    project = projects.project_for("harmony-900")
    profile = remotes.for_project(project)
    measures = [dict(m) for m in profile.space["measures"]]
    for m in measures:
        m["safe"], m["true"] = 1, 2                  # everything is past the true limit
    shown = []
    meter = space_meter.SpaceMeter(tmp_path)
    meter.measured.connect(lambda *args: shown.append(args))
    from dataclasses import replace
    tight = replace(profile, space={"measures": measures})
    import afterglow.remotes as r
    original = r.for_project
    r.for_project = lambda p: tight
    try:
        meter.consider(project, tight)
        meter._timer.stop()
        meter._start()
        assert _settle(app, lambda: bool(shown), seconds=60)
    finally:
        r.for_project = original
    report = shown[0][0]
    assert report is not None and report.zone == space.OVER_TRUE
    assert space_meter.built_for(project) is not None
    meter.cancel()
    meter.wait()
    space_meter._forget_built()


def test_an_error_a_worker_does_not_catch_still_ends_it_finished(qapp_or_skip,
                                                                  monkeypatch):
    """Stoppable.run is the last resort: an error outside work()'s own try is logged and
    said through failed(), so nothing waits on the thread for ever."""
    from afterglow.gui import space_meter
    measure = space_meter._Measure(1, {"devices": []}, None)
    monkeypatch.setattr(measure, "_measure", lambda: (_ for _ in ()).throw(
        RuntimeError("unexpected")))
    said = []
    measure.done.connect(lambda *args: said.append(args))
    measure.run()
    qapp_or_skip.processEvents()
    assert said == [(1, None, "unexpected", [])]


def test_a_stopped_worker_s_error_says_nothing(qapp_or_skip, monkeypatch):
    from afterglow.gui import space_meter
    measure = space_meter._Measure(1, {"devices": []}, None)
    monkeypatch.setattr(measure, "_measure", lambda: (_ for _ in ()).throw(
        RuntimeError("unexpected")))
    said = []
    measure.done.connect(lambda *args: said.append(args))
    measure.cancel()
    measure.run()
    qapp_or_skip.processEvents()
    assert said == []


def _measure_with_no_room(app, tmp_path):
    """Runs a measure of a 900 project; what it said, and the bar shown with it."""
    from afterglow.gui import space_meter
    from afterglow.gui.space_bar import SpaceBar
    bar = SpaceBar()
    bar.show_report(None, True, "", "Harmony 900")
    assert bar.text_shown() == "Measuring..."
    measure = space_meter._Measure(1, projects.project_for("harmony-900"), tmp_path)
    said = []
    measure.done.connect(lambda *args: said.append(args))
    measure.run()
    app.processEvents()
    assert len(said) == 1
    generation, report, problem, _rows = said[0]
    assert generation == 1 and report is None
    assert problem.startswith(space_meter.NO_ROOM)
    bar.show_report(report, False, problem, "Harmony 900")
    assert bar.text_shown() == "Not measured"
    tip = bar.toolTip()
    assert "disk may be full" in tip and "cannot write" in tip and tip.isascii()
    return problem


@pytest.mark.skipif(__import__("sys").platform == "win32"
                    or getattr(__import__("os"), "geteuid", lambda: 1)() == 0,
                    reason="permissions do not refuse here")
def test_no_writable_work_or_temp_folder_says_not_measured(qapp_or_skip, tmp_path,
                                                          monkeypatch):
    import os
    import tempfile

    from afterglow import work_folder
    work = tmp_path / "cache" / "work"
    work.mkdir(parents=True)
    systmp = tmp_path / "systmp"
    systmp.mkdir()
    monkeypatch.setattr(work_folder, "root", lambda: work)
    monkeypatch.setattr(work_folder, "_mine", {"path": None, "handle": None})
    monkeypatch.setattr(tempfile, "tempdir", str(systmp))
    os.chmod(work, 0o500)
    os.chmod(systmp, 0o500)
    try:
        _measure_with_no_room(qapp_or_skip, tmp_path)
    finally:
        os.chmod(work, 0o700)
        os.chmod(systmp, 0o700)


def test_a_disk_filling_up_mid_session_says_not_measured(qapp_or_skip, tmp_path,
                                                        monkeypatch):
    import errno
    import tempfile

    from afterglow import work_folder
    monkeypatch.setattr(work_folder, "root", lambda: tmp_path / "cache" / "work")
    monkeypatch.setattr(work_folder, "_mine", {"path": None, "handle": None})
    work_folder.folder()                       # made while there was room
    real = tempfile.mkdtemp

    def full(*args, dir=None, **kwargs):
        if dir is not None:
            raise OSError(errno.ENOSPC, "No space left on device")
        return real(*args, **kwargs)
    monkeypatch.setattr(tempfile, "mkdtemp", full)
    try:
        assert "No space left" in _measure_with_no_room(qapp_or_skip, tmp_path)
    finally:
        monkeypatch.setattr(tempfile, "mkdtemp", real)
        work_folder.remove_mine()
