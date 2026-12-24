#!/usr/bin/env python3
"""Remote profiles: which remote we are talking to, and what it can do.

Nothing in Afterglow should assume a particular remote. A profile says how to
recognise one, which payload format its configuration uses, what it can do, and -
crucially - **whether writing to it has ever actually been verified**.

A profile is a JSON file in `library/remotes/`, so supporting another remote of an
already-implemented architecture is adding a file, not editing code:

    {
      "schema": "afterglow-remote/1",
      "id": "harmony-900",
      "model": "Harmony 900",
      "identity": {"arch": 15, "skin": 61, "flash": "0x01:0x49", "board": "0.1.0"},
      "payload": "pk",
      "backend": "harmony-pk",
      "status": "verified",
      "capabilities": {"rf_blaster": true, "touchscreen": true},
      "infrared": {"native_protocols": ["nec1"]}
    }

## `status` is a safety gate, not a label

    read-only    identity is known; importing and inspection only
    experimental configs are built AND written: Flash to Remote warns that support is
                 experimental and saves what is on the remote to Dumps/ first
    verified     configs have been built AND flashed to this remote successfully

A profile's `tried` says where an experimental remote's builds have run, where that is no
real remote: "emulator", or "nowhere" when nothing has run them. What the interface says of
the remote then says so.

A profile's `write_off` keeps a remote that can be built for from being written: the
sentence says why. Every way of writing refuses it, Flash a Configuration File with Force
included, whatever remote is attached and whatever file is given (`require_writable`,
`Remote._require_writing_on`, `prewrite.file_checks`). Export still builds the file.

`experimental` is a promise to every user, not a developer switch: anyone can flash an
experimental remote from the Flash tab. Getting a config wrong can strand hardware that
cannot be re-flashed from a vendor server any more, so a new profile defaults to
`read-only`, and is committed as `experimental` only once a build has been flashed with
the first-write tool on a developer's checkout and the remote booted it
(docs/first-write.md) - or, by the maintainer's decision for one remote, once its builds
ran on the remote's own firmware in an emulator, with `tried` saying it.

The skin id identifies the model (`library/remotes/models.json`, indexed by skin,
from Concordance's table). Identity is read straight out of a config's
`<INTENDEDVERSION>`, which is exactly what libconcord's `get_identity` returns.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field, replace
from pathlib import Path

from .i18n import translated
from . import paths

SCHEMA = "afterglow-remote/1"
LIBRARY = paths.library("remotes")

VERIFIED = "verified"
EXPERIMENTAL = "experimental"
READ_ONLY = "read-only"
UNTESTED = "untested"  # legacy profile value; loaded as READ_ONLY
# A profile's `tried`, where its builds have run on no real remote: in an emulator of it, or
# nowhere at all
EMULATOR = "emulator"
NOWHERE = "nowhere"
STATUSES = frozenset({READ_ONLY, EXPERIMENTAL, VERIFIED})
# what a key's label is, for its translation (RemoteProfile.key_label)
KEY_LABEL = "a key of the remote"
LANGUAGE = "a language the remote can show"


class UnknownRemote(LookupError):
    """No profile matches this configuration's identity. `identity` is the file's (None
    when what is unknown is a profile id a project names - `remote`), `model` what
    Logitech's catalogue calls the remote, when it names it: problems.unsupported says it
    for what was being done. The message is the technical line, for the log."""

    def __init__(self, message: str = "", *, identity: dict | None = None,
                 model: str | None = None, remote: str | None = None):
        super().__init__(message)
        self.identity, self.model, self.remote = identity, model, remote


class NotWritable(PermissionError):
    """Refusing to write a config for a remote nobody has verified."""


class NotBuildable(PermissionError):
    """Refusing to build for a profile that has not entered controlled testing."""


# What the interface can offer, and the order it offers it in. Every profile's
# `interface` section has to name the subset its remote has - there is no default, since
# a default is a guess about a remote nobody described.
TABS = ("devices", "activities", "settings", "flash")
DEVICE_PAGES = ("search", "identity", "commands", "screen", "sound", "picture", "inputs",
                "timing", "advanced")
ACTIVITY_PAGES = ("identity", "roles", "favourites", "screen_buttons", "hard_buttons",
                  "startup", "power", "advanced")
SETTINGS_FIELDS = ("output_file", "owner", "language", "rf_blasters", "theme",
                   "background", "slideshow", "assistant", "welcome", "preferences")
# The device Timing page's fields, by the project key each one sets.
TIMING_FIELDS = ("always_on", "power_delay", "press_presilence", "press_interkey",
                 "hold_presilence", "hold_interkey", "input_delay", "app_power_delay",
                 "inter_device_delay")
# What each list may contain, and what it must: a device is its commands, and so on.
INTERFACE = {
    "tabs": (TABS, ("devices", "flash")),
    "device_pages": (DEVICE_PAGES, ("identity", "commands")),
    "activity_pages": (ACTIVITY_PAGES, ("identity", "roles")),
    "settings": (SETTINGS_FIELDS, ("output_file",)),
    "timing": (TIMING_FIELDS, ()),
}


def _seconds_ok(spec) -> bool:
    """A picture's "seconds": none, or a range and the default in it."""
    if spec is None:
        return True
    numbers = [*spec.get("range", ()), spec.get("default")] if isinstance(spec, dict) else []
    return (len(numbers) == 3 and all(isinstance(n, int) for n in numbers)
            and 0 < numbers[0] <= numbers[2] <= numbers[1])


def _check_interface(profile_id: str, interface, preferences) -> None:
    """Refuse a profile whose interface section is missing, incomplete or unknown."""
    if not isinstance(interface, dict):
        raise ValueError(f"{profile_id}: no interface section - a profile must name the "
                         "tabs, editor pages, settings and languages its remote has")
    for key, (known, required) in INTERFACE.items():
        listed = interface.get(key)
        if not isinstance(listed, list):
            raise ValueError(f"{profile_id}: interface.{key} must be a list")
        unknown = [name for name in listed if name not in known]
        if unknown:
            raise ValueError(f"{profile_id}: unknown interface.{key} {unknown}; "
                             f"known: {list(known)}")
        missing = [name for name in required if name not in listed]
        if missing:
            raise ValueError(f"{profile_id}: interface.{key} must include {missing}")
    if {"sound", "picture"} & set(interface["device_pages"]) and \
            not interface.get("activity_layouts"):
        raise ValueError(f"{profile_id}: interface.device_pages lists a device's Sound and "
                         "Picture pages only on a remote with activity_layouts, which has "
                         "the two keys")
    grid = interface.get("screen_grid")
    if grid is not None and not (
            isinstance(grid, dict) and set(grid) <= {"device", "activity"} and all(
                isinstance(size, list) and len(size) == 2
                and all(isinstance(n, int) and n > 0 for n in size)
                for size in grid.values())):
        raise ValueError(f"{profile_id}: interface.screen_grid gives a device's and an "
                         "activity's page as [columns, rows]")
    screens = interface.get("activity_screens")
    if screens is not None and not (
            isinstance(screens, dict) and isinstance(screens.get("tabs"), list)
            and all(isinstance(tab, dict) and tab.get("group") and tab.get("flag")
                    for tab in screens["tabs"])):
        raise ValueError(f"{profile_id}: interface.activity_screens lists its tabs, each "
                         "with the group it shows and the property that turns it on")
    icons = interface.get("type_icons")
    if icons is not None and icons is not False and not (
            isinstance(icons, dict) and set(icons) <= {"folder", "fallback", "without"}
            and isinstance(icons.get("folder"), str)
            and isinstance(icons.get("without", []), list)
            and isinstance(icons.get("fallback", ""), str)):
        raise ValueError(f"{profile_id}: interface.type_icons names the folder of the "
                         "remote's device and activity icons, and optionally the one it "
                         "draws for a type it has none for, or \"without\", the types it "
                         "draws none for - or is false, for a remote that draws none")
    buttons = interface.get("activity_buttons")
    if buttons is not None and not (
            isinstance(buttons, list) and all(
                isinstance(pair, list) and len(pair) == 2 for pair in buttons)):
        raise ValueError(f"{profile_id}: interface.activity_buttons lists [label, value] "
                         "for each key an activity can be put on")
    if not isinstance(interface.get("favourites_button", ""), str):
        raise ValueError(f"{profile_id}: interface.favourites_button is the label of the "
                         "button an activity's screen opens its favourites with")
    if interface.get("favourites_button_place", "first") not in ("first", "last"):
        raise ValueError(f"{profile_id}: interface.favourites_button_place is \"first\" or "
                         "\"last\"")
    favourites = interface.get("favourites", {})
    grid = favourites.get("grid", [1, 1]) if isinstance(favourites, dict) else None
    counts = [favourites.get(key, 0) for key in ("seen", "logitech", "limit")] \
        if isinstance(favourites, dict) else [None]
    notes = favourites.get("notes", {}) if isinstance(favourites, dict) else None
    if not (isinstance(favourites, dict) and isinstance(favourites.get("lead", ""), str)
            and isinstance(favourites.get("form", ""), str)
            and isinstance(grid, list) and len(grid) == 2
            and all(isinstance(n, int) and n > 0 for n in grid)
            and all(isinstance(n, int) and n >= 0 for n in counts)
            and isinstance(favourites.get("scrolls", False), bool)
            and isinstance(notes, dict) and all(
                isinstance(k, str) and k.isdigit() and isinstance(v, str)
                for k, v in notes.items())):
        raise ValueError(f"{profile_id}: interface.favourites says how the remote shows "
                         "favourites: \"lead\" is the label of a button its build puts "
                         "first on their screen, \"grid\" [columns, rows] a page of them "
                         "where it is not the activity screen's, \"seen\" the most one "
                         "activity has in a real Logitech file we hold, \"form\" what they are "
                         "there in a few words (\"a list of names\"), \"logitech\" the "
                         "most Logitech's software let one have, \"limit\" the most the "
                         "remote holds, \"scrolls\" true for a list that scrolls one at "
                         "a time, \"notes\" a line per skin (\"50\": text)")
    pictures = interface.get("pictures", {})
    offered = {"background", "slideshow"} & set(interface["settings"])
    if not (isinstance(pictures, dict) and offered <= set(pictures) and all(
            isinstance(spec, dict) and isinstance(spec.get("size"), list)
            and len(spec["size"]) == 2
            and all(isinstance(n, int) and n > 0 for n in spec["size"])
            and isinstance(spec.get("most", 1), int)
            and _seconds_ok(spec.get("seconds"))
            for name, spec in pictures.items() if not name.startswith("_"))):
        raise ValueError(f"{profile_id}: interface.pictures gives the size of the owner's "
                         "own \"background\" and \"slideshow\" pictures as {\"size\": "
                         "[width, height]}, \"most\" how many, and \"seconds\" how "
                         "long each shows as {\"range\": [least, most], \"default\": n}")
    for flag in ("favourite_logos", "screen_icons", "screen_groups", "activity_layouts",
                 "keys_off_device_page"):
        if not isinstance(interface.get(flag, True), bool):
            raise ValueError(f"{profile_id}: interface.{flag} is true or false")
    if interface.get("start_order", "list") not in ("list", "first"):
        raise ValueError(f"{profile_id}: interface.start_order is \"list\", or \"first\" "
                         "for a remote that starts only the first device of the list first")
    without = interface.get("skins_without_layouts", [])
    if not isinstance(without, list) or not all(isinstance(s, int) for s in without):
        raise ValueError(f"{profile_id}: interface.skins_without_layouts lists the skins "
                         "that have no Sound and Picture keys")
    languages = interface.get("languages")
    if not isinstance(languages, list) or not languages or not all(
            isinstance(pair, list) and len(pair) == 2 for pair in languages):
        raise ValueError(f"{profile_id}: interface.languages must list [label, LocaleId]")
    offered = {k for k in (preferences or {}) if not k.startswith("_")}
    if "preferences" in interface["settings"] and not offered:
        raise ValueError(f"{profile_id}: interface.settings offers preferences but the "
                         "profile defines none")
    if offered and "preferences" not in interface["settings"]:
        raise ValueError(f"{profile_id}: preferences are defined but interface.settings "
                         "does not offer them")
    for key, spec in (preferences or {}).items():
        if key.startswith("_"):
            continue
        # a preference is a file the remote reads at boot, or - `"compiled": true` - one
        # the backend builds into the configuration (the Harmony One's and 800's)
        for required in ("label", "default") + (() if spec.get("compiled") is True
                                                else ("file",)):
            if required not in spec:
                raise ValueError(f"{profile_id}: preference {key} has no {required}")
        if ("choices" in spec) == ("range" in spec):
            raise ValueError(f"{profile_id}: preference {key} needs choices or a range")


def comparable(field: str, value):
    """An identity value in the form a configuration file and a live remote share.

    The board is major.minor.micro, and only the first two are recorded anywhere but
    the live remote: Concordance writes every dump's header as `%i.%i.0`, and Logitech's
    own Harmony 900 files all say 0.1.0, while a live 900 reports its real micro
    revision (0.1.15 on one). Comparing all three refused remotes that are the same
    model, so the micro revision is left out of every comparison.
    """
    if field == "board" and isinstance(value, str):
        return ".".join(value.split(".")[:2])
    # The flash chip as manufacturer:device numbers, however the hex is cased or written:
    # a live One reported `0x1f:0xc8` against the profile's `0x1F:0xC8`, and the same chip
    # was refused.
    if field == "flash" and isinstance(value, str):
        try:
            return tuple(int(part, 16) for part in value.split(":"))
        except ValueError:
            return value
    return value


@dataclass(frozen=True)
class RemoteProfile:
    id: str
    model: str
    arch: int | None = None
    skin: int | None = None
    flash: str | None = None
    board: str | None = None
    software_type: int | None = None
    # What the remote reports as its software type while in Safe Mode - the Harmony
    # 900 says 4 there, 0 otherwise. The same remote, running its recovery image: it
    # can still be read and written, and writing it is how it gets out.
    safe_mode_software_type: int | None = None
    firmware_min: str | None = None
    firmware_max: str | None = None
    payload: str = ""          # required in the JSON; see load()
    backend: str = ""          # implementation selector, separate from capabilities
    status: str = READ_ONLY
    # Where an experimental remote's builds have run, when on no real one: EMULATOR, NOWHERE
    tried: str = ""
    # Why a remote that can be built for is not written: a sentence, or "" when it is
    write_off: str = ""
    # How to reach a remote that does not answer after a write that finished, where it is
    # not what every remote needs: said before a write and after a restart nothing saw.
    not_answering: str = ""
    capabilities: dict = field(default_factory=dict)
    # IR meaning is portable; reproduction is not. This records which semantic
    # protocols the backend can lower and what kind of waveform evidence it requires.
    infrared: dict = field(default_factory=dict)
    # What this model can be told: its device and activity types, and the physical keys
    # its case has. Read out of the remote's own firmware, and different per model - a
    # remote without a touchscreen has no screen buttons, one with fewer keys has fewer
    # slots. Empty for a profile that has not been worked out yet.
    vocabulary: dict = field(default_factory=dict)
    # The <Property> entries this model has. Same reasoning as `vocabulary`: the sets
    # differ between models, so this is not something to keep in the code.
    vocabulary_properties: dict = field(default_factory=dict)
    # What the interface shows for this model - tabs, editor pages, settings rows, the
    # languages its firmware has - and the remote's own settings files. Both are the
    # profile's to say: models differ in all of them.
    interface: dict = field(default_factory=dict)
    preference_definitions: dict = field(default_factory=dict)
    # Other skin numbers for the same remote: the same firmware sold under another
    # model number (the Harmony 1100 is skin 63 and 62). Matched like `skin`.
    other_skins: tuple = ()
    # Other board revisions of the same remote (the Harmony 1100 is board 0.3 and 0.5).
    # Matched like `board`.
    other_boards: tuple = ()
    # A file whose header names another board or flash chip is still this remote's: it
    # opens, and is checked by this profile before a write. A write to a remote with one
    # asks first, as for every profile.
    any_revision_opens: bool = False
    notes: str = ""
    # How the remote appears on USB, where a platform needs to know: `windows_keep_awake`
    # lists the USB ids (`0400:C359`) of a HID remote Windows must not suspend
    # (windows_awake.py).
    usb: dict = field(default_factory=dict)
    # {skin: scaffold}: a model sold under this firmware with a look of its own - the
    # Harmony 600's grey pictures, scaffolds/harmony-600 - for its backend to build with
    looks: dict = field(default_factory=dict)
    # The remote a project that names none is for ("default": true): projects saved
    # before remotes were named are the Harmony 900's. Not a status: several remotes can
    # be verified, only one can be the default.
    default: bool = False
    # What a configuration may hold on this remote - its capacities and the counts its
    # format caps - for the backend's limits() rows. Numbers measured or
    # read per model, so the profile's, not the code's.
    limits: dict = field(default_factory=dict)
    # What to do after a write that stopped, where the remote's own way back differs from
    # the usual one (problems.py, "remote.write_stopped"): "finishing", stopped at the
    # last step with everything sent, and "sending", stopped before that. {again} in them
    # is where the configuration to put back is.
    write_stopped: dict = field(default_factory=dict)
    # The remote's own folder (`<id>/profile.json`), which holds what belongs to this
    # remote alone - its drawing. None for a profile that is a bare JSON file.
    folder: Path | None = None
    # The folder's `art.json`: the drawing, where each key sits on it, and how it was cut
    # from the user guide (tools/remote_art.py). Kept out of the profile, which says what
    # the remote is rather than how it looks.
    art: dict | None = None
    # How much of the remote a configuration may take (space.py): the profile's
    # `space.measures`, each a safe and a true limit. Empty: no bar and no warning.
    space: dict = field(default_factory=dict)

    @property
    def skins(self) -> tuple:
        return tuple(s for s in (self.skin, *self.other_skins) if s is not None)

    @property
    def boards(self) -> tuple:
        return tuple(b for b in (self.board, *self.other_boards) if b is not None)

    def same_board(self, a, b) -> bool:
        """Whether two board revisions are this remote's, or simply equal."""
        known = {comparable("board", board) for board in self.boards}
        a, b = comparable("board", a), comparable("board", b)
        return a == b or {a, b} <= known

    def _offered(self, key: str) -> tuple:
        """The listed names, in the interface's own order (checked when loaded)."""
        known, _required = INTERFACE[key]
        listed = self.interface[key]
        return tuple(name for name in known if name in listed)

    @property
    def tabs(self) -> tuple:
        """The main window's tabs this model has, in window order."""
        return self._offered("tabs")

    @property
    def device_pages(self) -> tuple:
        return self._offered("device_pages")

    @property
    def activity_pages(self) -> tuple:
        return self._offered("activity_pages")

    @property
    def settings_fields(self) -> tuple:
        return self._offered("settings")

    def picture_size(self, kind: str) -> tuple[int, int]:
        """What the owner's own "background" or "slideshow" picture is brought to."""
        return tuple(self.interface["pictures"][kind]["size"])

    def pictures_most(self, kind: str) -> int:
        """How many of that picture there may be."""
        return int(self.interface["pictures"][kind].get("most", 1))

    def picture_seconds(self, kind: str) -> tuple[int, int, int] | None:
        """How long that picture shows, as (least, most, default); None: not offered."""
        spec = self.interface["pictures"][kind].get("seconds")
        return (*spec["range"], spec["default"]) if spec else None

    @property
    def timing_fields(self) -> tuple:
        """The device Timing page's fields this remote's builder uses."""
        return self._offered("timing")

    @property
    def timing_defaults(self) -> dict:
        """What this remote's builder uses for a Timing field a device leaves unset,
        where it is not the Timing page's usual default (`interface.timing_defaults`):
        a 650 or 700 device that names no pause between digits gets the tenth of a
        second every send waits (MyHarmony's 100 ms), so its editor shows 100, not 500."""
        return dict(self.interface.get("timing_defaults") or {})

    @property
    def activity_buttons(self) -> tuple[tuple[str, str], ...]:
        """The keys an activity can be put on - the 650's and 700's Watch TV, Watch a
        Movie and Listen to Music - as (label, the project's `activity_button` value);
        none on a remote whose activities have no keys of their own."""
        return tuple(tuple(pair) for pair in self.interface.get("activity_buttons") or ())

    @property
    def device_page_rule(self):
        """What a device's own page leaves out until it is arranged, as this remote's
        builder lays it out - for `project_devices.screen_buttons`, so the editor shows
        the page the build writes: the backend's own rule where it has one (the One's
        and 650 family's `keys.off_device_page`: any command a key sends but Return and
        Home), else `keys_off_device_page`."""
        rule = getattr(self._backend_keys(), "off_device_page", None)
        return rule if callable(rule) else self.keys_off_device_page

    @property
    def layout_rows_need_text(self) -> bool:
        """Whether this remote's builder leaves a command whose text was cleared off a
        device's Sound or Picture page nobody arranged, as the 5xx's does."""
        return bool(getattr(self._backend_keys(), "LAYOUT_ROWS_NEED_TEXT", False))

    def _backend_keys(self):
        import importlib
        try:
            return importlib.import_module(
                f"afterglow.backends.{self.backend.replace('-', '_')}.keys")
        except ImportError:
            return None

    @property
    def keys_off_device_page(self) -> bool:
        """Whether a device's own page, until it is arranged, leaves out the commands its
        hard keys send, as Logitech's 900 pages do (`project_devices.screen_buttons`)."""
        return bool(self.interface.get("keys_off_device_page", False))

    @property
    def screen_icons(self) -> bool:
        """Whether a button on an activity's screen can carry one of the remote's icons;
        the 650's and 700's draw their labels alone."""
        return bool(self.interface.get("screen_icons", True))

    @property
    def screen_groups(self) -> bool:
        """Whether the build writes an activity's buttons in the 1100's groups of them
        (`screen_groups`); elsewhere a move makes them one list (`migrate._screen`)."""
        return bool(self.interface.get("screen_groups", False))

    @property
    def identify_to_learn(self) -> bool:
        """Whether libconcord has to know which remote this is before it learns a key from
        another one: it then learns in a way of that remote's own."""
        return bool(self.infrared.get("identify_to_learn", False))

    @property
    def start_order(self) -> str:
        """How the remote switches an activity's devices on: `list`, in the order they are
        listed, or `first`, the first of them first and the others in Off's order."""
        return self.interface.get("start_order", "list")

    @property
    def activity_layouts(self) -> bool:
        """Whether an activity here has Sound and Picture layouts - the 5xx's and the
        688's Sound and Picture keys, which turn its keys and screen over to one device
        for a while (activity_layouts) - so its editor offers them beside its own."""
        return bool(self.interface.get("activity_layouts", False))

    def layout_kinds(self, skin=None) -> tuple[str, ...]:
        """The layouts an activity has on this remote - ("sound", "picture"), or none:
        a profile can have the layouts and one of its skins not the keys for them,
        listed in ``interface.skins_without_layouts``."""
        if not self.activity_layouts:
            return ()
        if skin is not None and int(skin) in {
                int(s) for s in self.interface.get("skins_without_layouts") or ()}:
            return ()
        return ("sound", "picture")

    def device_layout_pages(self, skin=None) -> tuple[str, ...]:
        """The Sound and Picture pages of its own a device can have arranged on this
        remote, of ``layout_kinds``: those ``interface.device_pages`` lists."""
        return tuple(kind for kind in self.layout_kinds(skin) if kind in self.device_pages)

    @property
    def favourites_button(self) -> str | None:
        """The button a remote puts on an activity's screen when the activity has
        favourites, which opens them - the 650's and 700's "Favorite Channels" - or None
        where favourites are a page of their own."""
        return self.interface.get("favourites_button") or None

    @property
    def favourites_button_last(self) -> bool:
        """Whether that button comes after the activity's own, not before them."""
        return self.interface.get("favourites_button_place") == "last"

    @property
    def has_favourites(self) -> bool:
        """Whether an activity can have favourites: a page of its editor, or a screen of
        the activity's that shows them, where they are edited (the 1100 and the 1000)."""
        return "favourites" in self.activity_pages or any(
            tab.get("channels") for tab in (self.activity_screens or {}).get("tabs") or [])

    @property
    def favourite_logos(self) -> bool:
        """Whether a favourite here can carry a logo. The 650's and 700's cannot: no
        configuration Logitech built for them has one, so a logo would be Afterglow's
        invention, and their favourites are labels."""
        return bool(self.interface.get("favourite_logos", True))

    @property
    def favourites_lead(self) -> str | None:
        """A button the remote's build puts first on an activity's favourites screen - the
        650's and 700's "Commands", back to the activity's buttons - or None."""
        return (self.interface.get("favourites") or {}).get("lead") or None

    @property
    def favourites_grid(self) -> tuple[int, int] | None:
        """[columns, rows] of a page of favourites where the remote lays them out apart
        from its activity screen; None where they share its grid."""
        grid = (self.interface.get("favourites") or {}).get("grid")
        return tuple(grid) if grid else None

    @property
    def favourites_seen(self) -> int | None:
        """The most favourites one activity has in any real Logitech file we hold for
        this remote - not a limit: past it nobody has seen the remote cope. 0 where no
        real file of it has any; None where we hold no real file of it to count."""
        return (self.interface.get("favourites") or {}).get("seen")

    @property
    def favourites_logitech(self) -> int | None:
        """The most favourite channels Logitech's software let an activity have on this
        remote (its product catalogue's MaxFavoriteChannels) - its rule, not the remote's:
        a build may hold more."""
        return (self.interface.get("favourites") or {}).get("logitech") or None

    @property
    def favourites_limit(self) -> int | None:
        """The most favourites the remote holds on an activity - a measured limit of its
        format (the 688's 254), unlike `favourites_seen` - or None."""
        return (self.interface.get("favourites") or {}).get("limit") or None

    @property
    def favourites_scroll(self) -> bool:
        """True where the favourites are a list the remote scrolls one place at a time,
        `favourites_grid`'s rows in view, rather than pages that turn."""
        return bool((self.interface.get("favourites") or {}).get("scrolls"))

    def favourites_note(self, skin) -> str | None:
        """A line under the favourites for one skin of a profile that covers several -
        where favourites sit on that model - or None."""
        if skin is None:
            return None
        return ((self.interface.get("favourites") or {}).get("notes") or {}).get(str(skin))

    @property
    def favourite_logo_size(self) -> tuple[int, int] | None:
        """The size Logitech made a favourite's logo for this remote, when it is known:
        the 900's are 89x55 and fill their button edge to edge. None where no Logitech
        logo has been measured, and a logo is fitted inside the cell instead."""
        size = self.interface.get("favourite_logo_size")
        return (int(size[0]), int(size[1])) if size else None

    @property
    def activity_screens(self) -> dict | None:
        """An activity's screen as a set of tabs, for a remote that has one (the 1100):
        each tab's group, the property that turns it on, and its named slots - or None
        where an activity's screen is one page of buttons."""
        return self.interface.get("activity_screens")

    def activity_tabs(self, act: dict) -> dict:
        """{property: "True"} for the tabs a new activity's screen has, on a remote whose
        activity screen is a set of tabs (the 1100) - each turned on by a property, and
        with none on, the remote shows no screen at all. As Logitech gives them for the
        activity's type (the `applies_to` of each tab's property), or as it gives a
        generic activity for a type it never used; and any tab the activity has buttons
        on. An activity's own property says otherwise."""
        screens = self.activity_screens
        if not screens:
            return {}
        declared = (self.properties or {}).get("activity") or {}

        def given(kind):
            out = set()
            for tab in screens["tabs"]:
                applies = (declared.get(tab["flag"]) or {}).get("applies_to")
                if applies == "all" or kind in (applies or ()):
                    out.add(tab["flag"])
            return out

        flags = given(act.get("type") or "VirtualGeneric") or given("VirtualGeneric")
        groups = {name for name, _buttons in act.get("screen_groups") or []}
        if act.get("soft_buttons") and not act.get("screen_groups"):
            groups.add("Misc")
        # an activity with favourites shows them: the screen of channels takes its
        # corner from whatever its type would have put there
        if act.get("image_buttons") or act.get("channels"):
            for tab in screens["tabs"]:
                if tab.get("channels"):
                    groups.add(tab["group"])
                    flags -= {other["flag"] for other in screens["tabs"]
                              if other is not tab and other.get("corner") is not None
                              and other.get("corner") == tab.get("corner")}
        flags |= {tab["flag"] for tab in screens["tabs"] if tab["group"] in groups}
        return {flag: "True" for flag in sorted(flags)}

    def required_tabs(self, properties: dict | None = None) -> dict:
        """{property: "True"} for the tabs an activity screen cannot do without (the
        1100's Numbers - see the profile's `_required`)."""
        screens = self.activity_screens or {}
        # A complete import may use a different remote's control groups.
        marker = screens.get("required_if_present")
        if marker and properties is not None and properties.get(marker) is None:
            return {}
        return {tab["flag"]: "True" for tab in screens.get("tabs") or []
                if tab.get("required")}

    def start_screen(self, shown: list[str], kind: str | None = None) -> str | None:
        """The screen a new activity opens on, of the groups it shows: the one the
        profile's `start_by_type` gives its type ``kind``, else the first its
        `start_prefers` lists, as Logitech set them."""
        screens = self.activity_screens or {}
        own = [group for group, kinds in (screens.get("start_by_type") or {}).items()
               if kind in kinds]
        return next((group for group in own + (screens.get("start_prefers") or [])
                     if group in shown), None)

    def shown_tabs(self, act: dict) -> list[dict]:
        """The tabs an activity's screen shows: its own properties, else what a new
        activity of its type gets (`activity_tabs`). An imported activity's properties
        are all it has, except for required tabs."""
        screens = self.activity_screens
        if not screens:
            return []
        given = {} if act.get("properties_complete") else self.activity_tabs(act)
        flags = {**given, **(act.get("properties") or {})}
        flags.update(self.required_tabs(flags if act.get("properties_complete") else None))
        return [tab for tab in screens["tabs"] if flags.get(tab["flag"]) == "True"]

    @staticmethod
    def tab_layout(tab: dict, model: str | None) -> list | None:
        """A tab's fixed places, row by row - for the game controller, the pad the
        remote draws for the main device's `model`, or None for a model it draws none
        for. None too for a tab without fixed places."""
        if "layouts" not in tab:
            return tab.get("layout")
        for name, models in (tab.get("layout_by_model") or {}).items():
            if (model or "") in models:
                return tab["layouts"][name]
        return None

    def place_defaults(self, act: dict, devices: dict) -> dict:
        """{group: {place: {device, command, label?}}} - what a fixed place the activity
        does not set sends, on the tabs it shows: the command of the main device (its
        `control`) that goes by the place's name, or by one of the names `fill` lists for
        it; with the tab's `labels` entry, on a tab that draws a label. The side bars'
        places the same, where the profile says what they hold (`side_bar_fill`: rules by
        activity type and screen, the first that names a place deciding it). `devices` is
        {id: device}, each with its `commands` ([name, ...] rows) and `model`. Nothing
        for an imported activity: it has what Logitech gave it."""
        if act.get("properties_complete"):
            return {}
        device = devices.get(act.get("control"))
        if not device:
            return {}
        have = {row[0] for row in device.get("commands") or []}
        out = {}
        for tab in self.shown_tabs(act):
            places = {}
            for row in self.tab_layout(tab, device.get("model")) or []:
                for place in row:
                    if not place:
                        continue
                    names = [place, *(tab.get("fill") or {}).get(place, [])]
                    command = next((name for name in names if name in have), None)
                    if command:
                        places[place] = {"device": device["id"], "command": command}
                        label = (tab.get("labels") or {}).get(place)
                        if label and "label" in tab.get("draws", ()):
                            places[place]["label"] = label
            for place, names in self.side_bar_names(act.get("type"), tab).items():
                command = next((name for name in names if name in have), None)
                if command:
                    places[place] = {"device": device["id"], "command": command}
            if places:
                out[tab["group"]] = places
        return out

    def side_bar_names(self, kind: str | None, tab: dict) -> dict:
        """{side-bar place: the commands it holds by default, the best first} on ``tab``
        of an activity of type ``kind`` (`side_bar_fill`); empty where the profile says
        nothing or the tab has no side bars."""
        out: dict = {}
        if tab.get("side_bars", True):
            for rule in (self.activity_screens or {}).get("side_bar_fill") or []:
                if kind in rule.get("types", [kind]) and \
                        tab["group"] in rule.get("groups", [tab["group"]]):
                    for place, names in rule["places"].items():
                        out.setdefault(place, names)
        return out

    def screen_grid(self, kind: str) -> tuple[int, int] | None:
        """(columns, rows) of a device's or an activity's page of buttons on this
        remote's screen, filled row by row - None for a remote with no such page."""
        size = (self.interface.get("screen_grid") or {}).get(kind)
        return tuple(size) if size else None

    @property
    def type_icons(self) -> tuple[Path | None, str | None]:
        """(the folder of this remote's own device and activity icons, the icon it draws
        for a type it has none for or None). The folder holds `devices/<Type>.png` and
        `activities/<Type>.png`; the profile's `interface.type_icons` names it inside the
        package (a Harmony One's and 800's are in their scaffolds), and a profile that
        does not has the Harmony 900's and 1100's, `icons/`, with no stand-in. A type the
        remote draws nothing for is in the profile's `without`. (None,
        None) for a remote that draws no such icons - the 650's and 700's menus are
        names alone - so nothing shows one."""
        if self.interface.get("type_icons") is False:
            return None, None
        given = self.interface.get("type_icons") or {}
        folder = paths.root() / given["folder"] if given.get("folder") else paths.icons()
        return folder, given.get("fallback") or None

    @property
    def draws_type_icons(self) -> bool:
        """Whether a device or an activity has a picture here (its type's icon): an
        editor leaves no room for one on a remote that draws none."""
        return self.type_icons[0] is not None

    @property
    def languages(self) -> tuple:
        """(label, LocaleId) pairs this model's firmware has, in menu order."""
        return tuple(tuple(pair) for pair in self.interface["languages"])

    @property
    def preferences(self) -> dict:
        """{key: definition} for the remote's own settings files, in display order."""
        return {k: v for k, v in (self.preference_definitions or {}).items()
                if not k.startswith("_")}

    @property
    def verified(self) -> bool:
        return self.status == VERIFIED

    @property
    def buildable(self) -> bool:
        return self.status in (EXPERIMENTAL, VERIFIED)

    def can(self, capability: str) -> bool:
        return bool(self.capabilities.get(capability))

    def ir_strategy(self, signal: dict) -> str:
        """How this remote can reproduce a portable signal, without guessing.

        `unsupported` still means the signal is valid and describable; it means only
        that this backend has no proven lowering for it.
        """
        from . import ir_signal

        ir_signal.validate(signal)
        backend = self.backend or self.infrared.get("backend")
        native = signal.get("native") or {}
        evidence_names = (backend,) if backend else ()
        if backend:
            # Backend aliases are migration knowledge, not portable signal semantics.
            # Resolve them through the generic registry so a renamed backend can still
            # reproduce native evidence stored by an older private project.
            from . import backends
            implementation = backends.get(backend)
            evidence_names = getattr(
                implementation, "NATIVE_EVIDENCE_NAMES",
                getattr(implementation, "BACKEND_NAMES", evidence_names),
            )
        has_native_evidence = any(native.get(name) for name in evidence_names)
        if signal["kind"] == "protocol":
            if signal["protocol"] in self.infrared.get("native_protocols", []):
                return "native-protocol"
            if self.infrared.get("waveform") == "carrier-period" and backend:
                return "render-waveform"
            return "unsupported"
        if signal["kind"] == "waveform":
            waveform = self.infrared.get("waveform")
            if waveform == "native-evidence-only" and backend:
                if has_native_evidence:
                    return "native-waveform"
            if waveform == "carrier-period" and backend:
                if has_native_evidence or signal.get("carrier_hz"):
                    return "native-waveform"
            return "unsupported"
        return "unsupported"

    @property
    def properties(self) -> dict:
        """Which <Property> entries this model has, and what its firmware does with
        each. Merged with the shared descriptions by `properties.catalog`."""
        return {k: v for k, v in (self.vocabulary_properties or {}).items()
                if not k.startswith("_")}

    @property
    def device_types(self) -> dict:
        """{identifier: readable label}, in the order the interface should offer them."""
        return dict(self.vocabulary.get("device_types") or {})

    @property
    def activity_types(self) -> list:
        """[(label, identifier)], in menu order - which is not alphabetical and not the
        order the identifiers sort in."""
        return [tuple(pair) for pair in self.vocabulary.get("activity_types") or []]

    @property
    def hard_keys(self) -> list:
        """The physical buttons this case has, by the name a config calls them."""
        return list(self.vocabulary.get("hard_keys") or [])

    @property
    def hard_key_aliases(self) -> dict:
        """{a name this model's keys were once called: the key's real name}."""
        return dict(self.vocabulary.get("hard_key_aliases") or {})

    @property
    def hard_key_layout(self) -> list[dict]:
        """Where each physical button sits on the case, for drawing a picture of it.

        One cell per button: grid row and column, spans, the key's configuration name
        (None for a button the configuration cannot bind) and the label printed on it.
        """
        return [
            {"row": row, "column": column, "rows": rows, "columns": columns,
             "key": key, "label": label}
            for row, column, rows, columns, key, label
            in self.vocabulary.get("hard_key_layout") or []
        ]

    @property
    def hard_key_art(self) -> dict | None:
        """The remote's own picture and where each key sits on it, for the keys view:
        {"svg": path, "view": (x, y, w, h) shown, "keys": {key: (x, y, w, h)},
        "unassignable": {name: (x, y, w, h)}, "cut": (top, bottom) or None,
        "joins": (y, ...), "cropped": ("top", "bottom")} in the drawing's units - a key
        cut from a ring is the corners of its wedge instead; `cut` a band left out and
        closed up, the 650's screen between its activity keys and Menu; `joins` where the
        drawing itself had such a band closed up, the 688's screen; `cropped` the ends of
        the case its view leaves out - or None for a remote nobody has drawn yet (the
        grid of `hard_key_layout` then)."""
        art = self.art
        if not art or self.folder is None:
            return None
        return {"svg": self.folder / art["svg"],
                "view": tuple(art["view"]) if art.get("view") else None,
                "keys": {key: tuple(box) for key, box in art["keys"].items()},
                "unassignable": {name: tuple(box) for name, box
                                 in (art.get("unassignable") or {}).items()},
                "cut": tuple(art["cut"]) if art.get("cut") else None,
                "joins": tuple(art.get("joins") or ()),
                "cropped": tuple(art.get("cropped") or ())}

    def key_label(self, key: str) -> str:
        """A key as people call it - "Volume +", "OK" - rather than as a configuration
        does: the profile's `hard_key_labels`, else the label its grid prints, else the
        name with its words apart."""
        labels = self.vocabulary.get("hard_key_labels") or {}
        if key in labels:
            return translated(labels[key], KEY_LABEL)
        for cell in self.hard_key_layout:
            if cell["key"] == key and cell["label"]:
                return translated(cell["label"], KEY_LABEL)
        return re.sub(r"(?<=[a-z])(?=[A-Z0-9])", " ", key)

    def require_writable(self) -> None:
        """Whatever can be built can be written, unless its profile turns writing off
        (`write_off`). An experimental remote is written the
        same way as a verified one, after a warning and a backup the interface takes
        first (UpdateTab.flash): a separate test-write flow with typed phrases and
        byte-exact read-back checks only failed good writes, and stopped no one."""
        if not self.buildable:
            from .problems import say
            raise NotWritable(say("build.read_only_write", model=self.model))
        if self.write_off:
            from .problems import say
            raise NotWritable(say("build.write_off", model=self.model,
                                  reason=translated(self.write_off)))

    def require_buildable(self) -> None:
        if not self.buildable:
            from .problems import say
            raise NotBuildable(say("build.read_only", model=self.model))

    def identity_mismatches(self, identity: dict, *, require_all: bool = False,
                            stated=None) -> list[str]:
        """Describe conflicts with the identity constraints declared by this profile.

        Import may identify an older header that omits a field, but a destructive write
        must pass ``require_all=True`` and prove every declared constraint - every one the
        file can state, ``stated`` (ezhex.stated): an MH configuration's description names
        only its skin, and the remote it goes to is checked on every field regardless.
        """
        mismatches = []
        identity = self.normal_identity(identity)
        skin = identity.get("skin")
        if self.other_skins and skin in self.other_skins:
            identity = {**identity, "skin": self.skin}      # the same remote
        board = identity.get("board")
        if self.other_boards and isinstance(board, str) and self.same_board(board, self.board):
            identity = {**identity, "board": self.board}    # another revision of it
        for name, expected in (
            ("arch", self.arch),
            ("skin", self.skin),
            ("flash", self.flash),
            ("board", self.board),
            ("software_type", self.software_type),
        ):
            if expected is None:
                continue
            actual = identity.get(name)
            if actual is None or actual == -1:
                if require_all and (stated is None or name in stated):
                    mismatches.append(f"{name} is unavailable (expected {expected})")
            elif comparable(name, actual) != comparable(name, expected):
                mismatches.append(f"{name} is {actual} (expected {expected})")

        firmware = identity.get("firmware")
        if self.firmware_min or self.firmware_max:
            if not firmware:
                if require_all:
                    mismatches.append("firmware is unavailable")
            else:
                actual = _version(firmware)
                if self.firmware_min and actual < _version(self.firmware_min):
                    mismatches.append(
                        f"firmware is {firmware} (minimum {self.firmware_min})")
                if self.firmware_max and actual > _version(self.firmware_max):
                    mismatches.append(
                        f"firmware is {firmware} (maximum {self.firmware_max})")
        return mismatches

    def in_safe_mode(self, identity: dict) -> bool:
        """Whether this identity is this remote's Safe Mode (see
        `safe_mode_software_type`)."""
        return (self.safe_mode_software_type is not None
                and identity.get("software_type") == self.safe_mode_software_type)

    def normal_identity(self, identity: dict) -> dict:
        """The identity as the remote reports it outside Safe Mode."""
        if self.in_safe_mode(identity) and self.software_type is not None:
            return {**identity, "software_type": self.software_type}
        return identity

    def matches(self, identity: dict) -> bool:
        """Whether every identity field present agrees with this profile."""
        return not self.identity_mismatches(identity)

    def to_json(self) -> dict:
        return {
            "schema": SCHEMA, "id": self.id, "model": self.model,
            "identity": {
                **{k: v for k, v in (("arch", self.arch), ("skin", self.skin),
                                     ("flash", self.flash), ("board", self.board),
                                     ("software_type", self.software_type))
                   if v is not None},
                **({"firmware": {k: v for k, v in (("min", self.firmware_min),
                                                    ("max", self.firmware_max)) if v}}
                   if self.firmware_min or self.firmware_max else {}),
                **({"other_skins": list(self.other_skins)} if self.other_skins else {}),
                **({"other_boards": list(self.other_boards)} if self.other_boards else {}),
                **({"any_revision_opens": True} if self.any_revision_opens else {}),
                **({"safe_mode_software_type": self.safe_mode_software_type}
                   if self.safe_mode_software_type is not None else {}),
            },
            "payload": self.payload, "backend": self.backend, "status": self.status,
            **({"tried": self.tried} if self.tried else {}),
            **({"write_off": self.write_off} if self.write_off else {}),
            **({"not_answering": self.not_answering} if self.not_answering else {}),
            "capabilities": self.capabilities,
            "infrared": {k: v for k, v in self.infrared.items() if k != "backend"},
            "vocabulary": self.vocabulary,
            "properties": self.vocabulary_properties, "interface": self.interface,
            "preferences": self.preference_definitions, "notes": self.notes,
            **({"space": self.space} if self.space else {}),
            **({"write_stopped": self.write_stopped} if self.write_stopped else {}),
        }


def _required_payload(data: dict) -> str:
    """A profile must say which payload format its configuration uses.

    This used to default to the Harmony 900's format, which quietly contradicted the
    promise at the top of this module: a new profile that forgot the field was not
    rejected, it was silently declared to be a PK ZIP tree. A wrong payload type is not
    a cosmetic error - it decides how bytes are written to hardware that has no vendor
    recovery left. Make the profile say it.
    """
    payload = data.get("payload")
    if not isinstance(payload, str) or not payload.strip():
        raise ValueError(
            f"remote profile {data.get('id', '?')!r} does not name a payload format; "
            "add a \"payload\" naming one of afterglow.payloads")
    return payload.strip()


def _infrared(data: dict) -> dict:
    infrared = data.get("infrared") or {}
    if not isinstance(infrared.get("identify_to_learn", False), bool):
        raise ValueError(f"remote profile {data.get('id', '?')!r}: "
                         "infrared.identify_to_learn is true or false")
    return infrared


def _required_backend(data: dict) -> str:
    """Read the top-level selector, accepting the old infrared location on import."""
    infrared = data.get("infrared") or {}
    backend = data.get("backend") or infrared.get("backend")
    if not isinstance(backend, str) or not backend.strip():
        raise ValueError(
            f"remote profile {data.get('id', '?')!r} does not name a backend; "
            "add a top-level \"backend\"")
    if data.get("backend") and infrared.get("backend") \
            and data["backend"].strip() != infrared["backend"].strip():
        raise ValueError(
            f"remote profile {data.get('id', '?')!r} names conflicting backends")
    return backend.strip()


def _status(data: dict) -> str:
    status = data.get("status", READ_ONLY)
    if status == UNTESTED:
        return READ_ONLY
    if status not in STATUSES:
        raise ValueError(
            f"remote profile {data.get('id', '?')!r} has unknown status {status!r}")
    return status


def _version(value: str) -> tuple[int, ...]:
    try:
        parts = tuple(int(part) for part in str(value).split("."))
    except ValueError as exc:
        raise ValueError(f"invalid dotted firmware version {value!r}") from exc
    return parts + (0,) * (4 - len(parts))


def _tried(data: dict) -> str:
    """The profile's `tried`, checked: a value nothing words would go unsaid."""
    tried = data.get("tried", "")
    if tried not in ("", EMULATOR, NOWHERE):
        raise ValueError(f"{data.get('id')}: tried is \"{EMULATOR}\", \"{NOWHERE}\" or left out")
    return tried


def _write_off(data: dict) -> str:
    """The profile's `write_off`, checked: a sentence. `true`, or an empty one, would turn
    writing off without a reason, or not at all."""
    if "write_off" not in data:
        return ""
    reason = data["write_off"]
    if not isinstance(reason, str) or not reason.strip().endswith("."):
        raise ValueError(f"{data.get('id')}: write_off is the sentence that says why, or "
                         "left out")
    return reason.strip()


def writing_off(identity: dict) -> RemoteProfile | None:
    """The profile that keeps the remote with this skin from being written, whatever else
    it reports (its board, its Safe Mode), or None."""
    return next((p for p in load_all()
                 if p.write_off and identity.get("skin") in p.skins), None)


def _from_json(data: dict) -> RemoteProfile:
    if data.get("schema") != SCHEMA:
        raise ValueError(f"expected schema {SCHEMA!r}, got {data.get('schema')!r}")
    ident = data.get("identity", {})
    firmware = ident.get("firmware") or {}
    if not isinstance(firmware, dict):
        raise ValueError("identity.firmware must contain optional min/max versions")
    for bound in (firmware.get("min"), firmware.get("max")):
        if bound:
            _version(bound)
    if firmware.get("min") and firmware.get("max") \
            and _version(firmware["min"]) > _version(firmware["max"]):
        raise ValueError("identity.firmware min is newer than max")
    payload, backend = _required_payload(data), _required_backend(data)
    _check_interface(data.get("id"), data.get("interface"), data.get("preferences"))
    return RemoteProfile(
        id=data["id"], model=data["model"],
        arch=ident.get("arch"), skin=ident.get("skin"), flash=ident.get("flash"),
        board=ident.get("board"), software_type=ident.get("software_type"),
        safe_mode_software_type=ident.get("safe_mode_software_type"),
        firmware_min=firmware.get("min"), firmware_max=firmware.get("max"),
        payload=payload, backend=backend,
        status=_status(data),
        tried=_tried(data),
        write_off=_write_off(data),
        not_answering=data.get("not_answering", ""),
        capabilities=data.get("capabilities", {}),
        infrared=_infrared(data),
        vocabulary=data.get("vocabulary", {}),
        vocabulary_properties=data.get("properties", {}),
        interface=data["interface"],
        preference_definitions=data.get("preferences", {}),
        other_skins=tuple(ident.get("other_skins") or ()),
        other_boards=tuple(ident.get("other_boards") or ()),
        any_revision_opens=bool(ident.get("any_revision_opens")),
        notes=data.get("notes", ""),
        usb=dict(data.get("usb") or {}),
        looks={int(skin): scaffold for skin, scaffold in (data.get("looks") or {}).items()},
        default=data.get("default") is True,
        limits=data.get("limits") or {},
        write_stopped=_write_stopped(data.get("id"), data.get("write_stopped")),
        space=_space(data.get("id"), data.get("space")),
    )


def _write_stopped(profile_id, texts) -> dict:
    """The profile's `write_stopped`, checked: both texts or none, so a write that stops
    is never answered with half of the advice."""
    texts = {k: v for k, v in (texts or {}).items() if not k.startswith("_")}
    if texts and (set(texts) != {"finishing", "sending"}
                  or not all(isinstance(v, str) and "{again}" in v for v in texts.values())):
        raise ValueError(f"{profile_id}: write_stopped needs a \"finishing\" and a "
                         "\"sending\" text, each with {again}")
    return texts


def _space(profile_id, space) -> dict:
    """The profile's `space` block, checked here so a typo fails when the library loads
    rather than as a missing bar. Each measure has an id, a true limit and a safe limit;
    the safe one is 97% of the true one unless the profile gives it. A measure with a
    safe limit and no true one only warns: nothing past it is ever refused. "basis" says
    where the safe limit was found when not on a real remote ("emulator")."""
    if not space:
        return {}
    from . import space as space_rules
    measures = []
    for entry in space.get("measures") or ():
        kind = entry.get("id")
        if kind not in space_rules.KINDS:
            raise ValueError(f"{profile_id}: unknown space measure {kind!r}")
        true = entry.get("true")
        if true is None and isinstance(entry.get("safe"), int) and entry["safe"] > 0:
            pass                              # warn-only: no limit past the safe one
        elif not isinstance(true, int) or true <= 0:
            raise ValueError(f"{profile_id}: space measure {kind} needs a true limit")
        safe = entry.get("safe", int((true or 0) * space_rules.SAFE_SHARE))
        if not isinstance(safe, int) or not 0 < safe <= (true or safe):
            raise ValueError(f"{profile_id}: space measure {kind} has a safe limit "
                             "above its true one")
        edge = entry.get("edge")
        if edge is not None and (not isinstance(edge, int) or edge <= safe
                                 or (true is not None and edge > true)):
            raise ValueError(f"{profile_id}: space measure {kind} has an edge outside "
                             "its safe and true limits")
        if entry.get("basis", "") not in space_rules.BASES:
            raise ValueError(f"{profile_id}: space measure {kind} has an unknown basis "
                             f"{entry.get('basis')!r}")
        measures.append(dict(entry, safe=safe))
    return {"measures": measures}


PROFILE = "profile.json"
ART = "art.json"


def load_all(library: Path | str = LIBRARY) -> list[RemoteProfile]:
    """Every profile in the library, verified ones first.

    A remote is a folder - `<id>/profile.json`, with whatever else is the remote's own
    beside it, so removing the folder removes all of it. A bare `<id>.json` is read too,
    for a profile that has nothing else."""
    library = Path(library)
    found = [(path / PROFILE, path) for path in sorted(library.iterdir())
             if (path / PROFILE).is_file()] if library.is_dir() else []
    found += [(path, None) for path in sorted(library.glob("*.json"))
              if path.name != "models.json"]
    # Read once, and again only when a file changed: this is asked per device card,
    # per window refresh and twice per identify, and parsing every profile each time
    # was most of what some of those cost.
    files = [path for path, _folder in found] + [
        art for _path, folder in found if folder is not None
        for art in sorted(folder.glob("art*.json"))]
    try:
        signature = (str(library.resolve()),
                     tuple((str(f), f.stat().st_mtime_ns, f.stat().st_size)
                           for f in files if f.is_file()))
    except OSError:
        signature = None
    if signature is not None and _LOADED.get("signature") == signature:
        return list(_LOADED["profiles"])
    profiles = _read_profiles(found)
    if signature is not None:
        _LOADED.update(signature=signature, profiles=profiles)
    return list(profiles)


_LOADED: dict = {}


def _art_problem(drawn) -> str | None:
    """Why a remote's art.json cannot be drawn from, or None."""
    if not isinstance(drawn, dict):
        return "it is not an object"
    if not isinstance(drawn.get("svg"), str):
        return "it names no svg"
    # a box, [x, y, width, height], or the corners of a wedge cut from a ring
    if not isinstance(drawn.get("keys"), dict) or not all(
            isinstance(box, list) and len(box) >= 4 and len(box) % 2 == 0
            and all(isinstance(n, (int, float)) for n in box)
            for box in drawn["keys"].values()):
        return "its keys are not {key: [x, y, width, height]}"
    for part in ("view", "cut"):
        if drawn.get(part) is not None and not (
                isinstance(drawn[part], list)
                and all(isinstance(n, (int, float)) for n in drawn[part])):
            return f"its {part} is not a list of numbers"
    return None


def _read_profiles(found) -> list[RemoteProfile]:
    profiles = []
    for path, folder in found:
        try:
            profile = _from_json(json.loads(path.read_text(encoding="utf-8")))
        except (ValueError, KeyError, json.JSONDecodeError) as exc:
            print(f"[warn] ignoring remote profile {path}: {exc}")
            continue
        art = folder / ART if folder is not None else None
        try:
            drawn = json.loads(art.read_text(encoding="utf-8")) if art and art.is_file() \
                else None
        except json.JSONDecodeError as exc:            # the keys then show as a grid
            print(f"[warn] ignoring remote drawing {art}: {exc}")
            drawn = None
        problem = _art_problem(drawn) if drawn is not None else None
        if problem:                                     # a grid, not a crash in the editor
            print(f"[warn] ignoring remote drawing {art}: {problem}")
            drawn = None
        if drawn is not None and drawn.get("skins"):
            drawn = {**drawn, "skins": _skin_art(folder, drawn["skins"])}
        profiles.append(replace(profile, folder=folder, art=drawn))
    return sorted(profiles, key=lambda p: (not p.verified, p.model))


def _skin_art(folder: Path, skins) -> dict:
    """A remote whose models look apart - the 676 beside the 688 it shares a profile
    with - names a drawing for each in its art.json's `skins`, {skin: file}: each read
    as art.json is, and one that cannot be is left out, its skin drawn as the rest."""
    out = {}
    for skin, name in (skins.items() if isinstance(skins, dict) else ()):
        path = folder / str(name)
        try:
            drawn = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            print(f"[warn] ignoring remote drawing {path}: {exc}")
            continue
        problem = _art_problem(drawn)
        if problem:
            print(f"[warn] ignoring remote drawing {path}: {problem}")
            continue
        out[str(skin)] = drawn
    return out


def profile_path(profile_id: str, library: Path | str = LIBRARY) -> Path:
    """Where a profile's JSON is."""
    folder = Path(library) / profile_id / PROFILE
    return folder if folder.is_file() else Path(library) / f"{profile_id}.json"


def get(profile_id: str, library: Path | str = LIBRARY) -> RemoteProfile:
    for profile in load_all(library):
        if profile.id == profile_id:
            return profile
    raise UnknownRemote(f"no remote profile with id {profile_id!r}", remote=profile_id)


def default(library: Path | str = LIBRARY) -> RemoteProfile:
    """The remote a project targets when it names none.

    The profile that says it is (`"default": true`) - the 900, whose projects came before
    remotes were named - or, in a library where none says so, the single verified model.
    With two defaults, or none and not one verified, there is no honest answer, so this
    raises rather than picking one - the bug this replaces was every module quietly
    assuming a Harmony 900 on its own.
    """
    profiles = load_all(library)
    marked = [profile for profile in profiles if profile.default]
    if len(marked) > 1:
        raise UnknownRemote(
            f"{len(marked)} remote profiles say they are the default: "
            + ", ".join(profile.id for profile in marked))
    if marked:
        return marked[0]
    verified = [profile for profile in profiles if profile.verified]
    if len(verified) != 1:
        raise UnknownRemote(
            f"{len(verified)} remote models are verified, so a project has to name the "
            "one it is for in settings.remote")
    return verified[0]


def for_project(project: dict, library: Path | str = LIBRARY) -> RemoteProfile:
    """The profile a project is built for: the one it names, else `default()`."""
    settings = project.get("settings") or {}
    remote_id = settings.get("remote")
    profile = get(remote_id, library) if remote_id else default(library)
    return with_skin_art(profile, settings.get("skin"))


def with_skin_art(profile: RemoteProfile, skin) -> RemoteProfile:
    """The profile drawn as the model its skin names, where that model has a drawing of
    its own (art.json's `skins`); else as it is. Its keys are then the ones that drawing
    has: the profile's it draws, in their order, then any of its own."""
    drawn = (profile.art or {}).get("skins") or {}
    if skin is None or str(skin) not in drawn:
        return profile
    art = drawn[str(skin)]
    on_it = list(art.get("keys") or {})
    own = [key for key in profile.hard_keys if key in on_it]
    own += [key for key in on_it if key not in own]
    return replace(profile, art=art, vocabulary={**profile.vocabulary, "hard_keys": own})


def models(library: Path | str = LIBRARY) -> dict:
    """skin id -> {model, manufacturer} for every remote the format knows about."""
    path = Path(library) / "models.json"
    return json.loads(path.read_text(encoding="utf-8"))["models"] if path.is_file() else {}


def listed_as_other_model(profile: RemoteProfile, skin) -> str | None:
    """The model models.json names `skin` as, when that is a remote other than
    `profile`'s - "Harmony 1000" for skin 49 against the 1100 - else None.

    A skin no profile has is asked about as probably the same remote under another
    number, which is right only when nothing says otherwise: the catalogue names most
    skins, and one it names as a different model is that model. A European or
    `on_remote` variant of the profile's own model is the same remote."""
    def base(entry):
        name = (entry or {}).get("on_remote") or (entry or {}).get("model") or ""
        return name.removesuffix(" (EMEA)").strip()

    listed = models()
    try:
        named = base(listed.get(str(int(skin))))
    except (TypeError, ValueError):
        return None
    if not named or named.isdigit():
        return None
    own = {base(listed.get(str(int(each)))) for each in profile.skins}
    own |= {name.strip() for name in profile.model.split(" / ")}
    if named in own:
        return None
    return (listed.get(str(int(skin))) or {}).get("model") or named


def model_name(profile: RemoteProfile, skin=None) -> str:
    """What the remote is called, by the model its skin names - "Harmony 600" for a
    project made for one - rather than the profile's shared "Harmony 600 / 650 / 665"."""
    if skin is not None and int(skin) in profile.skins:
        name = (models().get(str(int(skin))) or {}).get("model")
        if name and not name.isdigit():
            return name
    return profile.model


def printed_name(profile: RemoteProfile, skin=None) -> str:
    """What the remote itself calls its model, for text it shows - a welcome tour's "your
    Harmony 650" - which is not always the name it is listed by: a European skin is listed
    "Harmony 650 (EMEA)" and says "Harmony 650" (models.json `on_remote`)."""
    if skin is not None and int(skin) in profile.skins:
        printed = (models().get(str(int(skin))) or {}).get("on_remote")
        if printed:
            return printed
    return model_name(profile, skin)


# identifying a remote from a configuration
_FIELDS = {"arch": rb"<PROTOCOL>(\d+)</PROTOCOL>", "skin": rb"<SKIN>(\d+)</SKIN>",
           "software_type": rb"<SOFTWARETYPE>(\d+)</SOFTWARETYPE>"}
_TEXT_FIELDS = {"flash": rb"<FLASH>([^<]*)</FLASH>", "board": rb"<BOARD>([^<]*)</BOARD>"}


def identity_of(header: bytes) -> dict:
    """The five identity fields out of a config's `<INTENDEDVERSION>` header.

    `<PROTOCOL>` is what Concordance calls the architecture; the rest are verbatim.
    """
    intended = header.split(b"<INTENDEDVERSION>", 1)[-1].split(b"</INTENDEDVERSION>", 1)[0]
    out = {}
    for key, pattern in _FIELDS.items():
        match = re.search(pattern, intended)
        if match:
            out[key] = int(match.group(1))
    for key, pattern in _TEXT_FIELDS.items():
        match = re.search(pattern, intended)
        if match and match.group(1).strip():          # an empty one says nothing
            out[key] = match.group(1).decode("ascii", "replace")
    return out


def identify(header: bytes, library: Path | str = LIBRARY) -> RemoteProfile:
    """Match a config header against the profile library.

    The skin names the model, so a header must state it: one that states nothing
    conflicts with no profile, and used to come out as the first of them - a Harmony
    900 - which is how an unidentifiable file was opened as one."""
    identity = identity_of(header)
    if "skin" not in identity:
        raise UnknownRemote(
            f"the file does not say which remote it is for (no skin in {identity or 'its header'})",
            identity=identity)
    for profile in load_all(library):
        if profile.matches(identity):
            return profile
    revision = {k: v for k, v in identity.items() if k not in ("board", "flash")}
    for profile in load_all(library):
        if profile.any_revision_opens and profile.matches(revision):
            return profile
    known = models(library).get(str(identity.get("skin")), {}).get("model")
    have = ", ".join(sorted({profile.model for profile in load_all(library)}))
    raise UnknownRemote(
        f"no profile for identity {identity}"
        + (f" (skin {identity.get('skin')} is a {known})" if known else "")
        + f". Afterglow has profiles for: {have} - see "
          "docs/harmony_pk/remote-identities.md for what is known about the others.",
        identity=identity, model=known if known and not known.isdigit() else None)


def describe(profile: RemoteProfile) -> str:
    caps = ", ".join(sorted(k for k, v in profile.capabilities.items() if v)) or "none declared"
    return (f"{profile.model}  [{profile.status}]\n"
            f"  identity     : arch {profile.arch}, skin {profile.skin}, "
            f"flash {profile.flash}, board {profile.board}\n"
            f"  payload      : {profile.payload}\n"
            f"  capabilities : {caps}\n"
            f"  backend      : {profile.backend or 'none declared'}")


def main(argv=None):
    import argparse

    parser = argparse.ArgumentParser(description="List or identify remote profiles.")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list", help="every profile in the library")
    ident = sub.add_parser("identify", help="which remote is this config for?")
    ident.add_argument("config")
    args = parser.parse_args(argv)

    if args.cmd == "list":
        for profile in load_all():
            print(describe(profile), "\n")
    else:
        from . import ezhex
        header = ezhex.read(Path(args.config).read_bytes()).header
        print(describe(identify(header)))


if __name__ == "__main__":
    main()
