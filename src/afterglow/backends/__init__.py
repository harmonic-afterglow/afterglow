"""Load the implementation selected by a remote profile.

The rest of Afterglow deals in portable devices, signals and protocol definitions.  A
backend is the one deliberately narrow place where those meanings become a particular
remote's command bytes, protocol tables and configuration tree.  Backends are loaded by
the name in ``RemoteProfile.backend``; callers must never import a concrete
backend themselves.

Keeping the registry dynamic matters.  A hard-coded ``harmony_pk`` import in the builder
would make the profile field decorative and a second backend impossible without editing
the supposedly portable layer.  The small runtime contract below turns that declaration
into an actual extension point while keeping the core free of third-party dependencies.
"""
from __future__ import annotations

import re
from functools import lru_cache
from importlib import import_module
from pathlib import Path
from .contracts import BuildContext as BuildContext
from .contracts import BuildResult as BuildResult
from .contracts import ImportResult as ImportResult

REQUIRED = ("build_project", "import_project")

# This backend is identified by the ``PK\x03\x04`` magic at the start of its ezhex
# payload. ``harmony-z`` and the briefly used structural name ``harmony-ziptree`` were
# never Logitech format names. Keep both as read aliases for private projects/native
# evidence created before the magic-based name was adopted.
ALIASES = {
    "harmony-z": "harmony-pk",
    "harmony-ziptree": "harmony-pk",
}


def get(name: str):
    """Return one backend implementation behind the two-operation contract."""
    if not isinstance(name, str) or not name.strip():
        raise LookupError("remote profile does not name an infrared backend")
    canonical = ALIASES.get(name.strip(), name.strip())
    return _get_canonical(canonical)


@lru_cache
def _get_canonical(canonical: str):
    module_name = canonical.replace("-", "_")
    try:
        backend = import_module(f"{__name__}.{module_name}.backend")
    except ModuleNotFoundError as exc:
        expected = f"{__name__}.{module_name}"
        if exc.name not in (expected, f"{expected}.backend"):
            raise
        raise LookupError(f"unknown infrared backend {canonical!r}") from None
    if all(callable(getattr(backend, name, None)) for name in REQUIRED):
        return backend

    from . import v1
    missing = [name for name in v1.REQUIRED if not callable(getattr(backend, name, None))]
    if missing:
        raise TypeError(
            f"infrared backend {canonical!r} is incomplete; missing "
            f"{', '.join(missing)}")
    return v1.Backend(backend)


def for_profile(profile):
    """Resolve the backend named by a ``RemoteProfile``."""
    # The fallback keeps old in-memory profiles readable during the schema migration.
    name = getattr(profile, "backend", "") or (profile.infrared or {}).get("backend")
    return get(name)


def translations(profile) -> tuple[str, ...]:
    """The languages `profile`'s remote has a translation in, as gettext codes, found by
    its backend (`translations()`: the `locale/<language>.po` files beside it) - so adding
    a file adds the language. None for a remote whose languages are its firmware's, which
    its profile lists."""
    try:
        found = getattr(for_profile(profile), "translations", None)
    except LookupError:
        return ()
    return tuple(found()) if callable(found) else ()


def theme_pictures(profile, theme: str) -> dict[str, list[Path | None]]:
    """The theme of this name's own files for each kind of picture `profile`'s owner can
    choose too, "background" and "slideshow": one place for each picture the remote has of
    its own, None in it where the theme leaves that. Nothing for a theme that is not on
    this computer or cannot be read. The backend's `theme_pictures(scaffold, folder)`
    knows which of a theme's files they are."""
    from .. import build_service, themes
    found = getattr(for_profile(profile), "theme_pictures", None)
    folder = themes.path(profile.id, theme)
    scaffold = build_service.find_scaffold(profile.id) if found and folder else None
    if scaffold is None:
        return {}
    try:
        return found(Path(scaffold), folder)
    except (OSError, ValueError, AttributeError, TypeError):     # a build says what is wrong
        return {}


def limits(profile, project) -> list:
    """How much of each counted thing ``project`` uses on `profile`'s remote, as
    `afterglow.limits.Limit` rows from its backend's ``limits(project, profile)``; none
    for a backend that counts nothing. A build refuses a project over any of them
    (limits.check); a space display shows them as used / maximum (limits.most)."""
    found = getattr(for_profile(profile), "limits", None)
    return list(found(project, profile)) if callable(found) else []


def counted_by_building(profile, project) -> list:
    """The limits.Limit rows a backend's own build counts (limits.count), building
    ``project`` into a scratch folder that is then removed: for a backend whose counts
    are known only once its generator has laid them out. Stops at the first one over."""
    import contextlib
    import io
    import shutil
    import tempfile
    from copy import deepcopy
    from pathlib import Path

    from .. import limits, paths, themes
    from ..build_service import find_scaffold

    work = Path(tempfile.mkdtemp(prefix="afterglow_limits_"))
    project = deepcopy(project)
    project.setdefault("settings", {})["out_file"] = str(work / "limits.ezhex")
    context = BuildContext(root=paths.root(), log=lambda _message: None,
                           find_scaffold=find_scaffold, find_theme=themes.path)
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            return limits.measured(
                lambda: for_profile(profile).build_project(project, profile, context))
    finally:
        shutil.rmtree(work, ignore_errors=True)


def drawn_labels(profile, project, kind: str, labels: list) -> list | None:
    """How `profile`'s remote's build would draw each of ``labels`` - an activity's
    "favourites" or its "activity_buttons", in their places' order, None where nothing
    is drawn (a favourite shown by its logo, a gap) - measured by the backend's own
    build in the project's font or theme: a list of ``{"lines": [...], "cut": bool}``,
    or None per label. None for a backend that does not draw these itself: a remote whose
    own firmware sets the text (the 900, the 1100) cuts it where no build can tell.
    The editors mark a tile whose name will be cut (favourites_sheet, activity_sheet)."""
    found = getattr(for_profile(profile), "drawn_labels", None)
    if not callable(found):
        return None
    from .. import paths, themes
    from ..build_service import find_scaffold
    context = BuildContext(root=paths.root(), log=lambda _message: None,
                           find_scaffold=find_scaffold, find_theme=themes.path)
    try:
        return found(project, profile, kind, list(labels), context)
    except Exception:                       # an unbuildable project: no marks, not a stop
        import logging
        logging.getLogger(__name__).info("drawn_labels: not measured", exc_info=True)
        return None


def cut_label(label: str, lines: list) -> bool:
    """Whether ``lines``, as a build drew ``label``, leave any of it out: the same
    characters, spaces and the hyphens of a break aside, or it was cut."""
    def bare(text):
        return re.sub(r"[\s\-\u00ad]", "", text)
    return bare("".join(lines)) != bare(str(label))


def screen_gaps(profile) -> bool:
    """Whether `profile`'s remote can leave a place on a page of buttons empty. A
    backend's format says so (`SCREEN_GAPS`): one whose pages fill their places in turn
    closes a gap up."""
    return bool(getattr(for_profile(profile), "SCREEN_GAPS", False))


def rf_link(profile):
    """The RF blaster pairing for `profile`'s remote, or None if it has no RF.

    None both for a remote whose profile does not offer RF blasters and for a backend
    that has no pairing to offer: either way there is nothing to pair with.
    """
    if "rf_blasters" not in profile.settings_fields:
        return None
    provider = getattr(for_profile(profile), "rf_link", None)
    return provider() if callable(provider) else None


def installed() -> list[str]:
    """Every backend package present, discovered rather than listed."""
    from pkgutil import iter_modules
    from pathlib import Path

    root = Path(__file__).resolve().parent
    return sorted(info.name.replace("_", "-") for info in iter_modules([str(root)])
                  if info.ispkg and not info.name.startswith("_"))


def for_legacy_device(spec: dict):
    """The backend that recognises a pre-portable device record.

    Reading a legacy record needs that architecture's knowledge of block ids and command
    framing, so some backend has to do it - but naming one here would make it
    undeletable. `device_json.to_project_device` used to call
    ``backends.get("harmony-pk")`` directly, which meant removing that backend broke
    loading *any* old device file, including ones another architecture might own.
    Backends declare what they recognise instead, via an optional ``claims_legacy``.
    """
    claimants = []
    for name in installed():
        try:
            backend = get(name)
        except (LookupError, TypeError):
            continue
        claim = getattr(backend, "claims_legacy", None)
        if callable(claim) and claim(spec):
            claimants.append((name, backend))
    if len(claimants) > 1:
        raise LookupError(
            "more than one backend claims this legacy device record: "
            f"{', '.join(name for name, _backend in claimants)}")
    if not claimants:
        raise LookupError(
            f"no installed backend recognises device schema {spec.get('schema')!r}; "
            f"installed: {', '.join(installed()) or 'none'}")
    return claimants[0][1]
