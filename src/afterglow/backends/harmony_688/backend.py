"""The architecture-7 backend (the Harmony 688, 676 and 670): build a configuration from a
project.

A build generates the whole configuration from the project's devices, activities and
settings (generate.py), in the layout Logitech's software wrote, with the keypad of the
remote the project names by its skin (keys.SKINS). Reading a configuration back into a
project is not done yet.

Format reference: docs/harmony_688/README.md
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
import dataclasses
import functools

from ... import ezhex
from ..contracts import BuildResult, ImportResult
from . import bmbm, generate, keys, limits

NOT_YET = ("reading a Harmony 688, 676 or 670 configuration back into a project is not "
           "done yet")


@functools.lru_cache(maxsize=1)
def _our_glyphs() -> frozenset[bytes]:
    from ... import bdf, paths
    face = bdf.Bitmap.read(Path(paths.scaffolds(generate.SCAFFOLD)) / generate.FACE)
    return frozenset(glyph for bold in (True, False) for glyph in generate._font(face, bold)
                     if glyph)


def afterglow_built(payload: bytes) -> bool | None:
    """Whether `payload` is one of Afterglow's builds, for the app's "first flash"
    decision before a write (welcome.py): ours draw every letter in our own font, and
    Logitech's draw theirs, which shares only blank and a few plain glyphs with it. None
    when it draws no letters to tell it by."""
    try:
        layout = bmbm.read(payload)
    except (ValueError, IndexError, bmbm.NotUnderstood):
        return False
    glyphs = {payload[block.start:block.end] for block in layout.blocks.values()
              if block.kind == "glyph"}
    if not glyphs:
        return None
    return glyphs <= _our_glyphs()


def validate_payload(payload: bytes, _profile=None) -> dict:
    bmbm.read(payload)
    limits.check(payload)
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
    raise NotImplementedError(NOT_YET)


def keypad_for(profile, settings: dict) -> keys.Keypad:
    """The keypad of the remote a project is for: its skin, or the profile's own."""
    skin = settings.get("skin")
    if skin is not None and skin not in profile.skins:
        raise ValueError(f"skin {skin} is not a {profile.model}'s")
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
    context.log(f"Building for the Harmony {keypad.name}")
    skipped: list[str] = []
    payload = generate.platform(datetime.now().replace(microsecond=0),
                                project.get("devices") or [],
                                activities=project.get("activities") or [],
                                skipped=skipped, keypad=keypad, **build_options(settings))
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
        context.log(f"WARNING: {note}")
    context.log(f"Wrote {output} ({output.stat().st_size:,} bytes)")
    return BuildResult(
        artifact=output,
        validation=validation,
        changes={"skipped": skipped},
        metadata={"backend": "harmony-688", "generator": "from-project",
                  "keypad": keypad.name, "size": len(payload)},
    )
