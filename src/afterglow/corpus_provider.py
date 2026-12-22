#!/usr/bin/env python3
"""Lazy device lookup and safe materialization from an external Harmony archive.

The optional Logitech archive contains 278,220 devices.  The GUI's shipped library is
small enough to load eagerly; the archive is not.  This provider reads only its compact
manufacturer index, one selected manufacturer's model index, and finally the one shared
code set chosen by the user.  Nothing is copied into Afterglow's shipped library.

Archive conversion and remote reproduction are deliberately separate questions.  A
command appears in the resulting device only when the selected remote profile can lower
its reviewed semantic signal natively or encode its fixed waveform without flattening a
toggle, intro/repeat lifecycle, or an SsIr hardware limit.  The returned report retains
one verdict per source command so the GUI can show exactly what was accepted or refused.
"""
from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
import os
from pathlib import Path, PurePosixPath
import re

from . import (backends, device_json, harmony_archive, logitech_archive, paths,
               project_devices, remotes)


# Logitech's device database is read from Afterglow's own archive,
# harmonic-afterglow/harmony-ir-archive: the raw capture of Logitech's service, served by
# GitHub Pages as a static API, a device at a time (`harmony_archive`). The archive is
# Afterglow's, so it is read as it is now: a rebuild is picked up by its manifest's build.
# `AFTERGLOW_ARCHIVE_URL` reads another copy - a URL, or a checkout's `docs` folder.
LOGITECH_ARCHIVE_URL = "https://harmonic-afterglow.github.io/harmony-ir-archive"


class NoCodes(ValueError):
    """A catalogue device listed without a single code.

    Logitech's database names devices it never had codes for - their own software had
    them learned from the original remote. Such a device is still a make, a model and a
    type, so `device` carries those for adding it and learning its commands; refusing it
    outright left the user at a dead end.
    """

    def __init__(self, message: str, device: dict):
        super().__init__(message)
        self.device = device


def logitech_archive_url() -> str:
    """Where the archive's API is read from, honouring the override."""
    return os.environ.get("AFTERGLOW_ARCHIVE_URL") or LOGITECH_ARCHIVE_URL


@dataclass(frozen=True)
class Manufacturer:
    name: str
    slug: str
    devices: int


@dataclass(frozen=True)
class Model:
    manufacturer: str
    manufacturer_slug: str
    name: str
    filename: str
    global_device_id: int

    @property
    def relative_path(self) -> str:
        return f"devices/{self.manufacturer_slug}/{self.filename}"

    @property
    def display(self) -> str:
        return self.name


# Logitech's device-type numbers, by the name its own service gave each one
# (`DeviceTypeDisplayName`, beside `DeviceType` in every record of the raw device-feature
# capture), onto the 900/1100's types. This table was once filled in from the numbers'
# order and was wrong on seven of them: tape decks came in as amplifiers, cable boxes as
# game consoles, set-top boxes as PVRs, monitors as computers - and every amplifier,
# satellite receiver, projector and AV switch as a home appliance, with the remote
# treating each as what it was called.
#
# The newer kinds have no type of their own on these remotes, so they take the one
# Logitech wrote for them in real configurations: a Roku is `DvdCd`, an Apple TV
# `Computer`. Anything else unknown stays editable on the wizard's naming page.
DEVICE_TYPES = {
    1: "Television",            # Television
    2: "Vcr",                   # VCR
    3: "Cd",                    # CDPlayer
    4: "DvdCd",                 # DVD
    5: "Receiver",              # StereoReceiver
    6: "Cassette",              # TapeDeck
    7: "Projector",             # Projector
    8: "Computer",              # Computer
    9: "GameConsole",           # GameConsole
    10: "Laptop",               # Laptop
    11: "CdJukebox",            # CDJukebox
    12: "SetTopBox",            # DigitalSetTopBox
    13: "Monitor",              # Monitor
    14: "CableBox",             # CableBox
    15: "TvVcr",                # TVVCR
    16: "Satellite",            # Satellite
    18: "Pvr",                  # PVR
    19: "Amplifier",            # Amplifier
    20: "Dat",                  # DAT
    21: "CdRadioCassette",      # MiniSystemCDRadioCassette
    22: "DvdCdRadio",           # MiniSystemDvdCDRadio
    23: "DvdCdGame",            # GameConsoleWithDvd
    24: "Light",                # LightController
    25: "DvdVcr",               # DVDVCR
    28: "Laserdisc",            # LaserdiscPlayer
    29: "Minidisc",             # MinidiscPlayer
    30: "AudioVideoSwitch",     # AudioVideoSwitch
    32: "DvdVcrReceiver",       # MiniSystemDvdVcrRadio
    33: "MusicServer",          # DigitalMusicServer
    34: "DvdRecorder",          # DVDRecorder
    35: "MediaCenterPC",        # MediaCenterPC
    36: "RadioTuner",           # RadioTuner
    37: "TvDvd",                # TVDVD
    38: "TvDvdVcr",             # TVDVDVCR
    44: "HomeAppliance",        # HomeAppliance
    45: "ClimateControl",       # ClimateControl - 10,644 air conditioners and heat pumps
    47: "DvdrVcr",              # DVDRVCR
    48: "TvHdd",                # TVHDD
    51: "Computer",             # AppleTV, as Logitech wrote an Apple TV
    52: "DvdCd",                # Roku, as Logitech wrote a Roku 2 XS
    59: "ClimateControl",       # Thermostat
    63: "DvdCd",                # MediaPlayer, as a Roku
}


class LogitechCatalog:
    """Read the source archive indexes lazily and materialize one selected device."""

    def __init__(self, source, *, remote_id: str | None = None):
        self.archive = (source if isinstance(source, logitech_archive.Archive)
                        else logitech_archive.Archive(source))
        self.profile = remotes.get(remote_id) if remote_id else remotes.default()
        self._manufacturers: list[Manufacturer] | None = None
        self._models: dict[str, list[Model]] = {}

    @property
    def root(self) -> Path:
        return self.archive.root

    def manufacturers(self, query: str = "", *, limit: int = 200) -> list[Manufacturer]:
        if self._manufacturers is None:
            records = self.archive.read_json("index.json")
            if not isinstance(records, list):
                raise logitech_archive.ArchiveError("index.json must contain a list")
            found = []
            for record in records:
                if not isinstance(record, dict):
                    raise logitech_archive.ArchiveError(
                        "index.json contains a non-object manufacturer")
                name, slug = record.get("n"), record.get("s")
                count = record.get("c", 0)
                if not isinstance(name, str) or not isinstance(slug, str):
                    raise logitech_archive.ArchiveError(
                        "index.json contains an incomplete manufacturer")
                found.append(Manufacturer(name.strip(), slug, int(count)))
            self._manufacturers = found
        needle = query.strip().casefold()
        matches = [entry for entry in self._manufacturers
                   if not needle or needle in entry.name.casefold()]
        return matches[:limit]

    def manufacturer(self, name: str) -> Manufacturer:
        wanted = name.strip().casefold()
        try:
            return next(entry for entry in self.manufacturers(limit=100_000)
                        if entry.name.casefold() == wanted)
        except StopIteration:
            from .problems import NotFound, say
            raise NotFound(say("lookup.no_maker", maker=name)) from None

    def models(self, manufacturer: str, query: str = "", *, limit: int = 300) -> list[Model]:
        maker = self.manufacturer(manufacturer)
        if maker.slug not in self._models:
            relative = f"devices/{maker.slug}/index.json"
            records = self.archive.read_json(relative)
            if not isinstance(records, list):
                raise logitech_archive.ArchiveError(f"{relative} must contain a list")
            found = []
            for record in records:
                if not isinstance(record, dict):
                    raise logitech_archive.ArchiveError(
                        f"{relative} contains a non-object device")
                filename, model, global_id = (
                    record.get("f"), record.get("m"), record.get("id"))
                # Three of the 278,220 catalogue devices publish a null model and carry
                # no code set. They name nothing and can send nothing, so there is
                # nothing to list - but raising for one of them made the whole
                # manufacturer unreachable, which hid all 20,006 Sony devices. Skip the
                # entry; anything malformed in another way is still refused.
                if model is None:
                    continue
                if (not isinstance(filename, str) or not isinstance(model, str)
                        or not isinstance(global_id, int)):
                    raise logitech_archive.ArchiveError(
                        f"{relative} contains an incomplete device")
                # The archive filename is an address, but it must still be one filename.
                if PurePosixPath(filename).name != filename:
                    raise logitech_archive.ArchiveError(
                        f"device filename escapes its manufacturer: {filename!r}")
                found.append(Model(
                    maker.name, maker.slug, model.strip(), filename, global_id))
            self._models[maker.slug] = found
        needle = query.strip().casefold()
        matches = [entry for entry in self._models[maker.slug]
                   if not needle or needle in entry.name.casefold()]
        return matches[:limit]

    def materialize(self, model: Model) -> dict:
        """Return `{template, commands, counts}` for one archive catalogue device."""
        device, codeset, protocols = logitech_archive.transform_device(
            self.archive, model.relative_path)
        if codeset is None or not codeset.get("commands"):
            raise NoCodes(
                f"{model.manufacturer} {model.name} is listed without any codes",
                device_json.to_project_device({
                    "schema": device_json.PORTABLE_SCHEMA,
                    "manufacturer": device["manufacturer"],
                    "model": device["model"],
                    "names": [device["model"]],
                    "type": DEVICE_TYPES.get(device["device_type"], "HomeAppliance"),
                    "source": device["source"],
                    "commands": [],
                }, device_id=""))

        # The definitions this device's commands refer to. A protocol record carries a
        # reviewed `portable` definition, a `generic_portable` one generated from the
        # archive's own field layout, or both; a signal names whichever it uses. They are
        # collected here because the application installs no protocol library, so these
        # are the only description of the device's protocols that exists.
        definitions = {}
        for record in (protocols or {}).values():
            if not isinstance(record, dict):
                continue
            for key in ("portable", "generic_portable"):
                spec = record.get(key)
                if isinstance(spec, dict) and spec.get("id"):
                    definitions.setdefault(spec["id"], spec)

        commands = []
        report = []
        for command in codeset["commands"]:
            verdict = self._command_capability(command, protocols, definitions)
            report.append(verdict)
            if not verdict["supported"]:
                continue
            entry = {
                "name": command["name"],
                "label": command["name"],
                "signal": deepcopy(command["signal"]),
            }
            hard_key = _hard_key(command["name"], self.profile.hard_keys)
            if hard_key:
                entry["hard_key"] = hard_key
            commands.append(entry)
        # A device whose skips are called NextTrack or ChapterNext gets them on the
        # skip keys, as Logitech placed them.
        stand_ins = project_devices.free_key_assignments(
            {e["name"]: e.get("hard_key") for e in commands}, self.profile.hard_keys)
        for entry in commands:
            if entry["name"] in stand_ins:
                entry["hard_key"] = stand_ins[entry["name"]]
        if not commands:
            reasons = sorted({entry["reason"] for entry in report})
            from .problems import Problem, say
            raise Problem(say("lookup.none_sendable", model=f"{model.manufacturer} "
                              f"{model.name}", remote=self.profile.model),
                          details="; ".join(reasons))

        names = _Commands({entry["name"] for entry in commands})
        template = {
            "schema": device_json.PORTABLE_SCHEMA,
            "manufacturer": device["manufacturer"],
            "model": device["model"],
            "names": [device["model"]],
            "type": DEVICE_TYPES.get(device["device_type"], "HomeAppliance"),
            "source": device["source"],
            "commands": commands,
        }
        control = device.get("control") or {}
        # A published power block is authoritative even where its actions are too long to
        # express here: a device can carry a command named `PowerOn` and still only
        # toggle, so falling back to the name heuristic would invent discrete power.
        power = _archive_power(control.get("power"), names)
        if power is None:
            power = _power(names)
        if power:
            # How long the device needs after being powered before it will accept the
            # next command. The remote already models this as the power state's delay,
            # and an activity that jumps straight to an input switch without it arrives
            # while the set is still waking.
            delay = (control.get("timing") or {}).get("powerOnDelay")
            if isinstance(delay, int) and not isinstance(delay, bool) and delay > 0:
                power["delay_ms"] = delay
            template["power"] = power
        inputs = _archive_inputs(control.get("inputs"), names)
        if inputs is None:
            inputs = _inputs(names)
        if inputs:
            template["inputs"] = inputs
            # The inputs that are a smart TV's online apps - Netflix, nearly always - which
            # answer only once the TV has been on for `app_power_delay`, which every
            # remote waits for.
            online = {entry.get("name") for entry in
                      ((control.get("inputs") or {}).get("list") or [])
                      if isinstance(entry, dict) and entry.get("online")}
            listed = [label for label, _command in inputs if label in online]
            if listed:
                template["online_inputs"] = listed
        cycle = _archive_input_cycle(control.get("inputs"), names, control.get("timing"))
        if cycle:
            template["input_cycle"] = cycle
        declared = _archive_states(control.get("states"), names)
        if declared:
            template["control_states"] = declared
        timing = _archive_timing(control.get("timing"))
        if timing:
            template["timing"] = timing
        if all(str(number) in names for number in range(10)):
            template["numeric"] = _archive_numeric(control.get("channelTuning"), names)
        used = {entry["signal"].get("protocol") for entry in commands
                if isinstance(entry.get("signal"), dict)}
        carried = {key: value for key, value in definitions.items() if key in used}
        if carried:
            template["portable_protocol_definitions"] = carried

        supported = sum(1 for entry in report if entry["supported"])
        return {
            "template": template,
            "commands": report,
            "counts": {"source": len(report), "supported": supported,
                       "excluded": len(report) - supported},
            "catalogue_id": device["id"],
            "codeset": device["codeset"],
        }

    def _command_capability(self, command: dict, protocols: dict,
                            definitions: dict | None = None) -> dict:
        name = command.get("name", "?")
        signal = command.get("signal")
        base = {
            "name": name,
            "classification": command.get("classification", "unknown"),
            "supported": False,
            "strategy": "unavailable",
            "reason": command.get("reason", "no portable signal"),
        }
        if not isinstance(signal, dict):
            return base

        # A derived Pronto with a fixed toggle state is not a faithful replacement for
        # the source protocol. Reviewed semantic signals retain toggle state explicitly.
        wrapper = protocols.get(command.get("protocol")) or {}
        source_protocol = ((wrapper.get("source") or {}).get("record") or {})
        fields = source_protocol.get("keycodeFields") or {}
        has_toggle = any(isinstance(field, dict) and field.get("toggleBit") is not None
                         for field in fields.values())
        if signal.get("kind") == "waveform" and has_toggle:
            base["reason"] = "source protocol has sender toggle state"
            return base

        # Ask the profile's own backend whether it can lower this signal. Shared code must
        # not reach into one - it used to call `ir_compile`, `ssir` and `portable_code`
        # from `harmony_pk` directly, which pins the catalogue to a single remote and is
        # what `backends.capability` exists to replace.
        try:
            from . import ir_protocol
            library = dict(ir_protocol.catalog())
            library.update(definitions or {})
            verdict = backends.for_profile(self.profile).capability(
                signal, self.profile, library=library)
            base.update({
                "supported": bool(verdict.get("supported")),
                "strategy": verdict.get("strategy", "unavailable"),
                "reason": verdict.get("reason", "no reason given"),
            })
            if verdict.get("validation"):
                base["validation"] = verdict["validation"]
        except (KeyError, LookupError, ValueError) as exc:
            base["reason"] = str(exc)
        return base


def online_logitech_catalog(*, cache: Path | None = None,
                            remote_id: str | None = None) -> LogitechCatalog:
    """Open the live Logitech database and read only records the user selects."""
    cache_root = cache or paths.cache_dir() / "sources" / "harmony-ir-archive"
    archive = harmony_archive.ApiArchive(logitech_archive_url(), cache_root)
    return LogitechCatalog(archive, remote_id=remote_id)


def _hard_key(name: str, available: list[str]) -> str | None:
    direct = name if name in available else None
    # Command names that sit on a key under another name. Measured from Logitech's own
    # Harmony 900 configurations: `Clear` is on NumberPlus 51 times, `PageUp`/`PageDown`
    # on UpArrow/DownArrow. `SkipForward` and `SkipBack` are already the keys' names -
    # mapping them to `Skip` and `Replay`, which no configuration binds, left both
    # transport skips doing nothing.
    aliases = {
        "Mute": "VolumeMute",
        "OK": "Select",
        "Enter": "NumberEnter",
        "Clear": "NumberPlus",
        "PageUp": "UpArrow",
        "PageDown": "DownArrow",
        "ChannelPrev": "PrevChannel",
        "PreviousChannel": "PrevChannel",
    }
    candidate = direct or aliases.get(name)
    if candidate in available:
        return candidate
    if re.fullmatch(r"[0-9]", name):
        candidate = f"Number{name}"
        if candidate in available:
            return candidate
    return None


def _archive_numeric(tuning, names) -> bool | dict:
    """How a channel number must be dialled on this device.

    `fixedDigits` is on 57,940 devices - 2 digits on 41,339, 3 on 16,594 - and on those
    channel 7 must be sent as `07` or `007`, or the tuner sits waiting for a digit that
    never arrives. `finish` is on 28,996: send the digits, then `Enter`. Both map onto the
    number block the builder already writes.

    `greaterTen` and `greaterHundred` are the old `-/--` key: a prefix pressed *before*
    the digits. The firmware has somewhere to put one:
    `share/lua/5.1/ethanol/objects/Numeric.lua`, shipped as readable Lua inside the
    firmware image, reads `<GreaterTen>` and `<GreaterHundred>`
    elements of the `<Numeric>` block, each holding an `<Action>` list, and emits them in
    `generateActions`:

        Start actions, then zero-padding to `FixedDigits`, then GreaterTen for a
        two-digit number or GreaterHundred for three to six, then the digits, then Finish.

    Over six digits it refuses outright, so `fixed` is bounded here at six rather than the
    ten this once allowed.

    Returns True - meaning "an ordinary number pad" - when the archive says nothing.
    """
    if not isinstance(tuning, dict):
        return True
    out = {}
    digits = tuning.get("fixedDigits")
    if isinstance(digits, int) and not isinstance(digits, bool) and 0 < digits <= 6:
        out["fixed"] = digits
    finish = _one_command(tuning.get("finish"), names)
    if finish:
        out["finish"] = finish
    for source, target in (("start", "start"), ("greaterTen", "greater_ten"),
                           ("greaterHundred", "greater_hundred")):
        steps = _steps(tuning.get(source), names)
        if steps:
            out[target] = steps
    return out or True


def _archive_input_cycle(inputs, names, timing=None) -> dict:
    """Stepping actions for a device whose inputs cannot be selected directly: `next`,
    `previous`, and a menu's `start` and `finish`.

    The archive names 1,089,512 inputs across 209,010 devices, but only 680,091 of those
    name a command that selects them; the rest belong to devices that can only cycle.

    Their names are kept, in order, as the cycle's `values`. Stepping is position
    tracking: the remote's `State.lua` needs the list to know how many presses reach an
    input, and a state with neither values nor a range throws while the remote loads its
    configuration - which left a Harmony 900 with no Help, no Remote info and no RF
    settings. Every Logitech configuration writes them: `<Value>TV</Value><Value>Radio
    </Value>` beside the `NextAction`. `inputDelay` is the wait between steps.
    """
    if not isinstance(inputs, dict):
        return {}
    out = {}
    for key in ("next", "previous"):
        steps = _steps(inputs.get(key), names)
        if steps:
            out[key] = steps
    if out:
        # a menu's way in and out (`InputType` 4): a Soniq's Source before the steps and
        # OK after them, which the archive keeps as `StartActions` and `FinishActions`
        for key in ("start", "finish"):
            steps = _steps(inputs.get(key), names)
            if steps:
                out[key] = steps
        values = [entry.get("name") for entry in inputs.get("list") or []
                  if isinstance(entry, dict) and entry.get("name")]
        if values:
            out["values"] = values
        delay = (timing or {}).get("inputDelay")
        if isinstance(delay, int) and not isinstance(delay, bool) and delay > 0:
            out["delay_ms"] = delay
    return out


def _archive_states(states, names) -> list[dict]:
    """Logitech's declared device states, in a remote-neutral shape.

    15,689 devices declare these - 39,854 states, most often `InputType`, `TVInput`,
    `Screen` and `VideoInput`. They are what an `{"set": …, "to": …}` step refers to, and
    without them such a step names something the configuration never declares.

    The shape is taken from a ground-truth pair rather than guessed: `Panasonic
    TX-P42VT20E` publishes `AV2Input` in the archive *and* appears in a donor
    configuration Logitech itself flashed, and the correspondence there is exact -
    `values[].name` to the state's values, `start`/`finish` to bracketing actions,
    `next`/`previous` to relative actions, and `values[].select` to a discrete action per
    value. This carries the same fields under names that mean nothing to any one remote.

    A value with no route is still declared: knowing a state *has* a value matters even
    when Logitech gives no way to reach it directly, because a `{"to": …}` step elsewhere
    may name it.
    """
    if not isinstance(states, dict):
        return []
    out = []
    for state_id, body in sorted(states.items()):
        if not isinstance(state_id, str) or not isinstance(body, dict):
            continue
        values, select = [], {}
        for value in body.get("values") or []:
            if not isinstance(value, dict) or not isinstance(value.get("name"), str):
                continue
            values.append(value["name"])
            routes = value.get("select") or []
            # More than one route means genuinely different ways to reach the same value,
            # told apart by an undecoded `setType`. Take the first rather than merge them:
            # merging would silently pick one anyway, and pretend it had not.
            for route in routes:
                steps = _steps((route or {}).get("commands"), names)
                if steps:
                    # `setType` is documented upstream as an undecoded enum. Against the
                    # `Panasonic TX-P42VT20E` ground-truth pair it decodes exactly, 11 of
                    # 11 values with no exception: 1 is a plain set, 2 is a *change*. The
                    # firmware keeps them in separate containers, so the distinction is
                    # carried rather than flattened.
                    kind = (route or {}).get("setType")
                    select[value["name"]] = (
                        {"steps": steps, "set_type": kind}
                        if isinstance(kind, int) and not isinstance(kind, bool)
                        else {"steps": steps})
                    break
        if not values:
            continue
        entry = {"id": state_id, "values": values}
        if select:
            entry["select"] = select
        for source, target in (("start", "start"), ("finish", "finish"),
                               ("next", "next"), ("previous", "previous")):
            steps = _steps(body.get(source), names)
            if steps:
                entry[target] = steps
        delay = body.get("valueDelay")
        if isinstance(delay, int) and not isinstance(delay, bool) and delay > 0:
            entry["delay_ms"] = delay
        out.append(entry)
    return out


def _archive_timing(timing) -> dict:
    """Logitech's per-device pacing, in the fields this project models: the delay
    between keys, after an input switch, and before a smart TV's online apps answer.

    The archive publishes more timing fields than that. Only these have a meaning here,
    so only these are taken; inventing homes for the rest would be modelling by
    coincidence of name. The others stay on the catalogue device's ``control`` block for
    whoever needs them.

    `pressMinRepeats` is the fewest frames a press sends (`press_minimum`). Logitech's
    own 900 configurations send Sony 20-bit three times, as their devices' 3 says,
    though the protocol declares no minimum; a Sony receiver sent one frame - the
    protocol's own press - ignored it (a tester's STR-K750P, 2026-11). It raises a press
    that sends fewer, never lowers one.
    """
    if not isinstance(timing, dict):
        return {}
    out = {}
    # how long a switch of input needs before the next command, which every builder
    # waits; how long after power-on a smart TV's online apps take to answer, which
    # every builder waits for the first of them; and how long an activity waits after
    # the device before the next one, which a remote keeping it per device uses
    for source, target in (("interKeyDelay", "press_interkey"), ("inputDelay", "input_delay"),
                          ("connectedAppPowerOnDelay", "app_power_delay"),
                          ("interDeviceDelay", "inter_device_delay")):
        value = timing.get(source)
        if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
            out[target] = value
    minimum = timing.get("pressMinRepeats")
    if isinstance(minimum, int) and not isinstance(minimum, bool) and minimum > 1:
        out["press_minimum"] = minimum
    return out


class _Commands:
    """Resolve a control block's command reference to the code set's own spelling.

    Logitech's control data and its code sets disagree about capitalisation: the archive's
    worked example publishes an input selected by `InputAux` while the code set calls it
    `InputAUX`, and matching exactly drops that input silently. Across a 3,000-device
    sample, 14,906 references matched exactly, 255 differed only in case, and **no code
    set contained two commands differing only in case** - so folding is unambiguous. The
    ambiguity guard is kept anyway, because "no counterexample today" is not "never".

    A reference genuinely absent from the code set (3,917 in that sample) still resolves
    to None. Logitech's control data outlives the commands it names.
    """

    def __init__(self, names):
        self.names = set(names)
        folded = {}
        for name in self.names:
            folded.setdefault(name.casefold(), []).append(name)
        self.folded = {key: found[0] for key, found in folded.items()
                       if len(found) == 1}

    def __iter__(self):
        return iter(self.names)

    def __contains__(self, name) -> bool:
        return self.resolve(name) is not None

    def resolve(self, name) -> str | None:
        if not isinstance(name, str):
            return None
        if name in self.names:
            return name
        return self.folded.get(name.casefold())


def _one_command(action, names) -> str | None:
    """A single named command, or None if this action is anything more."""
    if isinstance(action, str):
        return names.resolve(action)
    if isinstance(action, list) and len(action) == 1 and isinstance(action[0], str):
        return names.resolve(action[0])
    return None


def _steps(actions, names: set[str]) -> list | None:
    """One archive action list as device-local steps, or None if it cannot be followed.

    The archive's vocabulary is five kinds of step; four of them have a meaning that does
    not depend on any remote, and those are translated to this project's own device-local
    form - no device ids, because the owning device supplies that:

        "Cmd"                            ->  "Cmd"
        {"command": X, "durationMs": N}  ->  {"command": X, "hold_ms": N}
        {"hold": X}                      ->  {"command": X, "hold_ms": None}
        {"delayMs": N}                   ->  {"delay_ms": N}
        {"set": S, "to": V}              ->  {"set": S, "to": V}

    Returns None rather than a partial list when a step names a command the code set does
    not have, or is a shape not listed above. A sequence with a step missing is not a
    shorter sequence - it selects the wrong input, or half-powers the device - so the
    caller must be able to tell "cannot follow this" from "nothing to do".
    """
    if not isinstance(actions, list):
        return None
    out = []
    for step in actions:
        if isinstance(step, str):
            resolved = names.resolve(step)
            if resolved is None:
                return None
            out.append(resolved)
        elif isinstance(step, dict) and "delayMs" in step:
            delay = step["delayMs"]
            if not isinstance(delay, int) or isinstance(delay, bool) or delay < 0:
                return None
            out.append({"delay_ms": delay})
        elif isinstance(step, dict) and ("command" in step or "hold" in step):
            command = names.resolve(step.get("command") or step.get("hold"))
            if command is None:
                return None
            duration = step.get("durationMs")
            if duration is not None and (not isinstance(duration, int)
                                         or isinstance(duration, bool) or duration < 0):
                return None
            out.append({"command": command, "hold_ms": duration})
        elif isinstance(step, dict) and "set" in step and "to" in step:
            state, value = step["set"], step["to"]
            if not isinstance(state, str) or not isinstance(value, str):
                return None
            out.append({"set": state, "to": value})
        else:
            return None
    return out


def _archive_power(power, names: set[str]) -> dict | None:
    """Logitech's own power control, for the shapes this project can express.

    Returns None only when the archive publishes nothing, so the caller can fall back to
    guessing from command names. **When the archive does publish a power block its
    `type` is authoritative, even where the actions themselves are not expressible here.**

    That distinction is the whole point. The archive's own documentation calls `type` the
    most important field it has after the codes: a device can carry a command named
    `PowerOn` and still be toggle-behaviour, and sending it to turn the set on turns it
    off half the time. Roughly one published power block in sixty is a multi-step sequence
    this model cannot hold; falling back to the name heuristic for those would read
    `PowerOn`/`PowerOff` out of the code set and declare discrete power on a device that
    only toggles. On a sample of 8,000 devices, 90 toggle devices sat in exactly that gap.

    So a block with no expressible action yields a mode and no commands - the caller
    learns "this device toggles, and I do not know how", which is true and safe, rather
    than a confident wrong answer.
    """
    if not isinstance(power, dict):
        return None
    out = {}
    mode = power.get("type")
    if isinstance(mode, str) and mode in ("discrete", "toggle", "none", "unknown"):
        out["mode"] = mode
    for key in ("on", "off", "toggle"):
        command = _one_command(power.get(key), names)
        if command:
            out[key] = command
    # A toggle device has no discrete on/off however the code set names its commands.
    if out.get("mode") == "toggle":
        out.pop("on", None)
        out.pop("off", None)
    return out


def _archive_inputs(inputs, names: set[str]) -> list[list[str]] | None:
    """Logitech's own input list, for the entries this project can express.

    Returns None when the archive publishes nothing, so the caller can fall back to the
    name heuristic; returns a (possibly empty) list when it does, because Logitech saying
    an appliance has no selectable inputs is information and the heuristic's guess is not.

    The heuristic reads every command starting "Input" as an input, which is wrong in
    both directions. `Magnavox RJ5540` is the archive's own worked example: it publishes
    two inputs, "VCR/AUX" and "TV", each selected by `InputNext`, a 500 ms wait, then
    `InputAux`/`InputTuner`. The heuristic invents a third input called "Next" out of the
    stepping command and claims all three are directly selectable.

    A multi-step entry keeps its whole sequence, as a list of device-local steps; a
    single-command one stays a bare command name so existing readers are unaffected. An
    entry is dropped only when it has no commands at all (Logitech publishes many that
    name an input without saying how to reach it) or names a command the code set lacks -
    never flattened to its first step, which would select whatever input is adjacent.
    """
    if not isinstance(inputs, dict):
        return None
    out = []
    for entry in inputs.get("list") or []:
        if not isinstance(entry, dict):
            continue
        label = entry.get("name")
        if not isinstance(label, str) or not label:
            continue
        steps = _steps(entry.get("commands"), names)
        if not steps:
            continue
        command = _one_command(entry.get("commands"), names)
        # The common case stays a bare command name, so every existing reader of
        # `inputs` keeps working unchanged; only a real sequence becomes a list.
        out.append([label, command] if command else [label, steps])
    return out


def _power(names: set[str]) -> dict:
    power = {}
    for command, field in (("PowerOn", "on"), ("PowerOff", "off"),
                           ("PowerToggle", "toggle")):
        if command in names:
            power[field] = command
    return power


def _inputs(names: set[str]) -> list[list[str]]:
    """A source that lists no inputs: each `Input...` command is one, named as the
    command is (`InputHdmi1`) - a name made up from it ("Hdmi 1") is one nobody chose,
    and matches Logitech's own name for the input in only about a quarter of cases."""
    return [[name, name] for name in sorted(names)
            if name.casefold().startswith("input")]
