"""What takes the space: a built configuration split by what the owner made (space.py).

The space bar says how full the remote is; this says what fills it. Each measure the bar
shows (space.KINDS) is split into parts, and the parts always add up to the bar's own
number for the same build - nothing estimated, nothing counted twice:

- a **device** or an **activity**: what the owner made, with its own sub-parts (its
  commands, its screen buttons, its favourites and their logos...);
- **Fixed**: what every configuration carries, whatever the project holds;
- **Shared**: what several devices or activities use, counted once - removing one of its
  users does not free it, removing all of them does. Opened, it names each item's users;
- an **other** row: something that belongs to no one owner (the 900's one file of all
  sequences, the 650's window padding), named for what it is;
- **Free**: up to the safe size (added here, from the profile).

A backend that can split its build offers `space_breakdown(project, profile, build)`:
`build(project)` builds the project as the bar's measure does and returns the built file;
the backend returns {measure: [Part, ...]} for the top level. One that cannot is left out,
and the window keeps its simple popup (gui/space_bar.py).

The text here is what an owner reads: plain words, plain ASCII.
"""
from __future__ import annotations

import copy
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from .i18n import tr

DEVICE, ACTIVITY, PART, FIXED, SHARED, OTHER, FREE = (
    "device", "activity", "part", "fixed", "shared", "other", "free")
OWNED = (DEVICE, ACTIVITY)


@dataclass
class Part:
    """One row of the breakdown, and one cell of the picture where it is owned."""

    name: str
    size: int
    kind: str = PART
    key: tuple | None = None         # ("device", id) or ("activity", id): opens its editor
    children: list = field(default_factory=list)
    note: str = ""                   # said on hover, after the size
    pictures: int = 0                # of its size, how much is pictures
    users: tuple = ()                # a shared item: the names of what uses it
    also_shared: list = field(default_factory=list)   # [(size, (other users...))]

    def walk(self):
        yield self
        for child in self.children:
            yield from child.walk()


@dataclass
class Breakdown:
    """One measure, split."""

    measure: str                     # space.KINDS
    used: int                        # the bar's number for this build
    safe: int
    true: int | None                 # None: no limit past the safe one is known
    parts: list                      # top level, largest first; Free last
    counted: bool = False            # memory: a count, said in % of the safe count
    unit: str = ""                   # what that count counts, if the profile says

    @property
    def left_out(self) -> int:
        """What the picture does not show: what no owner made (Fixed, other rows)."""
        return sum(p.size for p in self.parts if p.kind in (FIXED, OTHER))


class NotSplit(ValueError):
    """The parts did not add up to the measure: no breakdown is shown rather than a
    wrong one."""


def available(profile) -> bool:
    """Whether this remote's builds can be split (its backend offers space_breakdown)."""
    from . import backends, space
    if not space.measures(profile):
        return False
    try:
        backend = backends.for_profile(profile)
    except (LookupError, TypeError):
        return False
    return callable(getattr(backend, "space_breakdown", None))


def breakdown(project: dict, root: Path, built: Path | None = None) -> list[Breakdown]:
    """Build the project as the bar measures it (welcome.most) and split each measure,
    past the true limit too (nothing built here is written). Raises what the build
    raises (limits.TooMuch) and NotSplit. `built`: the bar's own build of this same
    project, split instead of building again where the backend splits a finished file
    (SPACE_BREAKDOWN_READS_FILE: the 900 and 1100; the 650 follows its build as it runs,
    so it builds)."""
    from . import backends, remotes, space, welcome
    from .build_service import ConfigBuildService

    profile = remotes.for_project(project)
    backend = backends.for_profile(profile)
    split = getattr(backend, "space_breakdown", None)
    if split is None:
        raise NotSplit(f"the {profile.model}'s builds cannot be split yet")
    from . import work_folder
    folder = work_folder.mkdtemp("detail-")
    try:
        reuse = built is not None and Path(built).is_file() and getattr(
            backend, "SPACE_BREAKDOWN_READS_FILE", False)

        def build(variant: dict) -> Path:
            if reuse:
                try:
                    return Path(shutil.copy2(built, folder / "detail.ezhex"))
                except OSError:
                    pass       # replaced by a newer measure meanwhile: build it here
            from . import cancel
            cancel.checkpoint()          # a split no one wants any more stops here
            variant = copy.deepcopy(variant)
            variant.setdefault("settings", {})["out_file"] = str(folder / "detail.ezhex")
            # measured, never written: past the true limit it is split all the same
            return Path(ConfigBuildService(root, record=False, refuse=False)
                        .build_result(variant).artifact)
        project = copy.deepcopy(welcome.most(project))
        artifact, tops = split(project, profile, build)
        report = space.judge_file(profile, artifact)
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    out = []
    for reading in (report.readings if report else ()):
        parts = tops.get(reading.kind)
        if parts is None:
            continue
        total = sum(p.size for p in parts)
        if total != reading.used:
            raise NotSplit(f"{reading.kind}: the parts add up to {total:,}, the measure "
                           f"is {reading.used:,}")
        for part in parts:
            _check(part)
        parts = sorted(parts, key=_order)
        if reading.used < reading.safe:
            parts.append(Part(tr("Free, up to the safe size"), reading.safe - reading.used,
                              FREE, note=tr("What can still be added before the bar is full.")))
        out.append(Breakdown(reading.kind, reading.used, reading.safe, reading.true, parts,
                             counted=reading.counted, unit=reading.unit))
    return out


def _order(part: Part):
    return (part.kind in (FIXED, OTHER, SHARED), -part.size, part.name.lower())


def _check(part: Part) -> None:
    """A part's children add up to it, all the way down; they are sorted largest first."""
    if part.children:
        total = sum(c.size for c in part.children)
        if total != part.size:
            raise NotSplit(f"{part.name}: its parts add up to {total:,}, not {part.size:,}")
        part.children.sort(key=lambda c: (-c.size, c.name.lower()))
        for child in part.children:
            _check(child)


def shared_rows(shared: dict, names: dict, what: str | None = None) -> Part | None:
    """The Shared row from {(item name, frozenset(owner keys)): size}: one child per item,
    its users named; each user's row is told what it also uses (`also_shared`, filled by
    `tell_users`)."""
    if not shared:
        return None
    children = []
    for (item, users), n in shared.items():
        named = tuple(sorted(names.get(u, str(u)) for u in users))
        children.append(Part(item, n, PART, users=named,
                             note=tr("Used by {names}.", names=", ".join(named))))
    return Part(what or tr("Shared by several (counted once)"), sum(c.size for c in children),
                SHARED, children=children,
                note=tr("Used by several devices or activities and counted once: removing "
                        "one of them does not free it, removing all of them does."))


def tell_users(parts: list, shared: dict, names: dict) -> None:
    """Each owner's row learns what it also uses that is counted in Shared."""
    by_key = {p.key: p for p in parts if p.key is not None}
    totals: dict = {}
    for (_item, users), n in shared.items():
        for user in users:
            others = tuple(sorted(names.get(u, str(u)) for u in users if u != user))
            totals.setdefault(user, {}).setdefault(others, 0)
            totals[user][others] += n
    for key, rows in totals.items():
        if key in by_key:
            by_key[key].also_shared = sorted(((n, o) for o, n in rows.items()), reverse=True)


def owner_name(kind: str, label: str) -> str:
    return tr('Device "{name}"', name=label) if kind == DEVICE else \
        tr('Activity "{name}"', name=label)
