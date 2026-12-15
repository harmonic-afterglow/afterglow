"""Stopping a build no one wants any more (cancel.py): only at points where stopping is
safe, and never leaving BUILD_LOCK held - a held lock stops every later build, the space
bar's, Flash's and Export's, until the application restarts."""
from __future__ import annotations

import random
import threading
import time

import pytest

import projects
from afterglow import build_service


class _HookedLock:
    """BUILD_LOCK with a hook run right after an acquire has succeeded: a cancel
    arriving at exactly that moment, which timing luck alone rarely gives."""

    def __init__(self, hook):
        self.real, self.hook = threading.RLock(), hook

    def acquire(self, blocking=True, timeout=-1):
        got = self.real.acquire(blocking, timeout)
        if got:
            self.hook()
        return got

    def release(self):
        self.real.release()

    def __enter__(self):
        self.acquire()
        return self

    def __exit__(self, *exc):
        self.release()

    def free(self) -> bool:
        if self.real.acquire(blocking=False):
            self.real.release()
            return True
        return False


def test_a_measure_cancelled_just_as_it_gets_the_lock_lets_the_lock_go(
        qapp_or_skip, tmp_path, monkeypatch):
    from afterglow.gui.space_meter import _Measure
    worker = _Measure(1, projects.project_for("harmony-650"), tmp_path)
    fired = []

    def cancel_now():
        if not fired and threading.current_thread() is not threading.main_thread():
            fired.append(1)
            worker.cancel()
    lock = _HookedLock(cancel_now)
    monkeypatch.setattr(build_service, "BUILD_LOCK", lock)
    shown = []
    worker.done.connect(lambda *a: shown.append(a))
    worker.start()
    assert worker.wait(20000)
    assert fired
    assert lock.free(), "the cancelled measure left BUILD_LOCK held"
    assert shown == []


def test_cancelling_a_build_that_waits_for_the_lock_never_leaves_it_held():
    """Hundreds of times: a build waits for BUILD_LOCK while another holds it; the
    cancel and the other's release come in any order. Afterwards the lock is free."""
    from afterglow import cancel
    rng = random.Random(14)
    for _ in range(300):
        held, release = threading.Event(), threading.Event()
        stop = threading.Event()
        outcome = []

        def holder():
            with build_service.build_lock():
                held.set()
                release.wait(5)

        def waiter():
            with cancel.watching(stop):
                try:
                    with build_service.build_lock():
                        for _step in range(1000):
                            cancel.checkpoint()
                            time.sleep(0.0005)
                    outcome.append("built")
                except cancel.Cancelled:
                    outcome.append("stopped")
        first = threading.Thread(target=holder)
        first.start()
        assert held.wait(5)
        second = threading.Thread(target=waiter)
        second.start()
        time.sleep(rng.random() * 0.004)
        actions = [release.set, stop.set]
        rng.shuffle(actions)
        actions[0]()
        time.sleep(rng.random() * 0.004)
        actions[1]()
        first.join(5)
        second.join(5)
        assert not second.is_alive() and outcome in (["built"], ["stopped"])
        assert build_service.BUILD_LOCK.acquire(blocking=False), "the lock was left held"
        build_service.BUILD_LOCK.release()


def test_a_build_s_lock_wait_keeps_an_outer_level_it_already_holds():
    """BUILD_LOCK is reentrant: a cancel while a nested build waits for nothing (it holds
    the lock already) must not drop the outer level."""
    from afterglow import cancel
    stop = threading.Event()
    with build_service.build_lock():
        with cancel.watching(stop):
            stop.set()
            with pytest.raises(cancel.Cancelled):
                with build_service.build_lock():
                    cancel.checkpoint()
        # still held once, by this outer level
        assert build_service.BUILD_LOCK._is_owned()
    assert build_service.BUILD_LOCK.acquire(blocking=False)
    build_service.BUILD_LOCK.release()


@pytest.mark.parametrize("remote", ["harmony-900", "harmony-1100"])
def test_a_900_or_1100_build_reaches_a_checkpoint_in_every_step_per_device(remote, tmp_path,
                                                                          monkeypatch):
    """An oversized 900 project went 40 s between checkpoints (lowering its devices'
    commands, then assembling the files), so a measure no one wanted ran on that long.
    Each of those steps now checks between devices."""
    import inspect
    import threading

    from afterglow import cancel
    from afterglow.build_service import ConfigBuildService
    from projects import project_for
    seen = set()
    real = cancel.checkpoint

    def noted():
        seen.add(inspect.stack()[1].function)
        real()
    monkeypatch.setattr(cancel, "checkpoint", noted)
    project = project_for(remote)
    project["settings"]["out_file"] = "x.ezhex"
    with cancel.watching(threading.Event()):
        ConfigBuildService(tmp_path, record=False, refuse=False).build(project)
    wanted = {"build_project", "build"} | (
        {"lower_devices", "_recognise_recordings", "prepare_devices"}
        if remote == "harmony-900" else {"_lower_for_playback"})
    assert wanted <= seen, wanted - seen
