"""What a theme changes of a Harmony 1000 build: the toolkit's pictures, the start-up
picture, and the colour, shadow, size and weight of each kind of text.

The toolkit finds a picture by its file name and draws it as large as it is, at a place the
screen gives; so a theme's picture goes into the configuration under the scaffold's name
and has the size of the one it replaces. A colour, a size and a weight are in every label
of every screen, and there are only six looks among the scaffold's: `role_of` tells them
apart, further by what they stand on, and `assets.json` names them. The typeface is the
firmware's (PrimaSans BT), and places are the screens'.

Format reference: docs/harmony_1000/generating.md, "Themes"
"""
from __future__ import annotations

import functools
from dataclasses import dataclass, field
from pathlib import Path

from ...i18n import tr
from ... import backend_notes, imaging, themes
from . import jser
from . import model as M

SCHEMA = "afterglow-arch11-theme/1"
JAR = "jar/"
FOLDER = "image/themes/HarmonyDefault/Images/"
START = "launch.png"
# The shape of the pause button's touch area, black on white: not a picture anyone sees.
NOT_LOOK = frozenset({FOLDER + "activities/transport/pause_mask (84x84).png"})
SIZES = range(9, 25)             # the widths of the remote's typeface are known at these
# (size, bold, colour, shadow) of a label in the scaffold: what it is, by what it is on
LOOKS = {
    (14, True, 0xFFFFFF, 0x797979): {None: "title"},
    (14, True, 0xFFFFFF, 0x000000): {"helpbutton": "topbar", None: "notice"},
    (12, True, 0xFFFFFF, 0x616E77): {"icontile": "tile", "button": "softkey",
                                     None: "caption"},
    (11, True, 0x3A3A3A, 0x949494): {"menuslot": "slot", None: "button"},
    (11, True, 0x949494, 0x3A3A3A): {None: "device_button"},
    (10, False, 0xFFFFFF, 0x000000): {None: "pages"},
}


@dataclass
class Look:
    """A scaffold's look with a theme's over it. ``files`` are the theme's, by their name
    in the jar; ``renamed`` the scaffold's names that give way to another; ``text`` what
    the theme says of each kind of text, and only that."""
    files: dict[str, bytes] = field(default_factory=dict)
    renamed: dict[str, str] = field(default_factory=dict)
    text: dict[str, dict] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)

    def dress(self, scaffold) -> None:
        """Give the scaffold's screens the theme's texts, and its picture table the
        theme's names, before a build copies them."""
        names = scaffold.context.values()["m_imageStrings"].values()["m_fileNames"]
        images = [str(name) for name in names.items]
        if self.text:
            made: dict = {}                      # labels alike share their looks
            for menu in scaffold.menus.values():
                self._dress(menu, images, made)
        for index, name in enumerate(images):
            new = self.renamed.get(f"image/{name}")
            if new:
                names.items[index] = jser.JString(new.removeprefix("image/"))

    def _dress(self, menu, images: list[str], made: dict) -> None:
        def with_(value, /, **changed):
            """``value``, which another label may share, with some of it changed."""
            key = (id(value), *changed.items())
            if key not in made:
                made[key] = value, M.clone(value)
                made[key][1].data[0].values.update(changed)
            return made[key][1]
        for item in list(M.walk(menu)):
            render = item.values().get("m_FontRender") if item.data else None
            role = role_of(item, images) if render is not None else None
            own = self.text.get(role)
            if not own:
                continue
            values = render.data[0].values
            for key, name in (("colour", "m_foreground"), ("shadow", "m_shadowColor")):
                if own.get(key) is not None:
                    values[name] = with_(values[name], value=_argb(own[key]))
            if "shadow" in own and own["shadow"] is None:
                # the toolkit draws no shadow that falls on the letter itself
                values["m_shadowOffset"] = with_(values["m_shadowOffset"], x=0, y=0)
            font = values["m_font"].items[0]
            size = own.get("size", font.values()["size"])
            bold = own.get("bold", bool(font.values()["style"] & 1))
            font = with_(font, size=size, pointSize=float(size), style=int(bold))
            values["m_font"] = jser.JArray(values["m_font"].desc,
                                           [font] * len(values["m_font"].items))

    def slot_colours(self, on: int, off: int) -> tuple[int, int]:
        """The colours of a side button's words, lit and dimmed: the theme's or these."""
        own = self.text.get("slot", {})
        return (_argb(own["colour"]) if "colour" in own else on,
                _argb(own["disabled"]) if "disabled" in own else off)


def _argb(colour) -> int:
    """A colour as java.awt.Color keeps it: a signed number, wholly covered."""
    red, green, blue = colour
    return (0xFF << 24 | red << 16 | green << 8 | blue) - (1 << 32)


def role_of(item, images: list[str]) -> str | None:
    """Which kind of text a label's is; None for one that draws none."""
    render = item.values()["m_FontRender"].values()
    if render.get("m_font") is None:
        return None
    font = render["m_font"].items[0].values()

    def rgb(name):
        return render[name].values()["value"] & 0xFFFFFF if render[name] is not None else None
    kinds = LOOKS.get((font["size"], bool(font["style"] & 1), rgb("m_foreground"),
                       rgb("m_shadowColor")))
    if kinds is None:
        return None
    shown = item.values().get("m_BackgroundImage")
    index = shown.external[0] if shown is not None and shown.external else b"\x00"
    picture = images[int.from_bytes(index[1:5], "big")] if index[:1] == b"\x01" else ""
    stem = picture.replace("\\", "/").rsplit("/", 1)[-1]
    return next((role for on, role in kinds.items() if on and stem.startswith(on)),
                kinds[None])


# -- a theme's folder -----------------------------------------------------------------------------

def look(directory: Path, theme: Path | None) -> Look:
    """The scaffold's look with ``theme``'s over it; ValueError, naming each file, when a
    build could not be drawn with it."""
    out = Look()
    if theme is None:
        return out
    directory, theme = Path(directory), Path(theme)
    own, plain = themes.manifest_of(theme), themes.manifest_of(directory)
    if own.get("schema", SCHEMA) != SCHEMA:
        themes.refuse(theme, [backend_notes.for_another_kind(themes.MANIFEST,
                                                             own.get("schema"))])
    files, used, wrong = themes.files(theme), set(), []
    for name in pictures(directory):
        stands = (directory / JAR / name).read_bytes()
        used.add(JAR + name)
        path = files.get((JAR + name).casefold())
        if name.endswith(".gif"):
            # a slide of the scaffold's; a theme's own is a PNG beside it, or in its place
            changed = path is not None and path.read_bytes() != stands
            new = name.removesuffix(".gif") + ".png"
            used.add(JAR + new)
            path = files.get((JAR + new).casefold())
            if path is None and changed:
                wrong.append(tr("{file} has been changed: save a slide of your own as a PNG, "
                                "under the same name but for .png",
                                file=name.rpartition("/")[2]))
            if path is None:
                continue
            out.renamed[name] = name = new
        if path is None or path.read_bytes() == stands:
            continue
        problem = themes.picture_problem(path, theme, _size(stands), solid=name == START)
        wrong += problem
        if not problem:
            out.files[name] = _stored(str(path), path.stat().st_mtime_ns)
    out.text = _texts(own.get("text"), plain["text"], wrong)
    themes.refuse(theme, wrong)
    out.notes = backend_notes.not_drawn_with(themes.unused(theme, used))
    return out


def pictures(directory: Path) -> list[str]:
    """The names in the jar of the scaffold's pictures a theme may replace."""
    jar = Path(directory) / JAR
    return [name for name in sorted(
        path.relative_to(jar).as_posix() for path in (*(jar / FOLDER).rglob("*"), jar / START)
        if path.is_file()) if name not in NOT_LOOK]


def _size(data: bytes) -> tuple[int, int]:
    from . import capacity
    return capacity.dimensions(data)


@functools.lru_cache(maxsize=512)
def _stored(path: str, _changed: int) -> bytes:
    """A theme's picture as the configuration carries it: a plain eight-bit PNG, like the
    scaffold's, whatever kind the editor saved."""
    return imaging.encode(imaging.decode(Path(path).read_bytes())["rows"])


def _texts(own, plain: dict, wrong: list[str]) -> dict[str, dict]:
    """What the theme says of each kind of text that is not what the scaffold says."""
    def colour(value):
        return isinstance(value, list) and len(value) == 3 and all(
            type(part) is int and 0 <= part <= 255 for part in value)
    is_colour = backend_notes.a_colour()
    holds = {"colour": (colour, is_colour), "disabled": (colour, is_colour),
             "shadow": (lambda v: v is None or colour(v), backend_notes.or_none(is_colour)),
             "size": (lambda v: type(v) is int and v in SIZES,
                      backend_notes.pixels(SIZES[0], SIZES[-1])),
             "bold": (lambda v: type(v) is bool, backend_notes.true_or_false())}
    if own is None:
        return {}
    if not isinstance(own, dict):
        wrong.append(backend_notes.has_to_be(themes.MANIFEST, "'text'", "{...}"))
        return {}
    out: dict[str, dict] = {}
    for role, entry in own.items():
        if role not in plain or not isinstance(entry, dict):
            wrong.append(tr("{file}: there is no text {text}; there are {texts}",
                            file=themes.MANIFEST, text=repr(role), texts=", ".join(plain)))
            continue
        for key, value in entry.items():
            if key not in plain[role] or key not in holds:
                continue                         # what is said about it, not a value
            fits, said = holds[key]
            if not fits(value):
                wrong.append(backend_notes.text_has_to_be(themes.MANIFEST, key, role, said))
            elif value != plain[role][key]:
                out.setdefault(role, {})[key] = value
    return out


# -- reading a build back -------------------------------------------------------------------------

def recognised(configuration, remote: str) -> str | None:
    """The theme on this computer a build was made with, None for none of them: every
    picture of the theme's is there as the theme has it, and so are its texts."""
    from ...build_service import find_scaffold

    directory = find_scaffold(remote)
    if directory is None:
        return None
    entries = {entry.name: entry.data for entry in configuration.entries}
    drawn = None
    best, most = None, 0
    for name in themes.names(remote):
        try:
            found = look(directory, themes.path(remote, name))
        except (OSError, ValueError):            # a build with it says what is wrong
            continue
        told = len(found.files) + len(found.text)
        if told <= most or any(entries.get(picture) != data
                               for picture, data in found.files.items()):
            continue
        if found.text:
            drawn = _drawn(configuration) if drawn is None else drawn
            if not _says(drawn, found, directory):
                continue
        best, most = name, told
    return best


def _styles(menu) -> set[tuple]:
    """The looks of a screen's texts."""
    out = set()
    for value in M.walk(menu):
        if not value.classname.endswith("FontRenderImp"):
            continue
        values = value.values()
        if values.get("m_font") is not None:
            font = values["m_font"].items[0].values()
            out.add((font["size"], font["style"], *(
                values[name] and values[name].values()["value"]
                for name in ("m_foreground", "m_shadowColor")),
                any(values["m_shadowOffset"].values().values())))
    return out


def _drawn(configuration) -> dict[str, set[tuple]]:
    """The looks in the screens of a build that every kind of text is on, each by the
    scaffold's screen it was made from."""
    from . import generate
    names = {name: name for name in ("SetVolume", "remote_settings", "batteryNagCycle")}
    names.update({generate.LIST_SCREEN: "SelectActivity",
                  "SelectDevice_DummyDefaultLocation": "SelectDevice"})
    menus = configuration.menus()
    for start, end, made_from in (("Device_", "_default", "Device"), ("", "_Default", "Activity")):
        first = next((name for name in menus if name.startswith(start) and name.endswith(end)),
                     None)
        if first:
            names[first] = made_from
    return {made_from: _styles(configuration.menu(name))
            for name, made_from in names.items() if name in menus}


def _says(drawn: dict[str, set[tuple]], found: Look, directory: Path) -> bool:
    """Whether a build's texts are the scaffold's with this look over them."""
    from . import activity_screens, generate
    scaffold = generate.Scaffold(directory)
    found.dress(scaffold)
    for name, looks in drawn.items():
        ours = _styles(scaffold.menus[name])
        lit, dim = found.slot_colours(activity_screens.DARK, activity_screens.PALE)
        ours |= {(size, style, dim, *shadow) for size, style, colour, *shadow in ours
                 if colour == lit}
        if not looks <= ours:
            return False
    return bool(drawn)
