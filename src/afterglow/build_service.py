"""Build orchestration. Headless on purpose: building a config must not require Qt,
so the CLI, the examples and the tests can all use it.
"""
from __future__ import annotations

import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Callable

from .i18n import tr
from . import paths

# One build at a time: the space bar builds in the background (gui/space_meter.py), and
# a Flash or Export started meanwhile waits for it rather than sharing the builders'
# caches with it.
BUILD_LOCK = threading.RLock()


def find_scaffold(remote_id: str, root: Path | None = None) -> Path | None:
    """Where this remote's scaffold lives, or None.

    Looked for beside the package first, so a packaged application carries its own,
    then next to the caller's root and up the tree for a checkout. The caller used to
    pass a directory two levels below the repository, which sent the search into the
    package and produced a "no scaffold" error for a scaffold that was present.
    """
    here = Path(__file__).resolve().parent
    candidates = [paths.scaffolds(), here / "scaffolds", here.parent / "scaffolds"]
    if root is not None:
        root = Path(root).resolve()
        candidates.append(root / "scaffolds")
        candidates.extend(parent / "scaffolds" for parent in root.parents)
    for folder in candidates:
        scaffold = folder / remote_id
        if scaffold.is_dir():
            return scaffold
    return None


@contextmanager
def build_lock():
    """BUILD_LOCK, waited for in short steps with a checkpoint between them (cancel.py):
    a stopped build that is waiting for another to end stops at once, and it stops
    before taking the lock, so it never leaves the lock held. Reentrant, as BUILD_LOCK
    is: an outer level the thread holds is kept."""
    from . import cancel
    while not BUILD_LOCK.acquire(timeout=0.05):
        cancel.checkpoint()
    try:
        yield
    finally:
        BUILD_LOCK.release()


class ConfigBuildService:
    def __init__(self, root: Path, log: Callable[[str], None] | None = None,
                 record: bool = True, refuse: bool = True):
        self.root = root
        self.log = log or (lambda _message: None)
        # False for a build only measured (the space bar): no line in the log file
        self.record = record
        # False only for a build that is measured and thrown away (what takes the
        # space, space_detail.py): past the true limit it is still split. Every write
        # and every saved file is refused there (fits, prewrite.fits)
        self.refuse = refuse

    def build(self, project: dict) -> Path:
        """Compatibility entry point returning only the completed artifact path."""
        return self.build_result(project).artifact

    def build_result(self, project: dict):
        """Build while retaining backend validation, change and provenance evidence."""
        with build_lock():
            return self._build_result(project)

    def _build_result(self, project: dict):
        from . import backends, remotes, themes

        # Which remote is this for, and may it be built? An experimental profile is built
        # and written, the Flash tab warning first; a read-only one is neither, and one
        # whose profile turns writing off (`write_off`) is built and exported.
        profile = remotes.for_project(project)
        profile.require_buildable()
        backend = backends.for_profile(profile)
        context = backends.BuildContext(
            root=self.root,
            log=self.log,
            find_scaffold=find_scaffold,
            find_theme=themes.path,
        )
        from . import migrate, project_devices
        # a command picked as an input for a device with none is that input (a project
        # loaded or edited does this already; a copy, so the caller's is untouched)
        from copy import deepcopy
        project = deepcopy(project)
        for line in project_devices.inputs_from_commands(project):
            self.log(tr("NOTE: {note}", note=line))
        project, left_out = migrate.without_unsendable(project, profile)
        for line in left_out:
            self.log(line)                        # a whole sentence, "was left out"
        for device in project.get("devices") or []:
            conflict = next(project_devices.key_conflicts(device, profile), None)
            if conflict:
                from .problems import Problem
                raise Problem(conflict)
        # what the remote's format can hold: a project over any of it is refused, each
        # place named (limits.py) - here, unless the backend's own build counts it as
        # it goes (LIMITS_IN_BUILD), which would otherwise build twice
        if not getattr(backend, "LIMITS_IN_BUILD", False):
            from . import limits
            limits.check(backends.limits(profile, project))
        from . import cancel
        cancel.checkpoint()
        result = backend.build_project(project, profile, context)
        cancel.checkpoint()
        if self.refuse:
            fits(result.artifact, profile, project)
        # Packing is the last step a backend reports; without this the log stops at
        # "Packing -> ..." and a finished build reads as one that hung.
        name = Path(result.artifact).name
        self.log(tr("Built {file}. It can be exported; writing to this remote is off.", file=name)
                 if profile.write_off else
                 tr("Built {file}. It is ready to write.", file=name))
        if self.record:
            log_build(result.artifact, profile, project)
        return result


def fits(artifact, profile, project) -> None:
    """Past the remote's true limit (its profile's "space", space.py) the build is
    refused and its file removed: space.TooBig, saying how far over and what to remove.
    Between the safe and the true limit the build stands; the window asks before
    writing or saving it (gui/space_dialogs.py), and every write checks it again
    (prewrite.fits)."""
    from . import remotes, space
    report = space.judge_file(profile, artifact)
    if report is not None and report.zone == space.OVER_TRUE:
        Path(artifact).unlink(missing_ok=True)
        skin = (project.get("settings") or {}).get("skin")
        raise space.TooBig(report, remotes.model_name(profile, skin))


def log_build(artifact, profile, project) -> None:
    """One line in the log file for a build: the remote and skin it is for, its sizes and
    its checksum, and its file's name. A report of "the remote does the wrong thing"
    then says which build it was, and the file sent with it can be told apart from
    another."""
    import logging

    from . import ezhex, remotes
    path = Path(artifact)
    skin = (project.get("settings") or {}).get("skin") or profile.skin
    try:
        raw = path.read_bytes()
        contents = ezhex.read(raw)
        checksum = f"0x{contents.declared:08X}" if contents.declared is not None \
            else "none declared"
        sizes = f"{len(raw)} bytes, payload {len(contents.payload)}"
    except (OSError, ValueError) as exc:
        sizes, checksum = "not read back", type(exc).__name__
    logging.getLogger("afterglow.build").info(
        "Built for %s (skin %s): %s, checksum %s - %s",
        remotes.model_name(profile, skin), skin, sizes, checksum, path.name)
