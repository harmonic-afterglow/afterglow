"""Lazy online adapters for Flipper-IRDB and IRDB.

Both projects are public IR catalogues, but they expose different evidence. Flipper-IRDB
stores complete Flipper ``.ir`` remote files, including raw captures. IRDB stores compact
CSV rows in protocol/device/subdevice/function notation. This module indexes their live
branches without cloning them and materializes one selected record into Afterglow's
portable device schema. Unsupported protocols stay explicit in the capability report.
"""
from __future__ import annotations

import http.client
import csv
from dataclasses import dataclass
import io
import json
from pathlib import PurePosixPath
import re
from collections import Counter
from urllib.parse import quote
from urllib.request import Request, urlopen

from . import backends, device_json, ir_protocol, ir_signal, irp, irp_portable, \
    project_devices, remotes
from .corpus_provider import Manufacturer, _hard_key, _inputs, _power
from .flipper import parse_ir_text


FLIPPER_TREE_URL = (
    "https://api.github.com/repos/Lucaslhm/Flipper-IRDB/git/trees/main?recursive=1")
FLIPPER_RAW_URL = "https://raw.githubusercontent.com/Lucaslhm/Flipper-IRDB/main"
IRDB_INDEX_URL = "https://cdn.jsdelivr.net/gh/probonopd/irdb@master/codes/index"
IRDB_RAW_URL = "https://cdn.jsdelivr.net/gh/probonopd/irdb@master/codes"


@dataclass(frozen=True)
class PublicModel:
    manufacturer: str
    name: str                     # as the model list shows it
    relative_path: str
    device_type: str
    source_id: str
    model: str = ""               # the device's own model name, when the list adds to it

    @property
    def model_name(self) -> str:
        return self.model or self.name

    @property
    def global_device_id(self) -> str:
        return self.source_id


def _fetch_text(url: str) -> str:
    request = Request(url, headers={"User-Agent": "Afterglow public IR source/1"})
    try:
        with urlopen(request, timeout=60) as response:
            return response.read().decode("utf-8")
    except (OSError, UnicodeDecodeError, http.client.HTTPException) as exc:
        # IncompleteRead, a connection dropped mid-file, is an HTTPException (#28)
        from .problems import Problem, say
        raise Problem(say("lookup.offline"),
                      details=f"could not read online IR source {url}: {exc}") from exc


def _code_set(stem: str) -> str:
    """IRDB's file name, "116,15" or "7,-1", as a code set: its device number, and its
    subdevice where it has one (-1 is none)."""
    device, _comma, subdevice = stem.partition(",")
    return device if subdevice.strip() in ("", "-1") else f"{device},{subdevice}"


def _pretty(value: str) -> str:
    return re.sub(r"\s+", " ", value.replace("_", " ")).strip()


def _device_type(value: str) -> str:
    """A source's category as a 900/1100 type, by the same reading as Logitech's own
    (corpus_provider.DEVICE_TYPES): a set-top box is a set-top box, not a recorder."""
    normalized = re.sub(r"[^a-z0-9]", "", value.casefold())
    types = {
        "tv": "Television",
        "tvs": "Television",
        "television": "Television",
        "audioreceiver": "Receiver",
        "audioreceivers": "Receiver",
        "receiver": "Receiver",
        "receivers": "Receiver",
        "dvd": "DvdCd",
        "dvdplayer": "DvdCd",
        "bluray": "DvdCd",
        "blurayplayer": "DvdCd",
        "projector": "Projector",
        "projectors": "Projector",
        "settopbox": "SetTopBox",
        "settopboxes": "SetTopBox",
        "cablebox": "CableBox",
        "cableboxes": "CableBox",
        "satellite": "Satellite",
        "mediaplayer": "DvdCd",             # as Logitech wrote a Roku (corpus_provider)
        "mediaplayers": "DvdCd",
        "gameconsole": "GameConsole",
        "gameconsoles": "GameConsole",
        "airconditioner": "ClimateControl",
        "airconditioners": "ClimateControl",
        "acs": "ClimateControl",
        "fan": "HomeAppliance",
        "fans": "HomeAppliance",
    }
    return types.get(normalized, "HomeAppliance")


def _byte(text: str, index: int = 0) -> int:
    fields = str(text).split()
    if index >= len(fields):
        return 0
    return int(fields[index], 16)


RAW_GAP_US = 40_000


# Flipper's protocols the shipped definitions take, by their name without punctuation;
# every other one is rendered from its IRP definition (irp/source-names.json).
FLIPPER_NATIVE = {"nec", "nec1", "necext", "necextended", "samsung32", "jvc", "jvc16",
                  "sirc", "sony12", "sirc15", "sony15", "sirc20", "sony20", "rc5", "rc5x"}


def _flipper_signal(record: dict) -> tuple[dict | None, str]:
    kind = str(record.get("type", "")).casefold()
    if kind == "raw":
        try:
            frequency = int(record["frequency"])
            durations = [int(value) for value in str(record["data"]).split()]
            pulses = [value if index % 2 == 0 else -value
                      for index, value in enumerate(durations)]
            duty = float(record["duty_cycle"]) if record.get("duty_cycle") else None
            provenance = {"kind": "flipper-irdb"}
            if duty is not None:
                provenance["duty_cycle"] = duty
            # Flipper keeps a capture to its last mark: the silence after it, which says
            # where the code ends and when it may repeat, is not recorded. Without one a
            # Harmony One cannot send it at all; RAW_GAP_US is longer than any gap inside
            # the codes these captures hold.
            if pulses and pulses[-1] > 0:
                pulses.append(-RAW_GAP_US)
                provenance["gap_added_us"] = RAW_GAP_US
            return ir_signal.waveform(
                pulses, carrier_hz=frequency,
                provenance=provenance), "raw capture"
        except (KeyError, TypeError, ValueError) as exc:
            return None, f"invalid Flipper raw signal: {exc}"
    if kind != "parsed":
        return None, f"unsupported Flipper signal type {record.get('type')!r}"
    try:
        protocol = re.sub(r"[^a-z0-9]", "", str(record["protocol"]).casefold())
        address_low = _byte(record.get("address", ""), 0)
        address_high = _byte(record.get("address", ""), 1)
        command = _byte(record.get("command_bytes", record.get("command", "")), 0)
        provenance = {"kind": "flipper-irdb", "protocol": record["protocol"]}
        if protocol in {"nec", "nec1"}:
            if address_high:
                parameters = {
                    "address_low": address_low,
                    "address_high": address_high,
                    "command": command,
                }
                return ir_signal.protocol_signal(
                    "nec-ext", parameters, provenance=provenance), "parsed protocol"
            return ir_signal.protocol_signal(
                "nec1", {"address": address_low, "command": command},
                provenance=provenance), "parsed protocol"
        if protocol in {"necext", "necextended"}:
            # Flipper's NECext command is two bytes. Nearly always the second is 0 or
            # the first's complement, which nec-ext sends; otherwise (253 of 144,290 in
            # Flipper-IRDB) it is a 16-bit command, sent as written (NEC1-f16)
            second = _byte(record.get("command_bytes", record.get("command", "")), 1)
            if second not in (0, ~command & 0xFF):
                return _from_irp(irp.definitions()["nec1-f16"],
                                 {"D": address_low, "S": address_high, "F": command,
                                  "E": second}, provenance, str(record.get("name")))
            return ir_signal.protocol_signal(
                "nec-ext", {
                    "address_low": address_low,
                    "address_high": address_high,
                    "command": command,
                }, provenance=provenance), "parsed protocol"
        if protocol == "samsung32":
            return ir_signal.protocol_signal(
                "samsung32", {"address": address_low, "command": command},
                provenance=provenance), "parsed protocol"
        if protocol in {"jvc", "jvc16"}:
            return _jvc(address_low, command, provenance), "parsed protocol"
        if protocol in SONY:
            command = _byte(record.get("command_bytes", record.get("command", "")), 0)
            address = address_low | (address_high << 8)
            return _sony(protocol, address, command, provenance), "parsed protocol"
        if protocol in {"rc5", "rc5x"}:
            return _rc5(address_low, command, provenance), "parsed protocol"
        return _by_irp("flipper", record["protocol"], {
            "A": int.from_bytes(_bytes(record.get("address", "")), "little"),
            "C": int.from_bytes(_bytes(record.get("command", "")), "little")}, provenance)
    except (KeyError, TypeError, ValueError) as exc:
        return None, f"invalid Flipper parsed signal: {exc}"


def _bytes(text: str) -> bytes:
    """Flipper's "AF 00 00 00", as bytes."""
    return bytes(int(part, 16) for part in str(text).split())


def _by_irp(source: str, name: str, given: dict, provenance: dict) -> tuple[dict | None, str]:
    """A command in a protocol the shipped definitions do not cover, rendered from its
    IRP definition (irp.py) - every protocol IRDB and Flipper name has one, or a reason
    it cannot be sent in irp/source-names.json."""
    try:
        entry, values = irp.resolve(source, name, given)
    except irp.IrpError as exc:
        return None, f"{name!r} cannot be sent: {exc}"
    return _from_irp(entry, values, provenance, name)


def _from_irp(entry: dict, values: dict, provenance: dict,
              name: str) -> tuple[dict | None, str]:
    # As a protocol where its definition compiles (irp_portable), so a remote that sends
    # protocols - the 900 - keeps its toggle and what it sends on release; else as the
    # recording of it every remote can play.
    try:
        return irp_portable.protocol_signal(entry, values, provenance=provenance), \
            f"from its IRP ({entry['name']})"
    except ValueError:
        pass
    try:
        return irp.waveform_signal(entry, values, provenance=provenance), \
            f"rendered from its IRP ({entry['name']})"
    except irp.IrpError as exc:
        return None, f"{name!r} cannot be sent: {exc}"


def typed_protocols() -> list[dict]:
    """Every protocol a code can be typed in: its name, and each parameter as
    ``(name, low, high, has_default)``, from the shipped IRP definitions."""
    seen, out = set(), []
    for entry in irp.definitions().values():
        if entry["name"] in seen:
            continue
        seen.add(entry["name"])
        try:
            protocol = irp.parse(entry["irp"])
        except irp.IrpError:
            continue
        parameters = []
        for parameter, (low, high, default) in protocol.parameters.items():
            try:
                env = irp._Env(protocol, {})
                low, high = int(env.eval(low)), int(env.eval(high))
            except (irp.IrpError, TypeError, ValueError):
                continue
            parameters.append((parameter, low, high, default is not None))
        out.append({"name": entry["name"], "parameters": parameters})
    return sorted(out, key=lambda item: item["name"].casefold())


def typed_signal(protocol: str, values: dict) -> dict:
    """A command typed by hand: the protocol's IRP rendered with these values (a
    parameter left out takes its default). ValueError, saying why, when it cannot be."""
    entry = irp.definitions().get(protocol.casefold())
    if entry is None:
        raise ValueError(f"no protocol called {protocol!r}")
    from .problems import Problem, say
    try:
        irp.render(entry["irp"], values)            # names a missing or out-of-range value
    except irp.IrpError as exc:
        missing = getattr(exc, "missing", None)
        if missing:
            names = " and ".join([", ".join(missing[:-1]), missing[-1]]) \
                if len(missing) > 1 else missing[0]
            raise Problem(say("code.fill_in", names=names,
                              them="them" if len(missing) > 1 else "it"), str(exc)) from exc
        if getattr(exc, "out_of_range", None):
            name, value, low, high = exc.out_of_range
            raise Problem(say("code.out_of_range", name=name, value=value, low=low,
                              high=high), str(exc)) from exc
        raise Problem(say("code.cannot_send"), str(exc)) from exc
    signal, reason = _from_irp(entry, {k: int(v) for k, v in values.items()},
                               {"kind": "typed", "protocol": entry["name"]}, protocol)
    if signal is None:
        raise Problem(say("code.cannot_send"), reason)
    return signal


def flipper_file(text: str) -> list[dict]:
    """A Flipper ``.ir`` file's commands, as the online Flipper-IRDB's are read: each
    ``{"name", "signal", "reason"}``, the signal None (and the reason why) for one that
    cannot be sent, so a caller can say what it left out."""
    out = []
    for record in parse_ir_text(text):
        signal, reason = _flipper_signal(record)
        if signal is not None:
            signal = dict(signal, provenance={**(signal.get("provenance") or {}),
                                              "kind": "flipper-file"})
        out.append({"name": str(record.get("name") or "Unnamed").strip(),
                    "signal": signal, "reason": reason})
    return out


def _jvc(address: int, command: int, provenance: dict) -> dict:
    """JVC as the shipped definition takes it: one 16-bit code sent highest bit first,
    where the remote sends the address and then the command each lowest bit first - the
    order IRDB's and Flipper's numbers are in (IRP: D:8,F:8, lsb). Passed through as
    they were, every JVC device from either was sent with its bits reversed."""
    def reverse(byte: int) -> int:
        return int(f"{byte & 0xFF:08b}"[::-1], 2)
    return ir_signal.protocol_signal(
        "jvc16", {"code": (reverse(address) << 8) | reverse(command)},
        provenance=provenance)


def _mce(device: int, subdevice: int, function: int, provenance: dict) -> dict:
    """Microsoft's RC6 mode 6A (MCE, the Xbox 360's) as the shipped definition takes it:
    after the leader, which carries the OEM byte's first two bits (128: "10"), the rest
    of it (0) and the subdevice, the toggle, then the device's 7 bits and the function -
    each bit the other way up, as Logitech's Microsoft 30 Bit codes write them (its "0"
    is the biphase symbol IRP's MCE calls 1). The 900 sends that definition with its own
    RC6 element, toggle and all."""
    high = ~((0 << 8) | subdevice) & 0x3FFF          # the OEM byte's last 6 bits, S
    low = ~((device << 8) | function) & 0x7FFF
    return ir_signal.protocol_signal(
        "rc6-mce", {"code": (high << 16) | low}, provenance=provenance)


# Sony SIRC as Flipper and IRDB name it, and the width of each part: a 7-bit command,
# then the address - 5 bits, 8, or 5 and an 8-bit extension for the 20-bit form.
SONY = {"sirc": ("sony12", 5), "sony12": ("sony12", 5), "sirc15": ("sony15", 8),
        "sony15": ("sony15", 8), "sirc20": ("sony20", 13), "sony20": ("sony20", 13)}


def _sony(protocol: str, address: int, command: int, provenance: dict) -> dict:
    """A SIRC command as the shipped definition takes it: one code sent highest bit
    first, where the remote sends the command and then the address lowest bit first."""
    portable, width = SONY[protocol]
    if not 0 <= command < 0x80 or not 0 <= address < (1 << width):
        raise ValueError(f"SIRC command {command} or address {address} out of range")
    sent = [(command >> bit) & 1 for bit in range(7)] + \
        [(address >> bit) & 1 for bit in range(width)]
    code = 0
    for bit in sent:
        code = (code << 1) | bit
    return ir_signal.protocol_signal(portable, {"code": code}, provenance=provenance)


def _rc5(address: int, command: int, provenance: dict) -> dict:
    """An RC5 command as the shipped definition takes it: the field bit - set for the
    first 64 commands, clear for RC5X's next 64 - over the toggle's place, then 5
    address bits and 6 command bits. The toggle itself is the definition's to send."""
    if not 0 <= address < 32 or not 0 <= command < 128:
        raise ValueError(f"RC5 address {address} or command {command} out of range")
    code = ((0 if command >= 64 else 1) << 12) | (address << 6) | (command & 0x3F)
    return ir_signal.protocol_signal("rc5-13", {"code": code}, provenance=provenance)


# IRDB's protocols the shipped definitions take, by their name without punctuation.
NATIVE_IRDB = {"nec1", "nec2", "necx2", "samsung32", "jvc", "jvc16", "sony12", "sony15",
               "sony20", "rc5", "mce", "rc66632"}


def _irdb_signal(row: dict) -> tuple[dict | None, str]:
    if not (row.get("protocol") or "").strip():
        return None, "the row names no protocol"
    try:
        # IRDB's own spelling of a protocol these definitions name otherwise: its most
        # common, plain "NEC", is NEC1 (irp/source-names.json)
        alias = irp.source_names()["irdb"].get(row["protocol"].strip().casefold()) or {}
        named = alias["protocol"] if alias.get("protocol") and not alias.get("set") \
            else row["protocol"]
        protocol = re.sub(r"[^a-z0-9]", "", named.casefold())
        device = int(row["device"])
        subdevice = int(row["subdevice"])
        function = int(row["function"])
        provenance = {"kind": "irdb", "protocol": row["protocol"]}
        # the shipped definitions take a one-byte command; the IRP ones say their own range
        native = protocol in NATIVE_IRDB and 0 <= function <= 0xFF
        if not native:
            return _by_irp("irdb", row["protocol"], {
                "D": device, "S": subdevice if subdevice >= 0 else None, "F": function},
                provenance)
        if protocol == "nec1":
            if subdevice < 0:
                return ir_signal.protocol_signal(
                    "nec1", {"address": device, "command": function},
                    provenance=provenance), "protocol tuple"
            return ir_signal.protocol_signal(
                "nec-ext", {
                    "address_low": device,
                    "address_high": subdevice,
                    "command": function,
                }, provenance=provenance), "protocol tuple"
        if protocol == "nec2":
            name = "nec2" if subdevice < 0 else "nec2-ext"
            parameters = ({"address": device, "command": function}
                          if subdevice < 0 else {
                              "address_low": device,
                              "address_high": subdevice,
                              "command": function,
                          })
            return ir_signal.protocol_signal(
                name, parameters, provenance=provenance), "protocol tuple"
        if protocol == "necx2" and device == subdevice:
            return ir_signal.protocol_signal(
                "samsung32", {"address": device, "command": function},
                provenance=provenance), "Samsung-style NECx2 tuple"
        if protocol == "samsung32":
            return ir_signal.protocol_signal(
                "samsung32", {"address": device, "command": function},
                provenance=provenance), "protocol tuple"
        if protocol in {"jvc", "jvc16"} and subdevice < 0:
            return _jvc(device, function, provenance), "protocol tuple"
        if protocol in {"sony12", "sony15"} and subdevice < 0:
            return _sony(protocol, device, function, provenance), "protocol tuple"
        if protocol == "sony20" and subdevice >= 0:
            return _sony(protocol, device | (subdevice << 5), function,
                         provenance), "protocol tuple"
        if protocol == "rc5" and subdevice < 0:
            return _rc5(device, function, provenance), "protocol tuple"
        if protocol in {"mce", "rc66632"} and 0 <= device < 0x80 and 0 <= subdevice <= 0xFF:
            return _mce(device, subdevice, function, provenance), "protocol tuple"
        return _by_irp("irdb", row["protocol"], {
            "D": device, "S": subdevice if subdevice >= 0 else None, "F": function},
            provenance)
    except (KeyError, TypeError, ValueError, OverflowError) as exc:
        return None, f"invalid IRDB row: {exc}"


def protocol_handling(source: str, name: str) -> str | None:
    """How a protocol a source names reaches the remote: "native" (read into a shipped
    definition), "irp:<definition>" (rendered from its IRP), "refused:<why>", or None
    when nothing handles it - which tests/test_ir_source_coverage.py does not allow for
    any name IRDB, Flipper or the Logitech archive use."""
    spelled = name.strip()
    alias = irp.source_names().get(source, {}).get(spelled.casefold())
    if alias and alias.get("refused"):
        return f"refused:{alias['refused']}"
    if source == "irdb":
        named = alias["protocol"] if alias and alias.get("protocol") and not alias.get("set") \
            else spelled
        if re.sub(r"[^a-z0-9]", "", named.casefold()) in NATIVE_IRDB:
            return "native"
    elif source == "flipper":
        if re.sub(r"[^a-z0-9]", "", spelled.casefold()) in FLIPPER_NATIVE:
            return "native"
    else:
        raise ValueError(f"unknown source {source!r}")
    if alias and alias.get("irp"):
        return f"irp:{alias.get('name') or spelled}"
    target = alias.get("protocol") if alias else spelled
    entry = irp.definitions().get((target or "").casefold())
    return f"irp:{entry['name']}" if entry else None


class _PublicCatalog:
    source_kind = "public-ir"

    def __init__(self, *, fetch=None, remote_id: str | None = None):
        self.fetch = fetch or _fetch_text
        self.profile = remotes.get(remote_id) if remote_id else remotes.default()
        self._models: list[PublicModel] | None = None

    def _load_models(self) -> list[PublicModel]:
        raise NotImplementedError

    def _commands(self, model: PublicModel) -> list[dict]:
        raise NotImplementedError

    def _all_models(self) -> list[PublicModel]:
        if self._models is None:
            self._models = self._load_models()
        return self._models

    def manufacturers(self, query: str = "", *, limit: int = 200) -> list[Manufacturer]:
        counts = {}
        for model in self._all_models():
            counts[model.manufacturer] = counts.get(model.manufacturer, 0) + 1
        needle = query.strip().casefold()
        entries = [Manufacturer(name, name, count) for name, count in sorted(counts.items())
                   if not needle or needle in name.casefold()]
        return entries[:limit]

    def manufacturer(self, name: str) -> Manufacturer:
        wanted = name.strip().casefold()
        try:
            return next(entry for entry in self.manufacturers(limit=100_000)
                        if entry.name.casefold() == wanted)
        except StopIteration:
            from .problems import NotFound, say
            raise NotFound(say("lookup.no_maker", maker=name)) from None

    def models(self, manufacturer: str, query: str = "", *, limit: int = 300):
        maker = self.manufacturer(manufacturer)
        needle = query.strip().casefold()
        matches = [model for model in self._all_models()
                   if model.manufacturer == maker.name
                   and (not needle or needle in model.name.casefold())]
        return matches[:limit]

    def materialize(self, model: PublicModel) -> dict:
        report = []
        commands = []
        used = set()
        for source_command in self._commands(model):
            label = source_command["name"].strip() or "Unnamed"
            name = label
            suffix = 2
            while name in used:
                name = f"{label} {suffix}"
                suffix += 1
            used.add(name)
            signal = source_command.get("signal")
            carried = irp_portable.definitions_for([signal])
            verdict = self._capability(
                name, signal, source_command.get("classification", "source"),
                source_command.get("reason", "no portable signal"), carried)
            report.append(verdict)
            if not verdict["supported"]:
                continue
            entry = {"name": name, "label": label, "signal": signal}
            hard_key = _hard_key(name, self.profile.hard_keys)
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
        names = {entry["name"] for entry in commands}
        template = {
            "schema": device_json.PORTABLE_SCHEMA,
            "manufacturer": model.manufacturer,
            "model": model.model_name,
            "names": [model.model_name],
            "type": model.device_type,
            "source": {
                "kind": self.source_kind,
                "path": model.relative_path,
                "id": model.source_id,
            },
            "commands": commands,
        }
        power = _power(names)
        if power:
            template["power"] = power
        inputs = _inputs(names)
        if inputs:
            template["inputs"] = inputs
        if all(str(number) in names for number in range(10)):
            template["numeric"] = True
        carried = irp_portable.definitions_for(entry["signal"] for entry in commands)
        if carried:
            template["portable_protocol_definitions"] = carried
        supported = sum(entry["supported"] for entry in report)
        return {
            "template": template,
            "commands": report,
            "counts": {
                "source": len(report),
                "supported": supported,
                "excluded": len(report) - supported,
            },
            "catalogue_id": model.source_id,
        }

    def _capability(self, name: str, signal: dict | None,
                    classification: str, reason: str, carried: dict | None = None) -> dict:
        base = {
            "name": name,
            "classification": classification,
            "supported": False,
            "strategy": "unavailable",
            "reason": reason,
        }
        if not isinstance(signal, dict):
            return base
        library = None
        if carried:
            library = {**ir_protocol.catalog(), **carried}
        try:
            base.update(backends.for_profile(self.profile).capability(
                signal, self.profile, **({"library": library} if library else {})))
        except (KeyError, LookupError, ValueError) as exc:
            base["reason"] = str(exc)
        return base


class FlipperIrdbCatalog(_PublicCatalog):
    source_kind = "flipper-irdb"

    def _load_models(self) -> list[PublicModel]:
        try:
            tree = json.loads(self.fetch(FLIPPER_TREE_URL))
        except json.JSONDecodeError as exc:
            raise ValueError(f"Flipper-IRDB returned an invalid index: {exc}") from exc
        models = []
        for entry in tree.get("tree", []):
            path = entry.get("path", "")
            parts = PurePosixPath(path).parts
            if entry.get("type") != "blob" or not path.endswith(".ir") or len(parts) < 3:
                continue
            manufacturer = _pretty(parts[1])
            stem = _pretty(PurePosixPath(parts[-1]).stem)
            series = " / ".join(_pretty(part) for part in parts[2:-1])
            model_name = f"{series} / {stem}" if series else stem
            models.append(PublicModel(
                manufacturer, model_name, path, _device_type(parts[0]), path))
        return models

    def _commands(self, model: PublicModel) -> list[dict]:
        encoded = "/".join(quote(part, safe="")
                           for part in PurePosixPath(model.relative_path).parts)
        records = parse_ir_text(self.fetch(f"{FLIPPER_RAW_URL}/{encoded}"))
        commands = []
        for record in records:
            signal, reason = _flipper_signal(record)
            commands.append({
                "name": str(record.get("name", "Unnamed")),
                "signal": signal,
                "classification": "Flipper parsed" if record.get("type") == "parsed"
                                  else "Flipper raw",
                "reason": reason,
            })
        return commands


class IrdbCatalog(_PublicCatalog):
    source_kind = "irdb"

    def _load_models(self) -> list[PublicModel]:
        found = []
        for line in self.fetch(IRDB_INDEX_URL).splitlines():
            path = line.strip()
            parts = PurePosixPath(path).parts
            if not path.endswith(".csv") or len(parts) < 3:
                continue
            manufacturer = _pretty(parts[0])
            # IRDB names a model it has no number for "Unknown_<what it is>"
            model = " / ".join(re.sub(r"^Unknown ", "", _pretty(part)) or _pretty(part)
                               for part in parts[1:-1])
            found.append((manufacturer, model, path, _device_type(parts[1]),
                          _code_set(PurePosixPath(parts[-1]).stem)))
        # A model is listed by its name; one with more than one code set - a file per
        # device and subdevice number, "116,15.csv" - by its name and which set it is.
        sets = Counter((manufacturer, model) for manufacturer, model, *_rest in found)
        return [PublicModel(manufacturer,
                            f"{model} - code set {code_set}"
                            if sets[(manufacturer, model)] > 1 else model,
                            path, device_type, path, model)
                for manufacturer, model, path, device_type, code_set in found]

    def _commands(self, model: PublicModel) -> list[dict]:
        encoded = "/".join(quote(part, safe="")
                           for part in PurePosixPath(model.relative_path).parts)
        text = self.fetch(f"{IRDB_RAW_URL}/{encoded}")
        commands = []
        for row in csv.DictReader(io.StringIO(text)):
            signal, reason = _irdb_signal(row)
            commands.append({
                "name": _pretty(row.get("functionname", "Unnamed")),
                "signal": signal,
                "classification": "IRDB protocol tuple",
                "reason": reason,
            })
        return commands
