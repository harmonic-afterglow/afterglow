"""The Harmony 1000 backend: build a configuration from a project.

A build generates the user's whole setup - the IR store, the device states, the activities
and every screen built from them - onto Logitech's platform from the scaffold
(generate.py); the fixed screens' words come in the project's language (catalogue.py).
Importing reads a configuration back into a project (importing.py). The remote profile
`library/remotes/harmony-1000/profile.json` names this backend.

The remote keeps its configuration as the bare jar `/usr/appl/config/Config.EzHex`, and
libconcord's read path fetches it so. The artifact is that jar in the short header of
Logitech's Update.EZHex (ezhex.wrap): `concordance -C` reads the header, and the remote
took a build so wrapped (WriteRegion(4)) and read it back byte for byte.

Format reference: docs/harmony_1000/configuration.md, docs/harmony_1000/generating.md, docs/harmony_1000/importing.md
"""

from __future__ import annotations

from pathlib import Path

from ...i18n import tr, trn
from ... import backend_notes
from ..contracts import BuildResult

SCAFFOLD = "harmony-1000"


def import_project(source, profile=None, context=None):
    """Read a configuration back into a portable project (importing.py).

    ``source`` is where the configuration is: an unpacked tree (its payload is read
    through the profile's carrier), a directory holding the jar, or the file itself -
    the bare jar as the remote keeps it, or the jar in an `.ezhex` envelope, as a build
    writes it and as Afterglow saves a read.
    """
    from . import importing
    from ..contracts import ImportResult
    payload, notes = _unwrapped(_payload_bytes(source, profile))
    # favourites' logos go to the owner's logos folder, by the configuration's name
    from ... import paths
    name = ((context or {}).get("name") or Path(str(source)).name.removesuffix("_extracted")
            or "imported")
    reader = importing.Reader(payload, paths.logos_dir() / "Imported" / name)
    project = reader.project()
    settings = project.setdefault("settings", {})
    settings["remote"] = getattr(profile, "id", None) or SCAFFOLD
    from . import theming
    theme = theming.recognised(reader.config, settings["remote"])
    if theme:
        settings["theme_folder"] = theme
    return ImportResult(project=project, warnings=tuple(notes + list(reader.notes)))


def wrap_bare(raw: bytes) -> bytes | None:
    """A bare configuration jar - as the remote keeps it, and as a copy fetched off it
    over FTP is - in the envelope an import reads, for the remote its manifest names;
    None when it is not one (importer.import_file asks each backend)."""
    from ... import ezhex, remotes
    from . import config
    if raw[:4] != b"PK\x03\x04":
        return None
    try:
        manifest = config.read(raw).manifest()
    except Exception:  # noqa: BLE001 - another remote's zip, or no jar at all
        return None
    skin, arch = manifest.get("Skin", ""), manifest.get("Architecture", "")
    if not (skin.isdigit() and arch.isdigit()):
        return None
    header = ezhex.read(ezhex.wrap(b"", _Identity(int(arch), int(skin),
                                                  manifest.get("Flash")))).header
    try:
        profile = remotes.identify(header)
    except remotes.UnknownRemote:
        return None
    if profile.backend != SCAFFOLD:
        return None
    return ezhex.wrap(raw, profile, skin=int(skin))


class _Identity:
    """What a manifest says of the remote, shaped as a profile for ezhex.wrap."""
    def __init__(self, arch, skin, flash):
        self.arch, self.skin, self.flash = arch, skin, flash

def _unwrapped(data: bytes) -> tuple[bytes, list[str]]:
    """The jar out of an `.ezhex` envelope, or the bytes as they are when they are the
    bare jar; and what was wrong with the envelope."""
    from ... import ezhex
    if data[:4] == b"PK\x03\x04":
        return data, []
    try:
        contents = ezhex.read(data)
    except ezhex.NotAnEzhex:
        return data, []
    notes = []
    if contents.outside < 0:
        raise ValueError(trn("the file is {n:,} byte short of the configuration its header "
                             "declares",
                             "the file is {n:,} bytes short of the configuration its header "
                             "declares",
                             -contents.outside))
    if contents.declared is not None and ezhex.checksum(contents.payload) != contents.declared:
        notes.append(tr("the file's checksum does not match its configuration"))
    return contents.payload, notes


def _payload_bytes(source, profile) -> bytes:
    from pathlib import Path
    if isinstance(source, (bytes, bytearray)):
        return bytes(source)
    path = Path(str(source))
    if path.is_file():
        return path.read_bytes()
    if path.is_dir():
        # the carrier the profile names (blob writes/reads payload.bin), else the jar itself
        payload_name = getattr(profile, "payload", None)
        if payload_name:
            from ... import payloads
            try:
                return payloads.get(payload_name).build(str(path))
            except Exception:  # noqa: BLE001 - fall back to finding the jar in the tree
                pass
        for candidate in ("payload.bin", "Config.EzHex", "config/Config.EzHex",
                          "appl/config/Config.EzHex"):
            found = path / candidate
            if found.is_file():
                return found.read_bytes()
        jars = sorted(path.rglob("*.EzHex")) + sorted(path.rglob("*.ezhex"))
        if jars:
            return jars[0].read_bytes()
    raise ValueError(f"no Harmony 1000 configuration found at {source!r}")


def validate_payload(payload: bytes, profile=None) -> dict:
    """The jar checked before a write as the remote would load it. The remote deletes its
    old configuration first and finds out what the new one lacks only afterwards, so
    whatever would leave it unusable is refused here (config.Configuration.damage), and
    so is one past its limits."""
    from ... import space
    from . import config
    configuration = config.read(payload)
    damage = configuration.damage()
    if damage:
        raise ValueError("; ".join(damage[:5]))
    if profile is None or not space.measures(profile):
        from ... import remotes
        profile = remotes.get(SCAFFOLD)
    _fits(payload, profile)
    return {"kind": "harmony-1000-jar", "screens": len(configuration.menus())}


def _fits(payload: bytes, profile, skin=None) -> None:
    """Refuse a configuration past the remote's limits (space.TooBig)."""
    from ... import remotes, space
    report = space.judge(profile, payload)
    if report is not None and report.zone == space.OVER_TRUE:
        raise space.TooBig(report, remotes.model_name(profile, skin))


def compare_payloads(recovery: bytes, candidate: bytes, _profile=None) -> dict:
    """What a write changes, file by file inside the jar, for review before Test write
    writes it (first_write.py)."""
    before, after = _entries(recovery), _entries(candidate)
    both = before.keys() & after.keys()
    return {
        "kind": "harmony-1000-jar-entry-sha256",
        "size before": len(recovery),
        "size after": len(candidate),
        "added": sorted(after.keys() - before.keys()),
        "removed": sorted(before.keys() - after.keys()),
        "changed": sorted(name for name in both if before[name] != after[name]),
        "unchanged": sum(before[name] == after[name] for name in both),
    }


def _entries(payload: bytes) -> dict[str, str]:
    import hashlib

    from . import config
    return {entry.name: hashlib.sha256(entry.data).hexdigest()
            for entry in config.read(payload).entries if not entry.is_dir}


def build_project(project, profile, context) -> BuildResult:
    """Generate a configuration from the project alone and write it out."""
    from ... import limits as shared_limits
    from ... import press_minimum, themes
    from . import capacity, config, generate

    # a device's fewest frames a press sends, as Logitech's own files send it
    project = press_minimum.applied(project)
    require = getattr(profile, "require_buildable", None)
    if callable(require):
        require()
    settings = project.get("settings") or {}
    directory = (context.find_scaffold(getattr(profile, "id", None) or SCAFFOLD, context.root)
                 or context.find_scaffold(SCAFFOLD, context.root))
    if directory is None:
        raise ValueError("there is no Harmony 1000 scaffold (scaffolds/harmony-1000)")
    skin = settings.get("skin")
    skins = getattr(profile, "skins", None)
    if skin is not None and skins and skin not in skins:
        raise ValueError(f"skin {skin} is not a {getattr(profile, 'model', 'Harmony 1000')}'s")
    context.log(backend_notes.building(getattr(profile, "model", "Harmony 1000")))
    # nothing on the remote checks a configuration before it erases the old one
    counts = capacity.counts(project, profile)
    shared_limits.check(counts)
    theme = themes.build_folder(settings, getattr(profile, "id", None) or SCAFFOLD, context)
    if theme is not None:
        context.log(backend_notes.with_theme(settings["theme_folder"]))
    payload, skipped = generate.build(project, directory=directory, profile=profile,
                                      theme=theme)
    configuration = config.read(payload)
    _fits(payload, profile, skin)
    pictures = capacity.pictures(payload, profile)
    output = Path(settings.get("out_file") or "Update.EzHex")
    if not output.is_absolute():
        output = Path(context.root) / output
    if output.suffix.lower() != ".ezhex":
        output = output.with_suffix(".EzHex")
    output.parent.mkdir(parents=True, exist_ok=True)
    from ... import ezhex
    output.write_bytes(ezhex.wrap(payload, profile, skin=skin))
    for note in skipped:
        context.log(backend_notes.warning(note))
    if pictures["message"]:
        context.log(backend_notes.warning(pictures["message"]))
    context.log(trn("Wrote {file} ({n:,} bytes of configuration)", len(payload),
                    file=output))
    return BuildResult(
        artifact=output,
        validation={"problems": configuration.problems(),
                    "screens": len(configuration.menus()),
                    "limits": [row._asdict() for row in counts],
                    "pictures": pictures},
        changes={"skipped": list(skipped)},
        metadata={"backend": "harmony-1000", "generator": "from-project",
                  "scaffold": str(directory), "theme": settings.get("theme_folder"),
                  "size": len(payload)},
    )


def capability(signal: dict, profile, *, library=None) -> dict:
    """Whether the 1000 can send a portable signal: its IR store (the 1100's SsIr
    sequences) takes it. A build leaves out what it cannot, by name
    (migrate.without_unsendable), before the generator sees the project."""
    from ... import ir_signal
    from . import ssir_sequence

    ir_signal.validate(signal)
    if signal["kind"] == "backend-opaque":
        return {"supported": False, "strategy": "unavailable",
                "reason": "an opaque command from another remote has no meaning to lower"}
    try:
        ssir_sequence.for_signal(signal, press_presilence=50, hold_presilence=50,
                                 library=library)
    except (LookupError, ValueError) as exc:
        return {"supported": False, "strategy": "unavailable", "reason": str(exc)}
    strategy = "waveform" if signal["kind"] == "waveform" else "protocol"
    return {"supported": True, "strategy": strategy,
            "reason": "lowered to the 1000's IR store sequences"}

# The build checks the counts itself (limits.check, before generating), so the build
# service does not count them a second time.
LIMITS_IN_BUILD = True


def limits(project: dict, profile) -> list:
    """Devices, activities, each device's commands and each delay against what the 1000
    sends in a byte (afterglow.limits.Limit rows), from the project without a build
    (capacity.counts). A build refuses a project over any of them (limits.TooMuch)."""
    from . import capacity
    return capacity.counts(project, profile)


def space_used(payload: bytes, _profile=None) -> dict:
    """What the built configuration takes on the remote (space.py): its screens in memory
    and its files in storage (capacity.space_used)."""
    from . import capacity
    return capacity.space_used(payload)


def theme_pictures(scaffold: Path, theme: Path) -> dict[str, list[Path | None]]:
    """The theme's own background and slides, None for each it leaves as it was. Its
    slides are PNGs beside the scaffold's GIFs (theming.look)."""
    from ... import themes
    from . import generate, theming
    name = f"{theming.JAR}image/{generate.BACKGROUND}"
    files = themes.files(theme)
    slides = [theming.JAR + name for name in theming.pictures(scaffold) if name.endswith(".gif")]
    return {"background": [themes.replaced(theme, name, scaffold / name)],
            "slideshow": [files.get(slide.removesuffix(".gif").casefold() + ".png")
                          for slide in slides]}


def translations() -> list[str]:
    """The languages this remote's words are translated into (catalogue.translations)."""
    from . import catalogue
    return catalogue.translations()
