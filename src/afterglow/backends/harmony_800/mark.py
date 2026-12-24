"""The Afterglow mark: what makes a Harmony 800 configuration one this backend can read.

Only configurations Afterglow builds are read back. Logitech's own 800 configurations are
not supported - their screens and objects are laid out by a builder nobody can consult -
so a configuration has to say it is ours before anything is read from it. Every image this
backend builds carries, at the end of its body, the project it was built from, compressed,
and a trailer naming it: reading one back gives exactly that project, and an image without
a sound mark is refused rather than guessed at.

The firmware reaches everything through the header's section pointers, so the mark is
never read on the remote; it lies inside the checksummed body, ending where the checksum
starts, so the end vector alone finds it.

Pure standard library.

Format reference: docs/harmony_800/image.md
"""

from __future__ import annotations

import json
import struct
import zlib

from . import gsgd
from ...i18n import later, tr, translated
from ...problems import Problem

MAGIC = b"AFTERGLOW-800\x00\x00\x00"
END = b"AGLW"
VERSION = 1
TRAILER = struct.Struct("<16sHHII4s")      # magic, version, reserved, length, crc32, end
# Settings that only say where a build was written on the machine that built it.
LOCAL_SETTINGS = ("out_file",)


class NotAfterglow(Problem):
    """A configuration this backend did not build, or whose mark is damaged: said for
    the person (problems.Problem), the reason in `details`."""


DAMAGED = later("The project Afterglow saved inside this configuration is damaged, so it "
                "could not be opened. Nothing was changed. If it is a backup of your remote, "
                "read the remote again with Read from Remote.")


def project_bytes(project: dict) -> bytes:
    """The project as the mark carries it: JSON, compact and in a fixed key order, without
    the settings that only concern the machine that built it, compressed."""
    settings = {key: value for key, value in (project.get("settings") or {}).items()
                if key not in LOCAL_SETTINGS}
    carried = {**project, "settings": settings} if "settings" in project else dict(project)
    text = json.dumps(carried, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return zlib.compress(text.encode("utf-8"), 9)


def append(body: bytearray, project: dict) -> bytearray:
    """``body`` with the mark after it - the project, then the trailer - padded so that the
    whole stays of even length and the trailer ends where the checksum will start."""
    data = project_bytes(project)
    if (len(body) + len(data)) % 2:
        body += b"\x00"
    body += data
    body += TRAILER.pack(MAGIC, VERSION, 0, len(data), zlib.crc32(data), END)
    return body


def signed(payload: bytes) -> bool:
    """Whether an image ends with an Afterglow mark's trailer - one of our builds, even
    one whose project no longer checks out or that a newer Afterglow wrote. False for an
    image without it, Logitech's and the factory's, and for one that cannot be read."""
    try:
        image = gsgd.trimmed(payload)
        close = struct.unpack_from("<I", image, 4)[0] - gsgd.base_of(image)
        start = close - 2 - TRAILER.size
        if start < gsgd.HEADER_SIZE:
            return False
        magic, *_fields, closing = TRAILER.unpack_from(image, start)
    except (ValueError, struct.error):
        return False
    return magic == MAGIC and closing == END


def read(payload: bytes) -> dict:
    """The mark of an image: ``{"version", "project"}``. Raises NotAfterglow, naming why,
    for an image without one or with one that does not hold together."""
    try:
        image = gsgd.trimmed(payload)
        close = struct.unpack_from("<I", image, 4)[0] - gsgd.base_of(image)
    except (ValueError, struct.error) as error:
        raise NotAfterglow(translated(DAMAGED), details=f"not a Harmony 800 configuration: {error}") \
            from error
    end = close - 2                                  # the checksum's two bytes
    start = end - TRAILER.size
    if start < gsgd.HEADER_SIZE:
        raise NotAfterglow(translated(DAMAGED), details="too short to carry an Afterglow mark")
    magic, version, _reserved, length, crc, closing = TRAILER.unpack_from(image, start)
    if magic != MAGIC or closing != END:
        raise NotAfterglow(
            tr("Afterglow can only open Harmony 800 configurations it built itself; this "
               "one was not made by Afterglow but by Logitech's software. That is a limit "
               "of Afterglow - your file is fine, and nothing was changed."))
    if version > VERSION:
        raise NotAfterglow(tr("This configuration was made by a newer Afterglow. Update "
                              "Afterglow to open it."), details=f"mark version {version}")
    data = image[start - length:start]
    if length > start - gsgd.HEADER_SIZE or zlib.crc32(data) != crc:
        raise NotAfterglow(translated(DAMAGED), details="the mark's project does not check out")
    try:
        project = json.loads(zlib.decompress(data).decode("utf-8"))
    except (zlib.error, UnicodeDecodeError, ValueError) as error:
        raise NotAfterglow(translated(DAMAGED), details=f"the mark: {error}") from error
    return {"version": version, "project": project}
