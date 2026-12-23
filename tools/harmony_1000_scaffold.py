#!/usr/bin/env python3
"""Make the Harmony 1000 scaffold from a real configuration and the remote's fonts.

    python3 tools/harmony_1000_scaffold.py Config.EzHex FONTS [OUT]
    python3 tools/harmony_1000_scaffold.py --more Config.EzHex [OUT]

`Config.EzHex` is a configuration Logitech's server built for a Harmony 1000 (read from
the remote over FTP, docs/harmony_1000/configuration.md); FONTS a folder holding the
remote's PrimaSans BT, `tt2001m_.ttf` and `tt2003m_.ttf`, from firmware region 13
(`photon/font_repository`). OUT defaults to src/afterglow/scaffolds/harmony-1000.

What is taken is Logitech's platform, never the owner's setup:

- `jar/`: the toolkit's classes, the HarmonyDefault theme's pictures and sounds, the RAM
  initialiser and an empty RF store, under their names in the jar. The tutorial (never
  opened by anything in a configuration) and the jar's duplicate backslash-named pictures
  are left out.
- `templates/userconfiguration.bin`: the Context with every device state, every
  activity and the Remote Assistant's and Help's screens taken out: the system's state
  variables, its global keys, and Off as an activity that switches nothing.
- `templates/menu/`: the fixed screens - Options, Remote Settings and its screens, the
  slideshow, the USB and battery notices, the power-off notice - with every word replaced
  by its message in backends/harmony_1000/catalogue.py (`@key`), and the screens a build
  makes from them (`SelectActivity`, `SelectDevice`, `Device`) cut down to one button,
  and `Activity`, an activity's screens cut down to one page with one of each thing on
  them (`PROTOTYPES`).
- `metrics.json`: PrimaSans BT's character widths at the sizes the remote draws, for laying
  text out (backends/harmony_1000/text.py). The fonts themselves stay on the remote.

A configuration carries only the theme's pictures its own screens use, and the one of 2010
the scaffold is made from has no "Starting Activity" screen, so the second form adds to a
scaffold already made the pictures named in `MORE_PICTURES` and the `ActivityStarting`
screen from another configuration (one built in 2019 has them, and a DVD player's and a
PVR's picture), and nothing else. The pictures of the favourites' screen, which no
configuration we hold has, are tools/harmony_1000_favourites.py's.

Afterwards every string left is checked against the donor's activity and device names,
and against the screens a build makes itself; the tool stops if any is found.
"""

from __future__ import annotations

import json
import re
import shutil
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from afterglow.backends.harmony_1000 import catalogue, config, generate, jser  # noqa: E402
from afterglow.backends.harmony_1000 import model as M  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUT = ROOT / "src" / "afterglow" / "scaffolds" / "harmony-1000"

SYSTEM_STATES = {"ZwavePrimaryState", "Language", "UsbMenuCounter", "BatteryNagActive",
                 "HarmonyAssistantVisibility", "CurrentLocation", "CurrentActivityState_0",
                 "CurrentDisplayObject", "SlideShowCycles", "ZWaveStartupState"}
ACTIVITY_STATE = "CurrentActivityState_0"
FIXED = ("GlobalUsbConnected", "GlobalSlideShow_Docked", "GlobalSlideShow_Settings",
         "UsbHostStopOperationUpdateMenu", "PostFirmwareUpgradeMenu",
         "UsbHostStartOperationUpdateMenu", "UsbHostStartOperationLearnMenu",
         "UsbHostStartOperationUpgradeMenu", "batteryNagCycle", "remote_settings",
         "SetVolume", "SetBacklight", "SetRemoteAssistant", "SlideShow_Settings0",
         "SlideShow_Settings1", "SlideShow_Settings2", "SlideShow_Docked0",
         "SlideShow_Docked1", "SlideShow_Docked2", "SystemOptions_Root",
         "PowerOff_ActivityStopping")
# Screens a build makes, referred to from what is kept.
GENERATED = re.compile(r"^(SelectActivity_DummyDefaultLocation|SelectDevice_.*|Device_.*"
                       r"|.*_Default)$")

# Pictures of Logitech's theme the scaffold's configuration had no use for.
IMAGES = "image/themes/HarmonyDefault/Images/"
BACKGROUND = "themes/HarmonyDefault/Images/DefaultBackground (320x240).png"
MORE_PICTURES = ("devices/DvdCd.png", "devices/Pvr.png", "activities/VirtualPvr.png")

# The donor's words (Portuguese), each the message that replaces it. Every other non-empty
# label in a kept screen stops the tool, so nothing is carried that has not been seen.
WORDS = {
    "USB ligado.\\nNão desligue até solicitado pelo software do controlo remoto.":
        "usb.connected",
    "Actualização Efectuada Com Sucesso": "usb.update-done",
    "Actualização em curso": "usb.updating",
    "A captar...": "usb.learning",
    "Actualização de firmware em curso": "usb.firmware",
    "OK": "common.ok",
    "Pilhas fracas!\\n Carrege o controlo remoto": "battery.low",
    "Volume": "settings.volume",
    "Luz de fundo": "settings.backlight",
    "Calibrar ecrã": "settings.calibrate",
    "Assistente do Controlo Remoto": "settings.assistant",
    "Definições do Controlo Remoto": "options.remote-settings",
    "Sem som": "volume.mute",
    "Cancelar": "common.cancel",
    "Brilho": "backlight.brightness",
    "Duração de tempo excedido (segundos)": "backlight.timeout",
    "Para obter ajuda para a correcção de um problema, ligue o Assistente do Controlo "
    "Remoto que solicitará o seu feedback.": "assistant.explain",
    "Apresentação de diapositivos": "options.slideshow",
    "Dispositivos": "options.devices",
    "Definições Harmony": "options.harmony-settings",
    "A desligar o sistema... \\n Mantenha o controlo remoto apontado para o sistema.":
        "power-off.stopping",
    "Ajuda": "topbar.help",
    "10s": "backlight.shortest",
    "60s": "backlight.longest",
}
STARTING = {"Starting Activity... \\n Please keep your remote pointed at your system.":
            "activity.starting"}


NOTICE = """\
# About this tree

Everything under `jar/` and `templates/` was **taken from a real Harmony 1000 configuration**
that Logitech's server built: the remote's UI toolkit (`jar/com/`, Java classes), the
HarmonyDefault theme's pictures and sounds, the RAM initialiser and an empty RF store, and
the toolkit's serialised screens and Context. Three of the theme's pictures (the DVD
player, the PVR and Watch the PVR) and the screen shown while an activity starts come from
a second one. They are Logitech-authored,
**not covered by this project's GPL-3.0 licence**, and they are here for the same reason
`../harmony-one/`'s pictures are: a Harmony 1000 runs its configuration with the toolkit
the configuration carries, and nothing else looks or behaves right on it.

Only the platform was taken. Every device, activity, command, name and setting of the donor's
owner was removed (tools/harmony_1000_scaffold.py checks that none is left), as were the
Help and Remote Assistant screens built from them. No words were kept: each label of the
fixed screens says which message of `backends/harmony_1000/catalogue.py` it shows, and a
build draws the words in the project's language - this project's own wording and
translations.

**The favourites' pictures are ours.** No configuration we hold has favourite channels, so
`jar/image/themes/HarmonyDefault/Images/activities/favourites/` - the heart in the corner of
the screen and the button a favourite sits on - was drawn by this project
(tools/harmony_1000_favourites.py), in the theme's manner so that it sits beside it.

**The fonts are not here.** The remote draws with PrimaSans BT, which its firmware carries;
`metrics.json` holds only the characters' widths at the sizes it draws, measured from the
firmware's font files, so text can be laid out the way the remote shows it.
"""

THEME_FILES = ("assets.json", "THEME.md")

README = """\
# The Harmony 1000 scaffold

Made by `tools/harmony_1000_scaffold.py` from a configuration read from a Harmony 1000 and
the firmware's PrimaSans BT; see that tool and `NOTICE.md`. Do not edit these files by
hand: run the tool again.

- `jar/`: files a build copies into every configuration, under their names in the jar.
- `templates/userconfiguration.bin`: the Context, with no devices or activities.
- `templates/menu/*.bin`: the fixed screens, and `SelectActivity`, `SelectDevice`,
  `Device`, `Activity`, `ActivityStarting` and the Help and Assistant screens, which a
  build makes copies of.
- `metrics.json`: PrimaSans BT's character widths (backends/harmony_1000/text.py).
- `assets.json`, `THEME.md`: what a theme may change of these files, and the looks of the
  screens' texts by name (backends/harmony_1000/theming.py). Written by hand; the tool keeps
  them.

docs/harmony_1000/generating.md says how a build uses them.
"""


# -- PrimaSans BT's widths ----------------------------------------------------------------------

def font_widths(path: Path, sizes) -> dict:
    """{size: {character: width}} from a TrueType font: its hdmx device widths where it
    has them at that size, the advance width rounded otherwise."""
    data = path.read_bytes()
    count = struct.unpack(">H", data[4:6])[0]
    tables = {data[12 + 16 * i:16 + 16 * i].decode("latin1"):
              struct.unpack(">II", data[20 + 16 * i:28 + 16 * i]) for i in range(count)}
    upm = struct.unpack(">H", data[tables["head"][0] + 18:tables["head"][0] + 20])[0]
    metrics = struct.unpack(">H", data[tables["hhea"][0] + 34:tables["hhea"][0] + 36])[0]
    glyphs = struct.unpack(">H", data[tables["maxp"][0] + 4:tables["maxp"][0] + 6])[0]
    offset = tables["hmtx"][0]
    advances = [struct.unpack(">H", data[offset + 4 * i:offset + 4 * i + 2])[0]
                for i in range(metrics)]
    advances += [advances[-1]] * (glyphs - metrics)
    device = {}
    if "hdmx" in tables:
        offset = tables["hdmx"][0]
        _version, records, size = struct.unpack(">HhI", data[offset:offset + 8])
        for record in range(records):
            at = offset + 8 + record * size
            device[data[at]] = data[at + 2:at + 2 + glyphs]
    cmap = _cmap(data, tables["cmap"][0])
    out = {}
    for size in sizes:
        out[size] = {chr(code): (device[size][glyph] if size in device
                                 else int(advances[glyph] * size / upm + 0.5))
                     for code, glyph in cmap.items() if glyph and code >= 0x20}
    return out


def _cmap(data: bytes, offset: int) -> dict:
    count = struct.unpack(">H", data[offset + 2:offset + 4])[0]
    for i in range(count):
        platform, _encoding, sub = struct.unpack(">HHI", data[offset + 4 + 8 * i:
                                                              offset + 12 + 8 * i])
        at = offset + sub
        if platform != 3 or struct.unpack(">H", data[at:at + 2])[0] != 4:
            continue
        segx2 = struct.unpack(">H", data[at + 6:at + 8])[0]
        seg = segx2 // 2
        ends = struct.unpack(f">{seg}H", data[at + 14:at + 14 + segx2])
        starts = struct.unpack(f">{seg}H", data[at + 16 + segx2:at + 16 + 2 * segx2])
        deltas = struct.unpack(f">{seg}h", data[at + 16 + 2 * segx2:at + 16 + 3 * segx2])
        ranges_at = at + 16 + 3 * segx2
        ranges = struct.unpack(f">{seg}H", data[ranges_at:ranges_at + segx2])
        out = {}
        for s in range(seg):
            for code in range(starts[s], ends[s] + 1):
                if code == 0xFFFF:
                    continue
                if ranges[s] == 0:
                    glyph = (code + deltas[s]) & 0xFFFF
                else:
                    a = ranges_at + 2 * s + ranges[s] + 2 * (code - starts[s])
                    glyph = struct.unpack(">H", data[a:a + 2])[0]
                    glyph = (glyph + deltas[s]) & 0xFFFF if glyph else 0
                out[code] = glyph
        return out
    raise ValueError("the font has no Unicode character map")


def metrics(fonts: Path) -> dict:
    sizes = range(9, 25)
    regular = font_widths(fonts / "tt2001m_.ttf", sizes)
    bold = font_widths(fonts / "tt2003m_.ttf", sizes)
    characters = sorted(set().union(*(set(table) for table in regular.values()))
                        & set().union(*(set(table) for table in bold.values())))
    text = "".join(characters)
    return {"font": "PrimaSans BT", "characters": text,
            "widths": {f"{style}/{size}": [table[size][c] for c in characters]
                       for style, table in ((0, regular), (1, bold)) for size in sizes}}


# -- taking the owner out ---------------------------------------------------------------------

class Sanitiser:
    def __init__(self, configuration: config.Configuration):
        self.configuration = configuration
        uc = self.uc = configuration.user_configuration()
        states = uc.values()["m_states"].items
        self.system = {M.state_name(s): s for s in states if M.state_name(s) in SYSTEM_STATES}
        missing = SYSTEM_STATES - set(self.system)
        if missing:
            raise SystemExit(f"the configuration has no state {', '.join(sorted(missing))}")
        activity = self.system[ACTIVITY_STATE].values()
        # Off is the activity state's last value: activities are numbered from 0
        self.off = activity["m_maxVal"] - 1
        self.tables = set()        # lookups already cut down, shared between streams
        self.kit = M.Kit.collect(uc, *(configuration.menu(n) for n in configuration.menus()))

    def is_device_state(self, value) -> bool:
        return M.is_a(value, "state.StateVariable") and M.state_name(value) not in SYSTEM_STATES

    def assistant_free(self, value):
        """A Remote Assistant check, as what it does when the Assistant is off (its value 3):
        an activity's or Off's next screen, without the Assistant's prompts."""
        while M.is_a(value, "action.Action"):
            act = M.action(value)
            if act.name != "State.evaluate" or \
                    M.state_name(act.operands[0]) != "HarmonyAssistantVisibility":
                return value
            if M.integer_value(act.operands[2]) == 3:
                return act.operands[3]
            value = act.operands[4]
        raise SystemExit("a Remote Assistant check has no branch for the Assistant off")

    def clean(self, root, keep_menu) -> None:
        """Take every device, activity, Help and Assistant screen out of `root`."""
        system = self.system

        def swap(value):
            # one copy of each system state: the Context's, as the remote resolves them
            if M.is_a(value, "state.StateVariable") and M.state_name(value) in system:
                return system[M.state_name(value)]
            if M.is_a(value, "action.Action"):
                act = M.action(value)
                if act.name == "State.evaluate" and \
                        M.state_name(act.operands[0]) == "HarmonyAssistantVisibility" and \
                        any("_HarmonyAssistant_" in name for name in self.menus_named(value)):
                    return self.assistant_free(value)
            return value
        M.substitute(root, swap)
        for value in list(M.walk(root)):
            if M.is_a(value, "action.Action"):
                act = M.action(value)
                if act.name == "Lookup.fromState" and \
                        M.state_name(act.operands[1]) == ACTIVITY_STATE and \
                        id(act.operands[0]) not in self.tables:
                    self.tables.add(id(act.operands[0]))
                    self.activity_table(act.operands[0])
                if act.name in ("State.setValue", "State.forceValue", "State.evaluate") and \
                        M.state_name(act.operands[0]) == ACTIVITY_STATE:
                    at = 1 if act.name != "State.evaluate" else 2
                    number = act.operands[at]
                    if M.integer_value(number) == self.off:
                        # a new Integer: the stream may share this one with other uses
                        value.external[1].items[at] = self.kit.integer(0)
                    elif M.integer_value(number) not in (None, 0):   # 0: done already
                        raise SystemExit(f"{act.name} sets the activity state to "
                                         f"{M.describe(number)} outside an activity: "
                                         f"{M.describe(value)}")
            if M.is_a(value, "action.ActionList"):
                items = value.external[0]
                kept = [a for a in items.custom() if isinstance(a, jser.JObject)
                        and not (M.is_a(a, "action.Action")
                                 and M.action(a).name == "State.setValue"
                                 and self.is_device_state(M.action(a).operands[0]))]
                items.data[0].values["size"] = len(kept)
                items.data[0].annotation = [len(kept).to_bytes(4, "big")] + kept
            if value.classname.endswith("BindingList"):
                pairs = [(M.binding(b)[0], b) for b in M.binding_list(value)
                         if all(keep_menu(s) for s in self.menus_named(b))]
                fresh = self.kit.hash_map(value.classname, pairs)
                value.data = fresh.data

    def menus_named(self, value):
        for found in M.walk(value):
            if M.is_a(found, "action.Action"):
                act = M.action(found)
                if act.name.startswith("Menu.") and act.operands and \
                        isinstance(act.operands[0], str):
                    yield str(act.operands[0])

    def activity_table(self, table) -> None:
        """An activity-state lookup with only Off left in it, as entry 0."""
        entries = [(k, v) for k, v in M.lookup_table(table)
                   if M.integer_value(k) == self.off]
        if len(entries) != 1:
            raise SystemExit("an activity lookup has no entry for Off: "
                             + str([(M.describe(k), M.describe(v)[:60]) for k, v in M.lookup_table(table)]))
        table.values()  # noqa: B018 - for symmetry with reading
        part = next(p for p in table.data if "m_exactMatches" in p.values)
        part.values["m_exactMatches"] = self.kit.hash_map(
            "java.util.HashMap", [(self.kit.integer(0), entries[0][1])])

    def context(self) -> jser.JObject:
        """The Context, cleaned - before any screen, whose state variables become its."""
        uc = self.uc
        values = uc.values()
        part = next(p for p in uc.data if "m_states" in p.values)
        states = values["m_states"]
        states.items = [s for s in states.items if M.state_name(s) in SYSTEM_STATES]
        activity = self.system[ACTIVITY_STATE].data[0].values
        activity["m_maxVal"], activity["m_currentValue"] = 1, 0
        # the tutorial's pictures are not carried
        names = values["m_imageStrings"].values()["m_fileNames"]
        names.items = [None if isinstance(n, str) and "/tutorial/" in n else n
                       for n in names.items]
        self.clean(uc, keep_menu)
        part.values["m_states"] = states
        return uc


def keep_menu(name: str) -> bool:
    return name in FIXED or bool(GENERATED.match(name)) or name.startswith("SetVolume")


def mark_words(root, words: dict, where: str) -> None:
    for value in M.walk(root):
        if value.classname.endswith("FontRenderImp"):
            values = value.data[0].values
            text = values.get("m_wholeText")
            if text is None or str(text) == "":
                continue
            if str(text) not in words:
                raise SystemExit(f"{where}: no message for the label {str(text)!r}")
            if words[str(text)] not in generate.SLIDER_ENDS:      # a build knows their place
                values["m_textAlignY"] = placement(values)
            values["m_wholeText"] = jser.JString(catalogue.MARK + words[str(text)])
            values["m_Text"] = jser.JArray(values["m_Text"].desc, [jser.JString("")])
            for name in ("m_textLineX", "m_textLineY"):
                values[name] = jser.JArray(values[name].desc, [0])
            values["m_lines"] = 1


def placement(render: dict) -> int:
    """How Logitech's server placed a label's lines down its box, as the label's alignment:
    0 at the top (a title), 1 centred. The remote draws stored lines where they are, so
    the alignment says nothing to it; a build reads it to lay out new words the same way
    (text.py)."""
    ys = list(render["m_textLineY"].items)
    box = render["m_TextOffsets"].values()
    size = render["m_font"].items[0].values()["size"]
    centred = box["y"] + (box["height"] - len(ys) * size) // 2 + size
    return 0 if ys and ys[0] == box["y"] + size and ys[0] != centred else 1


def menu_items(menu) -> list:
    return [x for x in menu.external[7].custom() if isinstance(x, jser.JObject)]


def pages(menu) -> list:
    container = menu.external[10]
    return [p for p in container.external[3].custom() if isinstance(p, jser.JObject)]


def page_items(page):
    return page.external[5]


def _one_button(menu) -> bool:
    buttons = [x for x in page_items(pages(menu)[0]).custom()
               if isinstance(x, jser.JObject) and x.classname.endswith("ButtonImp")]
    return len(buttons) == 1


def set_list(array_list, items) -> None:
    array_list.data[0].values["size"] = len(items)
    array_list.data[0].annotation = [max(len(items), 10).to_bytes(4, "big")] + list(items)


def one_page(menu, keep_button) -> None:
    """Cut a screen of buttons down to its first page, holding the buttons
    `keep_button(item, index)` keeps."""
    container = menu.external[10]
    first = pages(menu)[0]
    items = [x for x in page_items(first).custom() if isinstance(x, jser.JObject)]
    set_list(page_items(first), [x for i, x in enumerate(items) if keep_button(x, i)])
    set_list(container.external[3], [first])


def blank_button(button) -> None:
    """A button with no words, no picture of its own and nothing to do."""
    values = button.data[0].values
    render = values["m_FontRender"].data[0].values
    render["m_wholeText"] = jser.JString("")
    render["m_Text"] = jser.JArray(render["m_Text"].desc, [jser.JString("")])
    render["m_lines"] = 1
    for name in ("m_textLineX", "m_textLineY"):
        render[name] = jser.JArray(render[name].desc, [0])
    values["m_IconImage"].external = [b"\x00"]


def strip_screen(menu, name: str, kit) -> None:
    """A Help or Remote Assistant screen cut to a blank template: its geometry kept, every
    word and picture gone, every action and binding emptied. A build (generate.py) clones
    it, lays its words in and wires its buttons. The label alignment is kept, so a build
    places new words the way Logitech's server placed them (top or centred)."""
    for value in M.walk(menu):
        if value.classname.endswith("FontRenderImp"):
            text = value.data[0].values
            if text.get("m_wholeText") not in (None, ""):
                text["m_textAlignY"] = placement(text)
            text["m_wholeText"] = jser.JString("")
            text["m_Text"] = jser.JArray(text["m_Text"].desc, [jser.JString("")])
            text["m_lines"] = 1
            for axis in ("m_textLineX", "m_textLineY"):
                text[axis] = jser.JArray(text[axis].desc, [0])
        if "m_IconImage" in (value.data[0].values if value.data else {}):
            value.data[0].values["m_IconImage"].external = [b"\x00"]
        action = value.data[0].values.get("m_action") if value.data else None
        # a button that runs an action is emptied for the build to wire; one that raises
        # an event (the top bar's "Close", which leaves Help) keeps it - the build only
        # relabels it
        if isinstance(action, jser.JObject) and (M.is_a(action, "action.Action")
                                                 or M.is_a(action, "action.ActionList")):
            value.data[0].values["m_action"] = kit.action_list([])
    menu.external[0] = len(name.encode()).to_bytes(2, "big") + name.encode()
    menu.external[5] = kit.binding_list([])


# One of each thing on an activity's screens, in the order the `Activity` template holds
# them after what every page has (the Help button, its wings, the status lights): a corner
# button, the corner of the screen shown, a place of a side bar, a picture that is a
# button (a digit), and a button of the page of commands.
PROTOTYPES = (("_Numpad", "pushlist_default"), ("_Numpad", "numpad_selected"),
              ("_Numpad", "menuslot001_default"), ("_Numpad", "1_default"),
              ("_Pushlist", "button_default"))
EVERY_PAGE = ("helpbutton_default", "helpbutton_leftwing", "helpbutton_rightwing")


def activity_screens(configuration) -> tuple[str, dict]:
    """(menu name, {screen name: its container}) of an activity with a number pad beside
    a cable box's page keys, the fullest of the donor's."""
    for name in configuration.menus():
        if name.endswith("_Default"):
            held = configuration.menu(name).external[8].custom()[1:]
            screens = {str(held[i]): held[i + 1] for i in range(0, len(held), 2)}
            if "WatchTvDigital_Numpad" in screens:
                return name, screens
    raise SystemExit("the donor configuration has no digital television activity to make "
                     "the Activity template from")


def activity_template(configuration, images, kit):
    """An activity's screens, cut down to one page with one of each thing on them."""
    name, _screens = activity_screens(configuration)
    menu = configuration.menu(name)
    held = menu.external[8].custom()[1:]
    screens = {str(held[i]): held[i + 1] for i in range(0, len(held), 2)}

    def picture(item):
        index = item.values()["m_BackgroundImage"].external[0]
        return str(images.items[int.from_bytes(index[1:5], "big")]).rsplit("/", 1)[-1] \
            if index[0] else ""

    def items(ending):
        screen = next(c for n, c in screens.items() if n.endswith(ending))
        page = next(p for p in screen.external[3].custom() if isinstance(p, jser.JObject))
        return [x for x in page_items(page).custom() if isinstance(x, jser.JObject)]
    chosen = [item for item in items("_Pushlist")
              if "m_BackgroundImage" not in item.values()
              or picture(item).startswith(EVERY_PAGE)
              or item.classname.rsplit(".", 1)[-1] not in ("ButtonImp", "LabelImp")]
    for ending, stem in PROTOTYPES:
        item = next(x for x in items(ending) if "m_BackgroundImage" in x.values()
                    and picture(x).startswith(stem))
        if item.values()["m_FontRender"].values().get("m_wholeText") is not None:
            blank_button(item)
        if item.classname.endswith("ButtonImp"):
            item.data[0].values["m_action"] = kit.action_list([])
        chosen.append(item)
    screen = next(c for n, c in screens.items() if n.endswith("_Pushlist"))
    page = next(p for p in screen.external[3].custom() if isinstance(p, jser.JObject))
    set_list(page_items(page), chosen)
    set_list(screen.external[3], [page])
    page.external[0] = utf("Activity")
    menu.external[0] = utf("Activity")
    menu.external[5] = kit.binding_list([])
    table = menu.external[8]
    table.data[0].annotation = [(11).to_bytes(4, "big") + (1).to_bytes(4, "big"),
                                jser.JString("Activity"), screen]
    set_list(menu.external[9], [jser.JString("Activity")])
    menu.external[10] = screen
    for item in menu_items(menu):                # its title: the activity's name
        render = item.values().get("m_FontRender")
        if render is not None and render.values().get("m_wholeText"):
            text = render.data[0].values
            text["m_textAlignY"] = placement(text)
            text["m_wholeText"] = jser.JString("")
            text["m_Text"] = jser.JArray(text["m_Text"].desc, [jser.JString("")])
    mark_words(menu, {"Ajuda": "topbar.help", "Dispositivos": "activity.devices"},
               "Activity")
    return menu


def utf(text: str) -> bytes:
    return len(text.encode()).to_bytes(2, "big") + text.encode()


def starting_template(configuration, out: Path):
    """The screen an activity shows while it starts, with no name on it and its pictures
    numbered as the scaffold's Context lists them."""
    name = next(n for n in configuration.menus() if n.endswith("_ActivityStarting"))
    label = name[:-len("_ActivityStarting")]
    menu = configuration.menu(name)
    theirs = configuration.user_configuration().values()["m_imageStrings"].values()[
        "m_fileNames"].items
    stored = out / "templates" / "userconfiguration.bin"
    context = jser.read_object(stored.read_bytes())
    ours = context.values()["m_imageStrings"].values()["m_fileNames"].items

    def number(picture: str) -> int:
        """Its place in the scaffold's list of pictures, added at the end if it has none.
        An owner's own background, which every screen is drawn on, is the theme's here."""
        if not picture.startswith("themes/"):
            picture = BACKGROUND
        if not (out / "jar" / "image" / picture).is_file():
            raise SystemExit(f"the scaffold has no picture {picture}")
        if picture not in ours:
            ours.append(jser.JString(picture))
            stored.write_bytes(jser.write([context]))
        return ours.index(picture)
    for value in M.walk(menu):
        if value.classname.endswith("ImageFactoryImage") and value.external[0][0]:
            index = int.from_bytes(value.external[0][1:5], "big")
            value.external = [b"\x01" + number(str(theirs[index])).to_bytes(4, "big")]
        if value.classname.endswith("FontRenderImp"):
            text = value.data[0].values
            if text.get("m_wholeText") is not None and str(text["m_wholeText"]) == label:
                text["m_textAlignY"] = placement(text)
                text["m_wholeText"] = jser.JString("")
                text["m_Text"] = jser.JArray(text["m_Text"].desc, [jser.JString("")])
    mark_words(menu, STARTING, "ActivityStarting")
    menu.external[0] = utf("ActivityStarting")
    left = [s for s in M.strings(menu) if label in s]
    if left:
        raise SystemExit(f"ActivityStarting still says {left[:5]}")
    return menu


def add_more(source: Path, out: Path) -> int:
    """`MORE_PICTURES` and the ActivityStarting screen, out of a configuration into the
    scaffold at `out`."""
    configuration = config.read(source)
    for name in MORE_PICTURES:
        path = out / "jar" / (IMAGES + name)
        path.write_bytes(configuration.get(IMAGES + name))
        print(path)
    path = out / "templates" / "menu" / "ActivityStarting.bin"
    path.write_bytes(jser.write([starting_template(configuration, out)]))
    print(path)
    return 0


def main(argv) -> int:
    if len(argv) < 2 or {"-h", "--help"} & set(argv):
        print(__doc__)
        return 0 if {"-h", "--help"} & set(argv) else 2
    if argv[0] == "--more":
        return add_more(Path(argv[1]), Path(argv[2]) if len(argv) > 2 else DEFAULT_OUT)
    source, fonts = Path(argv[0]), Path(argv[1])
    out = Path(argv[2]) if len(argv) > 2 else DEFAULT_OUT
    configuration = config.read(source)
    sanitiser = Sanitiser(configuration)

    # names the owner gave, to make sure none is left
    owner = set()
    activity_list = configuration.menu("SelectActivity_DummyDefaultLocation")
    for value in M.walk(activity_list):
        if value.classname.endswith("FontRenderImp") and value.values().get("m_wholeText"):
            owner.add(str(value.values()["m_wholeText"]))
    for name in configuration.menus():
        if name.startswith("Device_") and name.endswith("_default"):
            owner.add(name[len("Device_"):-len("_default")])
    owner -= {"", "Ajuda"}

    # what a theme may change is written by hand, and kept (backends/harmony_1000/theming.py)
    kept = {name: (out / name).read_bytes() for name in THEME_FILES if (out / name).is_file()}
    if out.exists():
        shutil.rmtree(out)
    (out / "templates" / "menu").mkdir(parents=True)
    for name, data in kept.items():
        (out / name).write_bytes(data)

    # Logitech's platform: the toolkit, the theme, the stores a remote needs
    jar = out / "jar"
    for entry in configuration.entries:
        name = entry.name
        if name.endswith("/") or "\\" in name or "/tutorial/" in name:
            continue
        if name.startswith("data/") and name not in ("data/RamInitialise.bin",
                                                       "data/SsRf.bin"):
            continue
        if name == "data/SsRf.bin" and len(entry.data) != 19:
            raise SystemExit("the RF store is not empty; take one from a remote without "
                             "RF devices")
        path = jar / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(entry.data)

    templates = out / "templates"
    context = sanitiser.context()
    streams = {"userconfiguration": context}

    for name in FIXED:
        menu = configuration.menu(name)
        sanitiser.clean(menu, keep_menu)
        mark_words(menu, WORDS, name)
        streams[f"menu/{name}"] = menu

    # the screens a build makes, each down to one blank button
    activities = configuration.menu("SelectActivity_DummyDefaultLocation")
    one_page(activities, lambda item, i: i in (0, 1) or
             M.describe(item.values().get("m_action")).startswith("Menu.changeMenu("
                                                                   "'SystemOptions"))
    blank_button([x for x in page_items(pages(activities)[0]).custom()
                  if isinstance(x, jser.JObject)][1])
    activity_button = [x for x in page_items(pages(activities)[0]).custom()
                       if isinstance(x, jser.JObject)][1]
    activity_button.data[0].values["m_action"] = sanitiser.kit.action_list([])
    sanitiser.clean(activities, keep_menu)
    mark_words(activities, {"Ajuda": "topbar.help"}, "SelectActivity")
    streams["menu/SelectActivity"] = activities

    devices = configuration.menu("SelectDevice_PowerOff")
    sanitiser.clean(devices, keep_menu)
    one_page(devices, lambda item, i: i == 0 or
             M.describe(item.values().get("m_action")) == "Menu.popMenu()")
    device_button = [x for x in page_items(pages(devices)[0]).custom()
                     if isinstance(x, jser.JObject)][0]
    blank_button(device_button)
    device_button.data[0].values["m_action"] = sanitiser.kit.action_list([])
    mark_words(devices, {"Dispositivos": "devices.title"}, "SelectDevice")
    streams["menu/SelectDevice"] = devices

    name = next(n for n in configuration.menus() if n.startswith("Device_"))
    device = configuration.menu(name)
    sanitiser.clean(device, keep_menu)
    one_page(device, lambda item, i: i == 0)
    command_button = [x for x in page_items(pages(device)[0]).custom()
                      if isinstance(x, jser.JObject)][0]
    blank_button(command_button)
    command_button.data[0].values["m_action"] = sanitiser.kit.action_list([])
    device.external[5] = sanitiser.kit.binding_list([])
    device.external[0] = len(b"Device").to_bytes(2, "big") + b"Device"
    for item in menu_items(device):
        render = item.values().get("m_FontRender")
        if render is not None and render.values().get("m_wholeText"):
            text = render.data[0].values
            text["m_textAlignY"] = placement(text)
            text["m_wholeText"] = jser.JString("")
            text["m_Text"] = jser.JArray(text["m_Text"].desc, [jser.JString("")])
    mark_words(device, {"Actividade actual": "device.current-activity"}, "Device")
    streams["menu/Device"] = device

    screens = activity_template(
        configuration, context.values()["m_imageStrings"].values()["m_fileNames"],
        sanitiser.kit)
    sanitiser.clean(screens, keep_menu)
    streams["menu/Activity"] = screens

    # the Help and Remote Assistant screens a build makes, each a blank template. The
    # screens themselves are the owner's, so only one of each shape is kept, emptied:
    # a Help question (title, prompt, two answers), a Help instruction (title, prompt,
    # one button), an Assistant notice (prompt, one button) and an Assistant question
    # (prompt, two answers).
    shapes = {
        "HelpQuestion": next(n for n in configuration.menus()
                             if n.endswith("_PowerOn.Main") and "_Step1_" in n),
        "HelpInstruction": next((n for n in configuration.menus()
                                 if "_SetInput " in n and n.endswith(".Main")
                                 and _one_button(configuration.menu(n))), None),
        "AssistantInfo": next(n for n in configuration.menus()
                              if n.endswith("_HarmonyAssistant_Basic1")),
        "AssistantQuestion": next(n for n in configuration.menus()
                                  if n.endswith("_HarmonyAssistant_Normal_Suppress")),
    }
    for shape, source in shapes.items():
        if source is None:
            raise SystemExit(f"the donor configuration has no screen to make the "
                             f"{shape} template from")
        screen = configuration.menu(source)
        strip_screen(screen, shape, sanitiser.kit)
        streams[f"menu/{shape}"] = screen

    for stream_name, root in streams.items():
        for value in M.walk(root):
            if value.classname.endswith("FontRenderImp"):
                said = value.values().get("m_wholeText")
                if said is not None and str(said) != "" and \
                        catalogue.ENGLISH.marked(str(said)) is None:
                    raise SystemExit(f"{stream_name} has the unmarked label {str(said)!r}")
        left = {s for s in M.strings(root) if not s.startswith("themes/")
                and any(name in s for name in owner)
                or re.search(r"Synchronize|HarmonyAssistant_|_Default$|^Device_.+_default$",
                             s)}
        if left:
            raise SystemExit(f"{stream_name} still says {sorted(left)[:5]}")
        for value in M.walk(root):
            if M.is_a(value, "state.StateVariable") and \
                    M.state_name(value) not in SYSTEM_STATES:
                raise SystemExit(f"{stream_name} still has the state "
                                 f"{M.state_name(value)}")
        data = jser.write([root])
        jser.read(data)
        (templates / f"{stream_name}.bin").write_bytes(data)

    (out / "NOTICE.md").write_text(NOTICE, "utf-8")
    (out / "README.md").write_text(README, "utf-8")
    (out / "metrics.json").write_text(json.dumps(metrics(fonts), ensure_ascii=False,
                                                 separators=(",", ":")) + "\n", "utf-8")
    print(f"wrote {out}: {sum(1 for p in jar.rglob('*') if p.is_file())} platform files, "
          f"{len(streams)} templates")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
