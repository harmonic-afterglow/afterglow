"""The Harmony 880 and its relatives behind the backend contract: a configuration read into
a project, and one built from a project.

A build generates the whole image from the project and the scaffold (generate.py) and
holds it against the firmware's rules (rules.py); nothing is carried from a previous
configuration. The same rules hold for every file before it is written, whoever built it.
Builds have run in an emulator with the remote's own firmware, and on no real remote yet;
the 890's and 895's have run nowhere, and their profiles keep them from being written.

The 890 and 895 have the 880's structures in a container of their own (arch10.py): which one
a configuration is in, it says itself.

Format reference: docs/harmony_880/image.md, docs/harmony_880/arch10.md
"""
from __future__ import annotations

import hashlib
from pathlib import Path
import shutil
import struct
import tempfile

from ...i18n import trn
from ... import backend_notes, ezhex, limits as counts, paths, payloads, remotes, themes
from .. import cut_label
from ..contracts import BuildResult, ImportResult
from . import (
    arch10, arch10_reading, artwork, catalogue, container, generate, gspm, importing, keys, labels,
    rules, theming,
)
from .typeset import Fonts

SCREEN_GAPS = True               # a page's program draws and binds only the places it has
LIMITS_IN_BUILD = True           # the generator counts as it goes; limits() runs it for them


def read_layout(payload: bytes) -> container.Layout:
    """Every structure of a configuration, in whichever of the two containers it is."""
    if arch10.is_one(payload):
        return arch10.read(arch10.without_padding(payload))
    return container.read(payload)


def in_arch8(payload: bytes) -> bytes:
    """A configuration as the readers of the 880's container take it."""
    if arch10.is_one(payload):
        return arch10_reading.as_arch8(arch10.without_padding(payload))
    return payload


def validate_payload(payload: bytes, profile=None) -> dict:
    """Whether the remote can run a configuration: every structure read, and held against
    the firmware's rules (rules.py). The remote itself checks the cookie, the end marker
    and the checksum, and hangs on a file that is whole and wrong. Raises ValueError."""
    payload = arch10.without_padding(payload)
    layout = read_layout(payload)
    made_for = {block.fields["skin"] for block in layout.of("identity")}
    if profile is not None and not made_for <= set(profile.skins):
        raise ValueError(f"the configuration is for skin {', '.join(map(str, made_for))}, "
                         f"and the {profile.model} is skin {profile.skin}")
    rules.check(payload)
    return _said(layout)


def _said(layout: container.Layout) -> dict:
    return {"kind": "tptp", **layout.report()}


def keypad_for(layout: container.Layout, header: bytes | None, profile) -> keys.Keypad:
    """The keys of the remote a configuration is for: the skin its header names, else the
    one it carries itself, else the profile's."""
    named = remotes.identity_of(header).get("skin") if header else None
    own = [block.fields["skin"] for block in layout.of("identity")]
    for skin in (named, *own, profile.skin):
        if skin in keys.SKINS:
            return keys.SKINS[skin]
    raise ValueError(f"no remote of the Harmony 880's family: skin {named or profile.skin}")


def import_project(source, profile, context) -> ImportResult:
    """Read a configuration back as a project (importing.py), with the keys of the remote
    it is for. The configuration itself is kept as evidence, unchanged."""
    payload = arch10.without_padding(payloads.get(profile.payload).build(source))
    layout = read_layout(payload)
    validation = _said(layout)
    header = Path(source) / ".ezhex_header"
    keypad = keypad_for(layout, header.read_bytes() if header.is_file() else None, profile)
    # favourites' logos go to the owner's logos folder, by the configuration's name
    name = (context.get("name") or Path(str(source)).name.removesuffix("_extracted")
            or "imported")
    reader = arch10_reading if arch10.is_one(payload) else importing
    project, notes = reader.read_project(payload, keypad, paths.logos_dir() / "Imported" / name)
    if validation["unread_bytes"]:
        notes.append(trn("{n} byte of the configuration is not understood; it is kept with it",
                         "{n} bytes of the configuration are not understood; they are kept with "
                         "it",
                         validation["unread_bytes"]))
    settings = {"remote": profile.id, **project["settings"]}
    as_drawn = in_arch8(payload)
    theme = theming.recognised(as_drawn, container.read(as_drawn), profile.id)
    if theme:
        settings["theme_folder"] = theme
    if context.get("out_file"):
        settings["out_file"] = str(context["out_file"])
    return ImportResult(
        project={**project, "assets": [], "settings": settings},
        preservation={"mode": "opaque-native-payload",
                      "sha256": hashlib.sha256(payload).hexdigest(),
                      "size": len(payload), "validation": validation},
        warnings=tuple(notes),
        rejected={"native_structures": sum(validation["refused"].values()),
                  "native_bytes": validation["unread_bytes"]},
    )


def capability(signal: dict, profile, *, library=None) -> dict:
    """Whether the remote's command records can hold a portable signal: asked wherever a
    device's codes are looked up, for a project that is edited but not yet built."""
    from ... import ir_signal
    from . import ir_lowering

    ir_signal.validate(signal)
    if ir_signal.through_extender(signal):
        return {"supported": False, "strategy": "unavailable",
                "reason": "the wireless extender has the code, and no build reaches it"}
    if signal["kind"] == "backend-opaque":
        return {"supported": False, "strategy": "unavailable",
                "reason": "an opaque command from another remote has no meaning to lower"}
    try:
        ir_lowering.lower(signal, library=library)
    except (LookupError, ValueError) as exc:
        return {"supported": False, "strategy": "unavailable", "reason": str(exc)}
    strategy = "waveform" if signal["kind"] == "waveform" else "protocol"
    return {"supported": True, "strategy": strategy,
            "reason": "the remote's own waveform records can hold it"}


def space_used(payload: bytes, _profile=None) -> dict:
    """What a configuration takes on the remote: its bytes in flash."""
    return {"image": len(payload)}


def afterglow_built(payload: bytes) -> bool | None:
    """Whether ``payload`` is one of Afterglow's builds: their letters are the
    scaffold's typeface (labels.py). None for one that draws no letters at all."""
    try:
        text = labels.Text(in_arch8(payload))
    except (ValueError, IndexError, KeyError, struct.error):
        return False
    return text.ours if text.drawn else None


def compare_payloads(recovery: bytes, candidate: bytes, _profile) -> dict:
    """What a write would change, section by section."""
    def sections(payload):
        payload = arch10.without_padding(payload)
        ranges = arch10.section_ranges(payload) if arch10.is_one(payload) \
            else gspm.section_ranges(payload)
        return {f"section {index}": hashlib.sha256(payload[start:end]).hexdigest()
                for index, (start, end) in ranges.items()}

    before, after = sections(recovery), sections(candidate)
    shared = before.keys() & after.keys()
    return {
        "kind": "gspm-section-sha256",
        "size before": len(recovery),
        "size after": len(candidate),
        "added": sorted(after.keys() - before.keys()),
        "removed": sorted(before.keys() - after.keys()),
        "changed": sorted(name for name in shared if before[name] != after[name]),
        "unchanged": sum(before[name] == after[name] for name in shared),
    }


def drawn_labels(project, profile, kind, wanted, context) -> list | None:
    """An activity's favourites as a build draws them beside the keys: one line or two,
    cut with ".." where neither holds the name."""
    folder = context.find_scaffold(profile.id, context.root)
    if kind != "favourites" or folder is None:
        return None
    source, manifest, _unused = artwork.look(folder, themes.build_folder(
        project.get("settings") or {}, profile.id, context))
    fonts, room = Fonts(source, manifest), manifest["layout"]["cell"]["room"]
    out = []
    for label in wanted:
        lines = fonts.label(str(label), "label", room, words=True) if label else None
        out.append(lines and {"lines": lines, "cut": cut_label(label, lines)})
    return out


def theme_pictures(scaffold: Path, theme: Path) -> dict[str, list[Path | None]]:
    """The theme's own background and slides, None for each it leaves as it was."""
    slides = [f"slide-{number + 1}" for number in range(generate.SLIDES)]
    return {kind: [artwork.own_file(scaffold, theme, role) for role in roles]
            for kind, roles in (("background", ["background"]), ("slideshow", slides))}


def translations() -> list[str]:
    """The languages a build's words can be in (catalogue.py, locale/<language>.po)."""
    return catalogue.translations()


def limits(project, profile) -> list:
    """What the project uses of what the remote's format counts."""
    from ...build_service import find_scaffold
    from ..contracts import BuildContext

    context = BuildContext(root=paths.root(), log=lambda _message: None,
                           find_scaffold=find_scaffold, find_theme=themes.path)
    theme = themes.build_folder(project.get("settings") or {}, profile.id, context)
    folder = find_scaffold(profile.id, paths.root())
    return counts.measured(
        lambda: generate.Builder(project, folder, profile.skin, theme=theme).compose())


def build_project(project, profile, context) -> BuildResult:
    """Generate a configuration from the project alone and wrap it for the remote. The
    safety gate comes first: a read-only profile produces nothing."""
    from ... import press_minimum

    profile.require_buildable()
    # a device's fewest frames a press sends, as Logitech's own files send it
    project = press_minimum.applied(project)
    settings = project.get("settings") or {}
    folder = context.find_scaffold(profile.id, context.root)
    if folder is None:
        raise ValueError(f"there is no scaffold for the {profile.model}")
    context.log(backend_notes.building(profile.model))
    theme = themes.build_folder(settings, profile.id, context)
    if theme is not None:
        context.log(backend_notes.with_theme(settings["theme_folder"]))
    built = generate.build(project, folder, profile.skin, theme=theme)
    payload = built["image"]
    validation = _said(read_layout(payload))         # generate.build held it to the rules

    output = Path(settings.get("out_file") or "home.ezhex")
    if not output.is_absolute():
        output = Path(context.root) / output
    if output.suffix.lower() != ".ezhex":
        output = output.with_suffix(".EZHex")
    work = Path(tempfile.mkdtemp(prefix="harmony_880_build_"))
    try:
        payloads.get(profile.payload).unpack(payload, str(work))
        ezhex.pack_standalone(str(work), str(output), profile=profile)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    for note in built["skipped"]:
        context.log(backend_notes.warning(note))
    context.log(backend_notes.wrote(output, output.stat().st_size))
    return BuildResult(
        artifact=output,
        validation=validation,
        changes={"skipped": list(built["skipped"])},
        metadata={"backend": "harmony-880", "generator": "from-project",
                  "scaffold": str(folder), "theme": settings.get("theme_folder"),
                  "size": len(payload)},
    )
