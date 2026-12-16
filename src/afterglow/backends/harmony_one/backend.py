"""The Harmony One backend: build a configuration from a project, and read one back.

A build generates the whole GSPM image from the project's devices, activities and
settings (generate.py) - nothing is carried from a previous configuration. Reading an
image validates it and recovers what is proven of its devices, keeping the native payload
unchanged.

Format reference: docs/harmony_one/README.md
"""

from __future__ import annotations

import dataclasses
import hashlib
from pathlib import Path
import shutil
import struct
import tempfile

from ... import ezhex, payloads
from .. import cut_label
from ..contracts import BuildResult, ImportResult
from . import command_index, font_index, gspm, importing, inventory, labels


# The types a device and an activity get when none is recognised: "Home appliance" and
# "Custom / Other".
GENERIC_DEVICE = "HomeAppliance"
GENERIC_ACTIVITY = "VirtualGeneric"

# A page's buttons take its six places in turn (pages.BUTTON_POSITIONS), and a gap is a
# place drawn and bound with nothing: no frame, no label, no key, no touch zone.
# Logitech's own One images never leave one; Afterglow draws its pages itself.
SCREEN_GAPS = True



# The build counts what its format holds as it lays it out (limits.count), and refuses a
# project over any of it there; limits() runs it for the counts alone.
LIMITS_IN_BUILD = True


def limits(project, profile) -> list:
    """Commands, state variables, devices and the activities' tables against what the
    image counts in a byte (limits.Limit rows), from a scratch build."""
    from .. import counted_by_building
    return counted_by_building(profile, project)

def afterglow_built(payload: bytes) -> bool | None:
    """Whether ``payload`` is one of Afterglow's builds, for the app's "first flash"
    decision before a write (settings.welcome): True for ours, False for Logitech's, the
    factory image or nothing readable, None when it cannot tell. The One carries no mark
    of its own; Logitech's compiles and the factory image draw Logitech's letters, and
    every build of ours draws its own font or a theme's (labels.Text.logitech)."""
    try:
        gspm.validate(payload)
        drawn = sum(len(font["glyphs"]) for font in font_index.fonts(payload))
        text = labels.Text(payload)
    except (ValueError, IndexError, KeyError, struct.error):
        return False
    if not drawn:                       # no letters at all: nothing to tell it by
        return None
    return not text.logitech


def validate_payload(payload: bytes, _profile=None) -> dict:
    return gspm.validate(payload)


def space_used(payload: bytes, _profile=None) -> dict:
    """What the built configuration takes on the remote (space.py): the image's bytes in
    flash. The limit is the profile's (`space`), not a constant here."""
    return {"image": len(payload)}


def compare_payloads(recovery: bytes, candidate: bytes, _profile) -> dict:
    """What a write changes, section by section, for review before Test write writes it
    (first_write.py). Test write asked every backend for this and the One had none, so
    its backup step ended in "cannot produce a change report" and never offered Write."""
    def sections(payload):
        return {f"section {index}": hashlib.sha256(payload[start:end]).hexdigest()
                for index, (start, end) in gspm.section_ranges(payload).items()}

    before, after = sections(recovery), sections(candidate)
    return {
        "kind": "gspm-section-sha256",
        "size before": len(recovery),
        "size after": len(candidate),
        "added": sorted(after.keys() - before.keys()),
        "removed": sorted(before.keys() - after.keys()),
        "changed": sorted(name for name in before.keys() & after.keys()
                          if before[name] != after[name]),
        "unchanged": sum(before[name] == after[name] for name in before.keys() & after.keys()),
    }


def import_project(source, profile, context) -> ImportResult:
    """Read an image back as a project (importing.py): its devices with their commands,
    names, power, inputs and keys, and its activities. The image itself is kept as
    evidence, unchanged."""
    carrier = payloads.get(profile.payload)
    payload = carrier.build(source)
    validation = validate_payload(payload, profile)
    native = inventory.inspect(payload)
    ownership = native["ownership"]
    notes: list[str] = []
    naming: dict = {}
    image = importing.Image(payload)
    devices = importing.project_devices(image, command_index.portable_devices(
        ownership, native["keys"], native["ui"]["device_menus"]), notes, naming)
    # each type from the icon its menu row draws, before the activities, whose display
    # is the device among theirs that shows a picture
    types = importing.read_types(image)
    for index, device in enumerate(devices):
        device["type"] = types.get(("device", index)) or device.get("type")
    # favourites' logos go to the owner's logos folder, by the configuration's name
    from ... import paths
    name = (context.get("name") or Path(str(source)).name.removesuffix("_extracted")
            or "imported")
    logos = paths.logos_dir() / "Imported" / name
    activities, off = importing.Activities(image, devices, naming, notes, logos).read()
    # A device whose icon is none Afterglow knows is a Home appliance - after the
    # activities are read, whose display is chosen by type. There is no "other" device
    # type, and an unknown one showed no icon in the device list and opened in the editor
    # as a type it is not. On the One a type is only the row's icon.
    unknown = []
    for index, device in enumerate(devices):
        if ("device", index) not in types:
            device["type"] = GENERIC_DEVICE
            unknown.append(device["label"])
    if unknown:
        notes.append("no type was recognised for " + ", ".join(repr(name) for name in unknown)
                     + "; they are Home appliances")
    # An activity whose icon is none the One has a type for - the One+'s Netflix and
    # smart-TV icons - is "Custom / Other", as an editor would otherwise offer the first
    # type in its list. On the One a type is only the row's icon.
    generic = []
    for activity in activities:
        activity["type"] = types.get(("activity", int(activity["id"])))
        if activity["type"] is None:
            activity["type"] = GENERIC_ACTIVITY
            generic.append(activity["label"])
    if generic:
        notes.append("no type was recognised for " + ", ".join(repr(name) for name in generic)
                     + "; they are Custom / Other")
    # a name with a character the text reader does not know is said, to be put right: it
    # reads as "?", which builds, and a name is one when a line it was read from had one
    unread = [label for label in (
        [device["label"] for device in devices]
        + [name for device in devices for name in device["signals"]]
        + [activity["label"] for activity in activities])
        if any(line and line in label for line in image.text.unread)]
    if unread:
        notes.append("these names have characters that could not be read (shown as "
                     f"{labels.UNKNOWN!r}): " + ", ".join(repr(name) for name in unread)
                     + ". They build and can be renamed; please open an Issue in the "
                     "Afterglow repository with this configuration so its letters can be "
                     "learned")
    # Logitech's look or a theme: a build wears the default look unless Remote Settings
    # names a theme, so a configuration in a theme of its own says so.
    theme = importing.read_theme(image)
    notes += [f"could not read the image's {item}" for item in image.unreadable]
    # the remote's own settings it was compiled with: how long it stays lit, its clock,
    # the Remote Assistant, its language
    settings = {**importing.read_settings(image), "remote": profile.id}
    if theme == importing.CUSTOM:
        # its look, read back as a theme of its own: the pictures it draws where the
        # default build of what was read draws the scaffold's (theme_reading)
        from . import theme_reading
        pictures = theme_reading.theme_pictures(payload, {
            "devices": devices, "activities": activities, "settings": settings, **off})
        if pictures:
            settings["theme"] = theme_reading.write_theme(name, pictures)
            notes.append(f"this configuration's own look is the theme {settings['theme']!r} "
                         f"({len(pictures)} pictures), chosen in Remote Settings")
        else:
            notes.append("this configuration wears a custom theme; Afterglow builds it in "
                         "the default look unless a theme is chosen in Remote Settings")
    if context.get("out_file"):
        settings["out_file"] = str(context["out_file"])
    return ImportResult(
        project={"devices": devices, "activities": activities, "assets": [],
                 "settings": settings, **off},
        preservation={
            "mode": "opaque-native-payload",
            "sha256": hashlib.sha256(payload).hexdigest(),
            "size": len(payload),
            "validation": validation,
            "inventory": native,
        },
        warnings=tuple(notes),
        rejected={
            "native_objects": max(
                0, native["objects"]["objects"] - ownership["counts"]["command_objects"]),
            "native_commands": sum(ownership["rejected"].values()),
            "native_payload_bytes": len(payload),
        },
    )


def drawn_labels(project, profile, kind, labels, context) -> list | None:
    """An activity's favourites as a build draws them (backends.drawn_labels): one with
    a logo draws no text; one without has its label in its frame's lines, in the button
    font of the scaffold or the theme, cut with ".." where it does not fit (pages)."""
    if kind != "favourites":
        return None
    from . import assets, generate, pages

    settings = project.get("settings") or {}
    directory = context.find_scaffold(profile.id, context.root)
    theme = settings.get("theme_folder")
    if theme:
        directory = context.find_theme(profile.id, theme) or Path(theme)
        if not directory.is_absolute():
            directory = Path(context.root) / directory
    if directory is None or not (Path(directory) / "assets.json").is_file():
        return None
    directory = Path(directory)
    manifest = assets.read_manifest(directory)
    # the label's characters and the cut's mark, as a build's fonts carry them
    loaded = assets.load(directory, {char for label in labels if label
                                     for char in str(label)} | set(pages.ELLIPSIS))
    font = generate.font_from_scaffold(loaded["fonts"][manifest["font_roles"]["button"]])
    frames = generate.page_frames({role: item["body"]
                                   for role, item in loaded["pictures"].items()})
    _widths, codes = pages.measure(font)
    characters = {code: char for char, code in codes.items()}
    out = []
    for label in labels:
        if not label:
            out.append(None)
            continue
        drawn = (pages.pad_label(str(label), font) if frames.width == pages.FRAME_WIDTH
                 else pages.fit_label(str(label), font, frames.width))
        lines = ["".join(characters.get(code, "") for code in glyphs) for glyphs in drawn]
        out.append({"lines": lines, "cut": cut_label(label, lines)})
    return out


def build_project(project, profile, context) -> BuildResult:
    """Generate a configuration from the project alone and wrap it for the remote.

    Nothing is read from a previous image: devices, activities and settings in, every
    screen, light and handler generated (generate.py) onto the scaffold - or onto the
    theme the project's settings name (`theme_folder`): a theme's name in the owner's
    Themes folder (themes.py), or a folder of its own; not `theme`, which the Harmony 900
    already uses for a preference of its own. The safety gate comes first: a read-only
    profile produces nothing.
    """
    # a device's fewest frames a press sends, as Logitech's own files send it
    from ... import press_minimum
    project = press_minimum.applied(project)
    from . import generate

    profile.require_buildable()
    settings = project.get("settings") or {}
    theme = settings.get("theme_folder")
    directory = context.find_scaffold(profile.id, context.root)
    if theme:
        directory = context.find_theme(profile.id, theme) or Path(theme)
        if not directory.is_absolute():
            directory = Path(context.root) / directory
        if not (directory / "assets.json").is_file():
            from ...problems import Problem, say
            raise Problem(say("build.theme_gone", theme=theme))
    from ... import remotes            # the model the project names: a 600, not "600 / 650 / 665"
    context.log(f"Building for {remotes.model_name(profile, (project.get('settings') or {}).get('skin'))}"
                + (f" with the theme {theme!r}" if theme else ""))
    # the One sold in Europe (skin 59) builds as one: its header and image say 59
    skin = settings.get("skin")
    if skin is not None and skin not in profile.skins:
        from ...problems import Problem, say
        raise Problem(say("build.wrong_model", model=profile.model, skin=skin))
    built = generate.build(project, directory=directory)
    payload = built["image"]
    validation = validate_payload(payload, profile)

    carrier = payloads.get(profile.payload)
    work = Path(tempfile.mkdtemp(prefix="harmony_one_build_"))
    output = Path(settings.get("out_file") or "home.ezhex")
    if not output.is_absolute():
        output = Path(context.root) / output
    if output.suffix.lower() != ".ezhex":
        output = output.with_suffix(".EZHex")
    try:
        carrier.unpack(payload, str(work))
        ezhex.pack_standalone(str(work), str(output), profile=(
            dataclasses.replace(profile, skin=skin) if skin is not None else profile))
    finally:
        shutil.rmtree(work, ignore_errors=True)
    for note in built["skipped"]:
        context.log(f"WARNING: {note}")
    context.log(f"Wrote {output} ({output.stat().st_size:,} bytes)")
    return BuildResult(
        artifact=output,
        validation=validation,
        changes={"skipped": list(built["skipped"])},
        metadata={"backend": "harmony-one", "generator": "from-project",
                  "scaffold": str(directory) if directory else None, "size": len(payload)},
    )


def capability(signal: dict, profile, *, library=None) -> dict:
    """Whether the One can send a portable signal: its lowering takes it or says why."""
    from ... import ir_signal
    from . import ir_lowering

    ir_signal.validate(signal)
    if signal["kind"] == "backend-opaque":
        return {"supported": False, "strategy": "unavailable",
                "reason": "an opaque command from another remote has no meaning to lower"}
    try:
        ir_lowering.lower(signal, library=library)
    except (LookupError, ValueError) as exc:
        return {"supported": False, "strategy": "unavailable", "reason": str(exc)}
    strategy = "waveform" if signal["kind"] == "waveform" else "protocol"
    return {"supported": True, "strategy": strategy,
            "reason": "lowered to the One's own waveform records"}


def translations() -> list[str]:
    """The languages this remote's words are translated into (catalogue.translations)."""
    from . import catalogue
    return catalogue.translations()
