"""Dispatch an extracted configuration to its remote architecture backend."""
import contextlib
import shutil
import tempfile
from pathlib import Path

from . import backends, project_devices, remotes


def import_result(extracted_dir, out_file=None, name=None):
    """Read an extracted configuration without discarding backend evidence. ``name`` is
    the configuration's, for what the import keeps of it (its pictures); by default the
    folder's."""
    header_path = Path(extracted_dir) / ".ezhex_header"
    profile = (remotes.identify(header_path.read_bytes()) if header_path.is_file()
               else remotes.default())
    result = backends.for_profile(profile).import_project(
        extracted_dir, profile, {"out_file": out_file, "name": name})
    # The remote it came off is the remote it is for, until somebody migrates it.
    result.project.setdefault("settings", {})["remote"] = profile.id
    # One remote sold under several skin numbers - a Harmony 665 is a 650 that says 75 -
    # keeps the one it came off, which a build of it says again.
    if header_path.is_file():
        skin = remotes.identity_of(header_path.read_bytes()).get("skin")
        if skin in profile.other_skins:
            result.project["settings"]["skin"] = skin
    # Its keys are bound as the configuration had them; none is free to fill.
    for device in result.project.get("devices") or []:
        device[project_devices.KEYS_FILLED] = True
    return result


def build_project(extracted_dir, out_file=None):
    """Compatibility entry point returning only the portable project model."""
    return import_result(extracted_dir, out_file=out_file).project


def _wrap_bare(raw: bytes) -> bytes | None:
    """The file in an `.ezhex` envelope, from the first backend that recognises it bare."""
    seen = set()
    for profile in remotes.load_all():
        try:
            backend = backends.for_profile(profile)
        except (LookupError, TypeError):
            continue
        wrap = getattr(backend, "wrap_bare", None)
        if not callable(wrap) or id(backend) in seen:
            continue
        seen.add(id(backend))
        wrapped = wrap(raw)
        if wrapped is not None:
            return wrapped
    return None


def _unpack(path, tree: Path, bare: Path) -> Path:
    """Unpack the file into `tree`, and say which file was read. One with no envelope at
    all - a Harmony 1000's jar, as the remote keeps it - is wrapped by the backend that
    knows it, if one does: into `bare`, under its own name, so whatever is said of it
    afterwards names the file the person chose."""
    from . import ezhex
    try:
        ezhex.unpack(str(path), str(tree), log=ezhex.quiet)
        return Path(path)
    except ezhex.NotAnEzhex:
        wrapped = _wrap_bare(Path(path).read_bytes())
        if wrapped is None:
            raise
    bare.mkdir()
    source = bare / Path(path).name
    source.write_bytes(wrapped)
    ezhex.unpack(str(source), str(tree), log=ezhex.quiet)
    return source


def _imported_folder(parent: Path, name: str, assets: list[dict]) -> Path:
    """Where an import's pictures go: `parent/name`, or `name-2`, `name-3`... when that
    already holds a different picture under one of the same file names - an earlier
    project imported from a file of the same name keeps its own pictures."""
    def fits(folder: Path) -> bool:
        for asset in assets:
            there = folder / Path(asset["name"]).name
            if there.exists() and there.read_bytes() != Path(asset["source"]).read_bytes():
                return False
        return True

    folder, number = parent / name, 2
    while not fits(folder):
        folder, number = parent / f"{name}-{number}", number + 1
    return folder


@contextlib.contextmanager
def _said_for_the_person(path):
    """What stops an import, as the person reads it (problems.py). A file that is not a
    configuration, or is damaged - by its own checksum, checked once here rather than
    by whichever format check inside it fires first - says so; a remote Afterglow does
    not support, and anything written for the person, pass as they are. Anything else
    from a file that checks out whole is something Afterglow does not understand: a
    fault, with the file asked for."""
    from . import ezhex, limits, problems, remotes
    try:
        yield
    except (problems.Problem, remotes.UnknownRemote, limits.TooMuch, OSError):
        raise
    except ezhex.NotAnEzhex as exc:
        raise problems.Problem(problems.say("file.not_configuration",
                                            file=f"'{Path(path).name}'"),
                               details=str(exc)) from exc
    except Exception as exc:
        details = f"{type(exc).__name__}: {exc}"
        unknown = _unknown_remote(path)
        if unknown is not None:                  # the payload sniffer hid it: say that
            raise unknown from exc
        if _damaged(path):
            raise problems.Problem(problems.say("file.damaged", file=f"'{Path(path).name}'"),
                                   details=details) from exc
        raise problems.Fault(problems.say("import.not_understood",
                                          file=f"'{Path(path).name}'"),
                             details=details) from exc


def _unknown_remote(path):
    """The remotes.UnknownRemote the file's header names, if it names one no profile
    has: unpacking asks the payload what it is when the header's remote is unknown, and
    that answer, not the header's, is what stopped it."""
    from . import ezhex
    try:
        header = ezhex.read(Path(path).read_bytes()).header
        remotes.identify(header)
    except remotes.UnknownRemote as exc:
        return exc if getattr(exc, "identity", None) else None
    except Exception:                                   # noqa: BLE001 - not this case
        return None
    return None


def _damaged(path) -> bool:
    """Whether the file fails its own checksum, or is shorter than it says it is."""
    from . import ezhex
    try:
        _header, payload, declared, outside = ezhex.read(Path(path).read_bytes())
    except Exception:                                   # noqa: BLE001 - not whole either
        return True
    return outside < 0 or (declared is not None and ezhex.checksum(payload) != declared)


def import_file(path, name=None):
    """Import a configuration file. It is unpacked into a temporary folder that is gone
    afterwards, so nothing is left beside the file; the pictures the project uses are
    copied to `Logos/Imported/<name>` first, where the project then finds them."""
    from . import paths

    name = name or Path(path).stem
    with tempfile.TemporaryDirectory(prefix="afterglow-import-") as work:
        tree = Path(work) / "tree"
        with _said_for_the_person(path):
            source = _unpack(path, tree, Path(work) / "bare")
        with _said_for_the_person(source):
            result = import_result(str(tree), name=name)
        copied = [asset for asset in result.project.get("assets") or []
                  if Path(asset.get("source") or "").is_absolute()
                  and Path(asset["source"]).is_relative_to(work)]
        kept = _imported_folder(paths.logos_dir() / "Imported", name, copied)
        for asset in copied:
            kept.mkdir(parents=True, exist_ok=True)
            target = kept / Path(asset["name"]).name
            shutil.copy2(asset["source"], target)
            asset["source"] = str(target)
    # An image that carries the project it was built from (the 800's mark) hands back
    # what an older build saved, typed values as text included.
    from . import project_devices
    project_devices.typed_values_as_numbers(result.project)
    return result
