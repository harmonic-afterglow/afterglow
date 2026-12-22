"""The Harmony 1000's configuration file, `Config.EzHex`: a jar.

What it holds (docs/harmony_1000/configuration.md):

- `META-INF/MANIFEST.MF` - build facts (`Architecture`, `Protocol`, `Skin`, `Firmware`,
  `Flash`, `MemoryModel`, `BuildDate`). Nothing on the remote reads them; Afterglow writes
  them as Logitech did.
- `com/logitech/harmony/remoteuitoolkit/**.class` - the toolkit the remote runs.
- `data/userconfiguration.bin`, `data/menu/<screen>.bin` - Java-serialised toolkit objects
  (jser.py).
- `data/SsIr.bin`, `data/SsRf.bin`, `data/RamInitialise.bin` - the IR, RF and RAM stores.
- `image/`, `sound/`, `launch.png` - the theme.

The remote checks none of this but what its write needs (`problems()`): `client_mgr` unzips
the two stores and `sound/*` out of the file and fails the write if one is missing, and the
toolkit's `context.Main` must be there to start. It deletes the old configuration first, so
a write is held back by `damage()`, which also reads what the remote reads only once it
starts: every screen, the setup, and the toolkit's classes.

`read()` then `write()` keeps every entry's name, order, timestamp and contents. The zip
bytes themselves differ from Logitech's (Java's jar writer adds data descriptors), which the
remote does not care about: it only unzips the file.
"""

from __future__ import annotations

import io
import struct
import zipfile
import zlib
from dataclasses import dataclass, field

from . import jser

MANIFEST = "META-INF/MANIFEST.MF"
USER_CONFIGURATION = "data/userconfiguration.bin"
MENU_FOLDER = "data/menu/"
MENU_SUFFIX = ".bin"
CONTEXT_MAIN = "com/logitech/harmony/remoteuitoolkit/context/Main.class"
# What client_mgr's writeAppConfig unzips (CONFIG_XLIST, CONFIG_XDLIST in /etc/profile).
EXTRACTED_FLAT = ("data/SsIr.bin", "data/SsRf.bin")
EXTRACTED_TREE = "sound/"
TOOLKIT = "com/logitech/harmony/remoteuitoolkit/"
# The toolkit's packages that are in the remote's own firmware, never in the jar.
IN_FIRMWARE = (TOOLKIT + "core/", TOOLKIT + "main/")
# A new entry's timestamp, when the caller gives none.
DEFAULT_TIME = (2010, 1, 1, 0, 0, 0)


@dataclass
class Entry:
    name: str
    data: bytes = b""
    date_time: tuple = DEFAULT_TIME

    @property
    def is_dir(self) -> bool:
        return self.name.endswith("/")


@dataclass
class Configuration:
    entries: list[Entry] = field(default_factory=list)

    # -- entries ---------------------------------------------------------------------------
    def names(self) -> list[str]:
        return [entry.name for entry in self.entries]

    def entry(self, name: str) -> Entry | None:
        return next((entry for entry in self.entries if entry.name == name), None)

    def get(self, name: str) -> bytes:
        entry = self.entry(name)
        if entry is None:
            raise KeyError(name)
        return entry.data

    def put(self, name: str, data: bytes, date_time: tuple | None = None) -> None:
        """Replace an entry's contents, or add it at the end.

        No folder entries are added: Logitech's jars have none, and the remote counts every
        entry under `data/menu/` as a screen - a folder there (`data/menu/`, or the folder
        of a screen whose name has a `/`) would be taken for one and stop it loading."""
        entry = self.entry(name)
        if entry is not None:
            entry.data = data
            if date_time is not None:
                entry.date_time = date_time
            return
        self.entries.append(Entry(name, data, date_time or DEFAULT_TIME))

    def remove(self, name: str) -> None:
        self.entries = [entry for entry in self.entries if entry.name != name]

    # -- the manifest ----------------------------------------------------------------------
    def manifest(self) -> dict[str, str]:
        entry = self.entry(MANIFEST)
        if entry is None:
            return {}
        out = {}
        for line in entry.data.decode("utf-8", "replace").splitlines():
            key, sep, value = line.partition(":")
            if sep and key.strip():
                out[key.strip()] = value.strip()
        return out

    # -- serialised data -------------------------------------------------------------------
    def menus(self) -> list[str]:
        """The screen names, in jar order (a name may contain `/`)."""
        return [entry.name[len(MENU_FOLDER):-len(MENU_SUFFIX)] for entry in self.entries
                if entry.name.startswith(MENU_FOLDER) and entry.name.endswith(MENU_SUFFIX)
                and not entry.is_dir]

    def menu(self, name: str):
        return jser.read_object(self.get(MENU_FOLDER + name + MENU_SUFFIX))

    def put_menu(self, name: str, menu) -> None:
        self.put(MENU_FOLDER + name + MENU_SUFFIX, jser.write_object(menu))

    def user_configuration(self):
        return jser.read_object(self.get(USER_CONFIGURATION))

    def put_user_configuration(self, context) -> None:
        self.put(USER_CONFIGURATION, jser.write_object(context))

    # -- what the remote needs ---------------------------------------------------------------
    def problems(self) -> list[str]:
        """Why the remote would refuse or fail to run this file; empty if it would not."""
        names = set(self.names())
        out = [f"no {name}: the remote's write unzips it" for name in EXTRACTED_FLAT
               if name not in names]
        if not any(name.startswith(EXTRACTED_TREE) and not name.endswith("/") for name in names):
            out.append("no file under sound/: the remote's write unzips sound/* and fails "
                       "on none")
        if CONTEXT_MAIN not in names:
            out.append("no toolkit context.Main: the remote has nothing to start")
        if USER_CONFIGURATION not in names:
            out.append(f"no {USER_CONFIGURATION}: the toolkit starts from it")
        return out

    def damage(self) -> list[str]:
        """`problems()`, and what the remote finds out only when it starts, with its old
        configuration already gone: a screen or the setup that cannot be read, no screen at
        all, an infrared store that cannot be, or a toolkit class something here uses and
        nothing brings. In the firmware emulator each left the remote on its start-up
        picture or on a clock it never got past."""
        from . import ssir_sequence
        out = self.problems()
        names = set(self.names())
        needed: dict[str, str] = {}               # class -> what uses it first
        for entry in self.entries:
            try:
                if entry.name == USER_CONFIGURATION or (
                        entry.name.startswith(MENU_FOLDER) and not entry.is_dir):
                    used = jser.class_names(entry.data)
                elif entry.name == EXTRACTED_FLAT[0]:
                    ssir_sequence.parse(entry.data)
                    continue
                elif entry.name.endswith(".class"):
                    used = _class_names(entry.data)
                else:
                    continue
            except (ValueError, LookupError, struct.error) as exc:
                out.append(f"{entry.name} cannot be read: {exc}")
                continue
            for name in used:
                if name.startswith(TOOLKIT) and not name.startswith(IN_FIRMWARE):
                    needed.setdefault(name, entry.name)
        out += [f"no class {name}, which {user} uses" for name, user in needed.items()
                if name + ".class" not in names]
        if not self.menus():
            out.append(f"no screen under {MENU_FOLDER}")
        return out


# the constants of a class file that are neither text nor a class: their sizes, by tag
_CONSTANT_SIZES = {3: 4, 4: 4, 5: 8, 6: 8, 8: 2, 9: 4, 10: 4, 11: 4, 12: 4,
                   15: 3, 16: 2, 18: 4}


def _class_names(data: bytes) -> list[str]:
    """The classes a compiled class refers to, itself included, as `a/b/C`."""
    if data[:4] != b"\xca\xfe\xba\xbe":
        raise ValueError("not a Java class")
    texts, classes = {}, []
    at, index = 10, 1
    while index < struct.unpack(">H", data[8:10])[0]:
        tag = data[at]
        if tag == 1:
            size = struct.unpack(">H", data[at + 1:at + 3])[0]
            texts[index] = data[at + 3:at + 3 + size]
            at += 3 + size
        elif tag == 7:
            classes.append(struct.unpack(">H", data[at + 1:at + 3])[0])
            at += 3
        else:
            at += 1 + _CONSTANT_SIZES[tag]
            index += tag in (5, 6)                # a long or a double takes two places
        index += 1
    return [jser.bare_class(texts[at].decode("utf-8", "replace")) for at in classes]


class NotWhole(ValueError, zipfile.BadZipFile):
    """The file is no jar, or one cut short or damaged."""


def read(source) -> Configuration:
    """A configuration from a path, a file object or the jar's bytes: every entry read,
    so a jar cut short or damaged anywhere is refused (NotWhole)."""
    if isinstance(source, (bytes, bytearray)):
        source = io.BytesIO(source)
    try:
        with zipfile.ZipFile(source) as archive:
            return Configuration([Entry(info.filename, archive.read(info), info.date_time)
                                  for info in archive.infolist()])
    except (zipfile.BadZipFile, zlib.error, EOFError, NotImplementedError) as exc:
        raise NotWhole(f"the configuration is not a whole jar: {exc}") from exc


def write(configuration: Configuration) -> bytes:
    """The jar's bytes. Folders are stored, files deflated, as in Logitech's jars."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for entry in configuration.entries:
            info = zipfile.ZipInfo(entry.name, entry.date_time)
            info.create_system = 0
            if entry.is_dir:
                info.compress_type = zipfile.ZIP_STORED
                archive.writestr(info, b"")
            else:
                info.compress_type = zipfile.ZIP_DEFLATED
                archive.writestr(info, entry.data)
    return buffer.getvalue()
