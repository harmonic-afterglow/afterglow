"""The architecture-7 backend (the Harmony 688, 676 and 670): build a configuration from a
project.

A build generates the whole configuration from the project's devices, activities and
settings (generate.py), in the layout Logitech's software wrote, with the keypad of the
remote the project names by its skin (keys.SKINS). An import reads a configuration back
into a project (importing.py): ours, and Logitech's.

Format reference: docs/harmony_688/README.md
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
import dataclasses
import hashlib

from ...i18n import tr
from ... import backend_notes, ezhex, space
from ...limits import Limit
from ..contracts import BuildResult, ImportResult
from . import bmbm, catalogue, generate, importing, keys, logitech_glyphs
from . import limits as fits

# The build refuses a project over any count as it plans it (generate.counts, checked
# with afterglow.limits.check), so the build service need not plan it a second time.
LIMITS_IN_BUILD = True


def afterglow_built(payload: bytes) -> bool | None:
    """Whether `payload` is one of Afterglow's builds, for the app's "first flash"
    decision before a write (welcome.py): Logitech's draw Logitech's letters (their
    fingerprints, logitech_glyphs.py), and ours draw ours or a theme's, which share only
    blank and a few plain glyphs with them. None when it draws no letters to tell it by."""
    try:
        layout = bmbm.read(payload)
    except (ValueError, IndexError, bmbm.NotUnderstood):
        return False
    glyphs = {payload[block.start:block.end] for block in layout.blocks.values()
              if block.kind == "glyph"}
    if not glyphs:
        return None
    theirs = sum(hashlib.sha256(glyph).hexdigest()[:16] in logitech_glyphs.GLYPHS
                 for glyph in glyphs)
    return theirs * 2 <= len(glyphs)


def validate_payload(payload: bytes, profile=None) -> dict:
    if profile is not None and space.measures(profile):
        report = space.judge(profile, payload)
        if report.zone == space.OVER_TRUE:
            raise space.TooBig(report, profile.model)
    fits.check_size(payload)
    bmbm.read(payload)
    fits.check(payload)
    return {"kind": "bmbm", "size": len(payload)}


def compare_payloads(recovery: bytes, candidate: bytes, _profile) -> dict:
    """What a write changes, block kind by block kind, for review before Test write writes
    it (first_write.py). A pointer is part of a block's bytes, so a block that moved
    reads as changed."""
    import hashlib

    def blocks(payload):
        layout = bmbm.read(payload)
        seen: dict[str, int] = {}
        out = {}
        for start in sorted(layout.blocks):
            block = layout.blocks[start]
            n = seen[block.kind] = seen.get(block.kind, -1) + 1
            out[f"{block.kind} {n}"] = hashlib.sha256(payload[start:block.end]).hexdigest()
        return out

    before, after = blocks(recovery), blocks(candidate)
    return {
        "kind": "bmbm-block-sha256",
        "size before": len(recovery),
        "size after": len(candidate),
        "added": sorted(after.keys() - before.keys()),
        "removed": sorted(before.keys() - after.keys()),
        "changed": sorted(name for name in before.keys() & after.keys()
                          if before[name] != after[name]),
        "unchanged": sum(before[name] == after[name] for name in before.keys() & after.keys()),
    }


def import_project(source, profile, context) -> ImportResult:
    """Read a configuration back as a project (importing.py), with the keypad of the
    remote it came off: its header's skin. The configuration itself is kept as evidence,
    unchanged."""
    from ... import payloads, remotes
    payload = payloads.get(profile.payload).build(source)
    validation = validate_payload(payload, profile)
    header = Path(source) / ".ezhex_header"
    skin = (remotes.identity_of(header.read_bytes()).get("skin")
            if header.is_file() else None)
    keypad = keys.SKINS.get(int(skin)) if str(skin or "").isdigit() else None
    project, notes = importing.read_project(payload, keypad or keys.SKINS[profile.skin])
    settings = {"remote": profile.id, **project["settings"]}
    if keypad is not None:
        # the remote it came off, by its own name: a 688 too, though its skin is the
        # profile's default, so the window says "Harmony 688", not the family's name
        settings.setdefault("skin", int(skin))
    if context.get("out_file"):
        settings["out_file"] = str(context["out_file"])
    project["settings"] = settings
    return ImportResult(
        project=project,
        preservation={"mode": "opaque-native-payload",
                      "sha256": hashlib.sha256(payload).hexdigest(),
                      "size": len(payload), "validation": validation},
        warnings=tuple(notes),
    )


def space_used(payload: bytes, _profile=None) -> dict:
    """What the built configuration takes on the remote (space.py): its bytes in the
    configuration area. The limits are the profile's ("space")."""
    return {"image": len(payload)}


def capability(signal: dict, profile, *, library=None) -> dict:
    """Whether a 688, 676 or 670 can send a portable signal: its lowering to the remote's
    timed pulses (infrared.py) takes it or says why."""
    from . import infrared
    try:
        infrared.lower(signal, library)
    except (LookupError, ValueError) as exc:
        return {"supported": False, "strategy": "unavailable", "reason": str(exc)}
    strategy = "waveform" if signal["kind"] == "waveform" else "protocol"
    reason = "lowered to the remote's own timed pulses"
    if infrared.fixed_toggle(signal, library):
        reason += "; its toggle is fixed, so every press sends the same frame"
    return {"supported": True, "strategy": strategy, "reason": reason}


def limits(project: dict, profile) -> list[Limit]:
    """How much of each count the format holds `project` uses, one row per place (the
    project, each device, each activity), for the build to refuse (afterglow.limits) and
    a space display to show. Nothing is checked while editing; nothing is lowered to IR."""
    settings = project.get("settings") or {}
    return generate.counts(project.get("devices") or [], project.get("activities") or [],
                           keypad_for(profile, settings),
                           welcome=build_options(settings).get("welcome", False))


def translations() -> list[str]:
    """The languages a build's words can be in (catalogue.py, locale/<language>.po)."""
    return catalogue.translations()


def keypad_for(profile, settings: dict) -> keys.Keypad:
    """The keypad of the remote a project is for: its skin, or the profile's own."""
    skin = settings.get("skin")
    if skin is not None and skin not in profile.skins:
        from ...problems import Problem, say
        raise Problem(say("build.wrong_model", model=profile.model, skin=skin),
                      details=f"skin {skin} is not a {profile.model}'s")
    return keys.SKINS[profile.skin if skin is None else int(skin)]


def build_options(settings: dict) -> dict:
    """The remote settings a project's settings give the build: the profile's
    preferences - how long the backlight stays on and which keys light it - and the
    welcome."""
    out = {}
    seconds = str(settings.get("backlight_timeout") or "").strip()
    if seconds:
        out["backlight"] = int(seconds)
    if settings.get("backlight_keys") == "flow":
        out["backlight_keys"] = generate.FLOW_KEYS
    # the welcome: Logitech's help as an activity starts and as the remote turns off,
    # until hidden. "first" is the app's to turn into "always" or "never" before a write
    # (welcome.py); a build it has not decided goes without
    out["welcome"] = settings.get("welcome") == "always"
    return out


def build_project(project, profile, context) -> BuildResult:
    """Generate a configuration from the project alone and wrap it for the remote."""
    profile.require_buildable()
    settings = project.get("settings") or {}
    keypad = keypad_for(profile, settings)
    skin = settings.get("skin")
    context.log(tr("Building for the Harmony {model}", model=keypad.name))
    from ... import themes
    directory = themes.build_folder(settings, profile.id, context)
    if directory is not None:
        context.log(backend_notes.with_theme(settings["theme_folder"]))
    skipped: list[str] = []
    payload = generate.platform(datetime.now().replace(microsecond=0),
                                project.get("devices") or [],
                                activities=project.get("activities") or [],
                                skipped=skipped, keypad=keypad, scaffold=directory,
                                words=catalogue.for_project(project),
                                off_order=project.get("power_off_order"),
                                off_all=project.get("power_off_all"),
                                **build_options(settings))
    validation = validate_payload(payload, profile)
    output = Path(settings.get("out_file") or "home.ezhex")
    if not output.is_absolute():
        output = Path(context.root) / output
    if output.suffix.lower() != ".ezhex":
        output = output.with_suffix(".EZHex")
    wrapped = dataclasses.replace(profile, skin=int(skin)) if skin is not None else profile
    output.write_bytes(ezhex.header_for_profile(wrapped, len(payload), ezhex.checksum(payload))
                       + payload)
    for note in skipped:
        context.log(backend_notes.warning(note))
    context.log(backend_notes.wrote(output, output.stat().st_size))
    return BuildResult(
        artifact=output,
        validation=validation,
        changes={"skipped": skipped},
        metadata={"backend": "harmony-688", "generator": "from-project",
                  "keypad": keypad.name, "size": len(payload)},
    )
