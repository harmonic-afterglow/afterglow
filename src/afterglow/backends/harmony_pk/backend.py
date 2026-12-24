"""Harmony PK implementation of the portable backend contract.

Only this module is selected by the application.  It accepts portable project devices,
lowers their signals into transient Harmony ``Code``/``SsIr``/``IrProto`` inputs, and
hands those to the arch-15 tree builder.  Native fields never travel back into the
project.  The legacy migration entry point is intentionally here as well: interpreting a
``harmony-ir-device/1`` file requires knowledge of Harmony block ids and command framing.
"""
from __future__ import annotations

from copy import deepcopy
import hashlib
import io
import json
import logging
from pathlib import Path
import re
import struct
import xml.etree.ElementTree as ET
import zipfile
import zlib

from ...i18n import tr
from ... import cancel, ir_protocol, ir_signal, press_minimum, project_devices
from . import BACKEND_NAMES, NAME
from . import ir_compile, protocol_json, ssir
from .mappings import protocol as protocol_mapping

# A page of buttons is laid out by each button's <Position>; a place no button takes is
# drawn empty, on a device's page and an activity's alike (the 900's ButtonImporter.as,
# the 1100's ScrollingComboButtonBox.as).
SCREEN_GAPS = True




# The build counts what its format holds as it lays it out (limits.count), and refuses a
# project over any of it there; limits() runs it for the counts alone.
LIMITS_IN_BUILD = True


def limits(project, profile) -> list:
    """The project's recordings, protocols and (1100) sequence tables against what the
    files can number (limits.Limit rows), from a scratch build."""
    from .. import counted_by_building
    return counted_by_building(profile, project)

def rf_link():
    """This family's RF blaster pairing over the remote's event channel.

    Shared code reaches it through `backends.rf_link(profile)`, which asks only when the
    profile offers RF blasters at all.
    """
    from . import rf_pairing
    return rf_pairing

def _native_evidence(signal: dict) -> dict:
    native = signal.get("native") or {}
    for name in BACKEND_NAMES:
        if native.get(name):
            return native[name]
    return {}


def _hex_bytes(code: str) -> bytes:
    text = str(code).strip()
    if text.lower().startswith("0x"):
        text = text[2:]
    if len(text) % 2:
        raise ValueError(f"Harmony PK command has an odd number of hex digits: {code!r}")
    try:
        return bytes.fromhex(text)
    except ValueError as exc:
        raise ValueError(f"invalid Harmony PK command code {code!r}") from exc


def _bitrev(value: int) -> int:
    return int(f"{value:08b}"[::-1], 2)


# Families whose Code carries one value, framed by `builder.codes`: the decode reads it
# back and keeps it only if framing it again gives the very same Code.
_ONE_VALUE_CODECS = {"sony12": (12, "00F40103000100"), "sony15": (15, "00F40103000100"),
                     "sony20": (20, "00F40103000100"), "jvc16": (16, "00F40100020001"),
                     "rc5-13": (13, "00F40100000100")}


def _decodable(block_id: str) -> bool:
    """Whether a semantic decode of this block could still be resolved after import."""
    from ... import ir_protocol
    from . import mappings, native_registry

    installed = set(ir_protocol.catalog(ir_protocol.LIBRARY))
    if any(spec.get("block_id") == block_id and protocol_id in installed
           for protocol_id, spec in mappings.PROTOCOLS.items()):
        return True
    codec = native_registry.code_codecs().get(block_id)
    if codec in _ONE_VALUE_CODECS and codec in installed:
        return True
    # any other block this backend generates for a mapped protocol (nec2, nec2-ext)
    return any(protocol_id in installed
               for protocol_id in native_registry.block_protocols().get(block_id, ()))


def _decode_one_value(block_id: str, raw: bytes, code: str, name: str) -> dict | None:
    """A Sony, JVC or RC5 Code read back as its library protocol's one value.

    The 900 import recognised these programs as Afterglow's own and then had no reading
    for their Codes, so every Sony command stayed a 900-only Code: a tester's Sony TV
    stopped a Harmony 650 build at its first command. Only an exact round trip counts -
    a Code Logitech framed differently (a Sony 15 sent once per press) is left to
    `native_program` and `native_portable.promote`, which keep it as it was framed.
    """
    from . import native_registry
    from .builder import codes

    codec = native_registry.code_codecs().get(block_id)
    if codec not in _ONE_VALUE_CODECS:
        return None
    bits, framing = _ONE_VALUE_CODECS[codec]
    octets = (bits + 7) // 8
    if len(raw) < 8 + octets or raw[1:8] != bytes.fromhex(framing):
        return None
    payload = int.from_bytes(raw[8:8 + octets], "big")
    value = (payload >> 3 if codec == "rc5-13"
             else payload >> (octets * 8 - bits) if codec.startswith("sony")
             else payload)
    try:
        again = codes.encode_parameters(codec, {"code": value}, raw[0])
    except ValueError:
        return None
    if _hex_bytes(again) != raw:
        return None
    return ir_signal.protocol_signal(
        codec, {"code": value}, name=name,
        provenance={"kind": "decoded-native", "backend": NAME})


_SONY = ("sony12", "sony15", "sony20")


def sony_from_structural(signal: dict, definitions: dict) -> dict | None:
    """A code read structurally whose frame is a Sony one, as that Sony protocol.

    A Sony 15 Code Logitech framed once per press (a Sony TV's ".", which its 650
    database names NumberPlus) was kept as it was framed, and a favourite channel's
    "9.1" sent the dot as one frame: a Sony set takes a code only repeated, so the "."
    did nothing, though its key - repeating while held - worked. Logitech's own build
    of the same command sends the frame four times. Kept only where one frame of the
    Sony protocol, for the code the press carries, is exactly the frame read.

    Declines, as `_decode_protocol_code` does, a Sony protocol that neither the installed
    library nor the device's own definitions hold: a project opened on a computer with
    no protocols installed (a shared bundle) runs this again, and rendering the Sony
    candidate against the empty library stopped the open with "no IR protocol
    definitions are installed, so 'sony12' cannot be resolved".
    """
    from ... import ir_protocol
    if signal.get("kind") != "protocol" or signal.get("parameters"):
        return None
    definition = definitions.get(signal.get("protocol"))
    sequence = signal.get("transmission") or {}
    press = sequence.get("press") or []
    if definition is None or not press or sequence.get("release"):
        return None
    payloads = {tuple(sorted((item.get("arguments") or {}).items())) for item in
                press + (sequence.get("hold") or [])}
    if len(payloads) != 1:
        return None
    (arguments,) = payloads
    if len(arguments) != 1 or not isinstance(arguments[0][1], int):
        return None
    library = {**ir_protocol.catalog(), **definitions, signal["protocol"]: definition}
    try:
        read, _ = ir_protocol.render_transmission(
            {**signal, "transmission": {"press": press[:1], "hold": [], "release": []}},
            phase="press", library=library)
    except (LookupError, ValueError):
        return None
    for codec in _SONY:
        if codec not in library:
            continue
        candidate = ir_signal.protocol_signal(
            codec, {"code": arguments[0][1]}, name=signal.get("name"),
            provenance={"kind": "decoded-native", "backend": NAME})
        try:
            frame, _ = ir_protocol.render_transmission(candidate, phase="hold",
                                                       library=library)
        except (LookupError, ValueError):
            continue
        if read and frame and read["pulses_us"] == frame["pulses_us"] \
                and read.get("carrier_hz") == frame.get("carrier_hz"):
            return candidate
    return None


def sony_codes_repeated(device: dict) -> int:
    """`sony_from_structural` over a device's commands, in place; how many changed. A
    definition no command uses any more is dropped."""
    definitions = device.get("portable_protocol_definitions") or {}
    signals = device.get("signals") or {}
    changed = 0
    for name, signal in list(signals.items()):
        sony = sony_from_structural(signal, definitions)
        if sony is not None:
            signals[name] = sony
            changed += 1
    if changed:
        used = {signal.get("protocol") for signal in signals.values()}
        for protocol_id in [key for key in definitions if key not in used]:
            del definitions[protocol_id]
        if not definitions:
            device.pop("portable_protocol_definitions", None)
    return changed


def native_program(native: dict) -> dict | None:
    """The protocol program a native Code runs: the one it carries, else Afterglow's own
    of that block id.

    An import keeps a Code's program beside it only for a block it had to reconstruct; a
    block that is byte for byte one Afterglow generates (Sony 12, 15 and 20, JVC, RC5,
    NEC) was recognised as that and not kept, so the Code alone reached the project. The
    generated program is the same one, proved in the carrier VM (`native_registry`).
    """
    definition = native.get("protocol_definition")
    if definition:
        return definition
    block_id = native.get("protocol_block_id")
    if not block_id:
        return None
    from . import native_registry
    return native_registry.catalog().get(block_id)


def _decode_protocol_code(block_id: str | None, code: str, *, name: str = "",
                          codec: str | None = None) -> dict | None:
    """Translate the native families we understand back into semantic parameters.

    Declines when the protocol it would name is not installed. This decoder produces a
    signal referring to a library protocol *by id*, which is only useful if something can
    resolve that id later. With no protocol library present it produced devices citing
    `nec1` and `rc6-mce` that carried no definition of either - a project that imported
    cleanly and could not be built, or moved to another remote.

    Declining is not a loss. The block is then reconstructed from the configuration's own
    IrProto by `extract_definition` and `promote`, which is self-contained by
    construction. What is given up is the *semantic* reading - `address` and `command`
    instead of an opaque payload - and that reading was only ever available because a
    definition of the family happened to be installed.
    """
    if block_id and not _decodable(block_id):
        return None
    raw = _hex_bytes(code)
    if block_id == "a7b8a0e6c639" and len(raw) >= 11:
        data = [_bitrev(value) for value in raw[7:11]]
        if data[3] != (data[2] ^ 0xFF):
            return None
        if codec == "necext" or data[1] != (data[0] ^ 0xFF):
            return ir_signal.protocol_signal(
                "nec-ext",
                {"address_low": data[0], "address_high": data[1], "command": data[2]},
                name=name,
                provenance={"kind": "decoded-native", "backend": NAME},
            )
        return ir_signal.protocol_signal(
            "nec1", {"address": data[0], "command": data[2]}, name=name,
            provenance={"kind": "decoded-native", "backend": NAME})
    if block_id == "e8f716b9ee19" and len(raw) >= 11:
        data = [_bitrev(value) for value in raw[7:11]]
        if data[1] != data[0] or data[3] != (data[2] ^ 0xFF):
            return None
        return ir_signal.protocol_signal(
            "samsung32", {"address": data[0], "command": data[2]}, name=name,
            provenance={"kind": "decoded-native", "backend": NAME})
    if block_id == "6bd42e0eea79" and len(raw) >= 13:
        if raw[1:8] != bytes.fromhex("00F40100000100"):
            return None
        value = int.from_bytes(raw[8:12], "big")
        if value & 0b11:
            return None
        return ir_signal.protocol_signal(
            "rc6-mce", {"code": value >> 2}, name=name,
            provenance={"kind": "decoded-native", "backend": NAME})
    if block_id:
        return (_decode_one_value(block_id, raw, code, name)
                or _decode_mapped(block_id, raw, name))
    return None


def _codec_parameters(codec: str, raw: bytes) -> dict | None:
    """The parameters a Code of ``codec`` carries, read where `builder.codes` writes
    them; None where the Code is too short to hold them. Whether they are right is
    settled by framing them again (`_decode_mapped`)."""
    if codec in ("nec", "necext", "samsung") and len(raw) >= 11:
        data = [_bitrev(value) for value in raw[7:11]]
        if codec == "necext":
            return {"address_low": data[0], "address_high": data[1], "command": data[2]}
        return {"address": data[0], "command": data[2]}
    if codec == "rc6-mce" and len(raw) >= 12:
        return {"code": int.from_bytes(raw[8:12], "big") >> 2}
    if codec in _ONE_VALUE_CODECS:
        bits, _framing = _ONE_VALUE_CODECS[codec]
        octets = (bits + 7) // 8
        if len(raw) < 8 + octets:
            return None
        payload = int.from_bytes(raw[8:8 + octets], "big")
        return {"code": payload >> 3 if codec == "rc5-13"
                else payload >> (octets * 8 - bits) if codec.startswith("sony")
                else payload}
    return None


def _decode_mapped(block_id: str, raw: bytes, name: str) -> dict | None:
    """A Code on a block this backend generates, read back as the library protocol whose
    own codec frames the same parameters into the very same bytes. The builder's NEC2
    and NEC2-extended block (a data copy in its repeat) had no reading: a 900 build of a
    nec2 device came back as a structural code with no parameters, and was rebuilt as
    another block. Protocols are tried in `mappings.PROTOCOLS` order - the plain one
    before its extended twin - and only an exact match is kept."""
    from ... import ir_protocol
    from . import mappings, native_registry
    from .builder import codes

    installed = set(ir_protocol.catalog(ir_protocol.LIBRARY))
    for protocol_id in native_registry.block_protocols().get(block_id, ()):
        if protocol_id not in installed:
            continue
        mapping = mappings.PROTOCOLS[protocol_id]
        parameters = _codec_parameters(mapping["code_codec"], raw)
        if parameters is None:
            continue
        try:
            again = codes.encode_parameters(
                mapping["code_codec"], parameters, raw[0],
                repeat_data_copy=mapping.get("repeat_data_copy", False))
        except (KeyError, ValueError):
            continue
        if _hex_bytes(again) == raw:
            return ir_signal.protocol_signal(
                protocol_id, parameters, name=name,
                provenance={"kind": "decoded-native", "backend": NAME})
    return None


def _block_id(reference, library: Path | None) -> str | None:
    """Resolve a device record's protocol reference to a block id.

    **Afterglow ships no native protocol files** - `library/protocols/` is the
    only protocol data in the package, and a native block is a build intermediary that
    `ir_emit` generates from a portable definition, assembles into `IrProto.bin` inside
    the temporary build tree, and discards. A ratchet in `tests/test_ir_emit.py` keeps it
    that way.

    ``library`` here is **not** that shipped directory. It is a user-supplied root: a
    private device library, or an external Afterglow database (an HTTPS Git repository of
    dumped devices). Such a root may legitimately carry `protocols/<name>.json` - a native
    block someone dumped off their own remote for a device the portable grammar cannot
    yet describe. That is evidence they own, not a catalogue we distribute, and reading it
    is what lets a dumped device build at all.

    Removing this lookup on the assumption it was dead broke exactly that feature; the
    external-database test caught it.

    The alias table for the 21 filenames the removed native catalogue used is **gone**.
    It existed so records naming `nec-38-0-khz.json` still resolved, and it only ever
    covered 4 of the 21 - the other 17 failed anyway. With the generic compiler
    reproducing 99.96% of the archive there is nothing left for it to rescue, and a
    partial rescue that silently succeeds for four names and fails for seventeen is worse
    than an honest refusal.
    """
    if reference is None or isinstance(reference, int):
        return {0: "a7b8a0e6c639", 1: "e8f716b9ee19"}.get(reference)
    text = str(reference)
    if len(text) == 12 and all(char in "0123456789abcdef" for char in text.lower()):
        return text
    if library is None:
        return None
    path = Path(library) / "protocols" / text
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text()).get("id")
    except (OSError, json.JSONDecodeError):
        return None


def _protocol_definition(reference, block_id: str | None,
                         library: Path | None) -> dict | None:
    """A native block carried by a user-supplied library or external database.

    Same distinction as `_block_id`: never our own package data, always somebody's dumped
    evidence travelling with their device record.
    """
    if not block_id or library is None:
        return None
    folder = Path(library) / "protocols"
    direct = folder / str(reference)
    candidates = [direct] if direct.is_file() else list(folder.glob("*.json"))
    for path in candidates:
        try:
            definition = json.loads(path.read_text())
        except (OSError, json.JSONDecodeError):
            continue
        if definition.get("id") == block_id:
            return definition
    return None


def _capture(reference: str, library: Path | None) -> dict | None:
    if not reference or library is None:
        return None
    name = Path(reference)
    if name.name != str(reference):
        raise ValueError(f"capture reference must be a filename, got {reference!r}")
    path = Path(library) / "captures" / name
    return ssir.normalise_signal(json.loads(path.read_text())) if path.is_file() else None


def _common_device(source: dict, device_id: str) -> dict:
    """Presentation/behaviour fields shared by old library and project records."""
    out = {
        "schema": project_devices.SCHEMA,
        "id": str(device_id or source.get("id") or ""),
        "label": source.get("label") or (source.get("names") or [""])[0]
                 or source.get("model") or "Unnamed Device",
        "type": source.get("type", "Misc"),
        "mfr": source.get("mfr", source.get("manufacturer", "")),
        "model": source.get("model", ""),
        "commands": [],
        "signals": {},
    }
    # Preserve behaviour fields this version does not know yet. Native transport and
    # database bookkeeping are the only things intentionally removed; using an allowlist
    # here made every future portable field disappear during migration.
    excluded = {
        "_database_root", "_source_file", "_template_name", "codec", "commands", "encoding",
        "fingerprint", "id", "label", "manufacturer", "mfr", "model", "names",
        "necext_addr", "notes", "power", "protocol", "protocol_definitions",
        "raw_codes", "raw_ir",
        "remote_models", "schema", "signals", "source", "timing",
    }
    for key, value in source.items():
        if key not in excluded:
            out[key] = deepcopy(value)
    power = source.get("power") or {}
    if power.get("mode") == "always_on":
        out["always_on"] = True
    for field, target in (("on", "power_on_cmd"), ("off", "power_off_cmd"),
                          ("toggle", "power_cmd")):
        if power.get(field):
            out[target] = power[field]
    if power.get("delay_ms") is not None:
        out["power_delay"] = power["delay_ms"]
    timing = source.get("timing") or {}
    for key in ("press_presilence", "press_interkey", "hold_presilence", "hold_interkey"):
        if timing.get(key) is not None:
            out[key] = timing[key]
    return out


# Pre-portable device records this backend authored, and therefore knows how to read.
# Declaring it here rather than letting shared code name this backend is what keeps
# `backends/harmony_pk/` deletable; see `afterglow.backends.for_legacy_device`.
LEGACY_DEVICE_SCHEMAS = ("harmony-ir-device/1",)


def claims_legacy(spec: dict) -> bool:
    """True when this backend recognises a pre-portable device record.

    Records predating the schema field are Harmony PK library devices: that is the only
    format this project ever wrote before `afterglow-device/2`. A second backend must
    claim its own schemas explicitly rather than relying on that history.
    """
    schema = spec.get("schema")
    return schema in LEGACY_DEVICE_SCHEMAS or schema is None


# The User id every Afterglow build of a 900 or 1100 keeps from its scaffold. Logitech's
# configurations carry the account's own number (seven digits in every one seen), so it
# tells our builds from theirs without anything added to what the remote reads.
SCAFFOLD_USER_ID = "10000000"


def afterglow_built(payload: bytes) -> bool | None:
    """Whether a configuration read off a remote - an `.ezhex`, or the zip inside one - is
    an Afterglow build: True, False for Logitech's or the factory's, None if unreadable."""
    from ... import ezhex
    try:
        if not payload.startswith(b"PK"):
            payload = ezhex.read(payload).payload
        with zipfile.ZipFile(io.BytesIO(payload)) as archive:
            user_id = ET.fromstring(archive.read("userconfig/UserConfiguration.xml")
                                    ).findtext("User/Id")
    except (ezhex.NotAnEzhex, zipfile.BadZipFile, KeyError, ET.ParseError, ValueError):
        return None
    if user_id is None:
        return None
    return user_id.strip() == SCAFFOLD_USER_ID


def promote_native_signals(device: dict) -> int:
    """Make a portable device's native-only Codes portable, in place; how many changed.

    Projects imported before RC5/RC6 blocks were promoted carry those commands as Codes
    for the 900's own program ("backend-opaque"): playable on a 900 and nowhere else, so
    the 1100 build stopped at every Xbox and Media Center command. The Code and its
    program travel together in the signal, which is all `native_portable.promote` needs -
    the same proved conversion an import runs now. A program that does not convert is
    left as it was; its commands still rebuild for a 900.

    A Code that came without its program - a Sony, JVC or RC5 block the import recognised
    as Afterglow's own - is read as that protocol where it frames back exactly, and
    otherwise converted with Afterglow's program of that block id (`native_program`).
    """
    from . import native_portable
    signals = device.get("signals") or {}
    by_block: dict[str, list[str]] = {}
    programs: dict[str, dict] = {}
    changed = 0
    for name, signal in signals.items():
        native = (_native_evidence(signal) if signal.get("kind") == "backend-opaque"
                  else {})
        if native.get("format") != "command-code" or not native.get("code"):
            continue
        decoded = (_decode_protocol_code(native["protocol_block_id"], native["code"],
                                         name=signal.get("name") or name)
                   if native.get("protocol_block_id") else None)
        if decoded is not None:
            signals[name] = decoded
            changed += 1
            continue
        program = native_program(native)
        if program:
            block = native.get("protocol_block_id") or program.get("id", "")
            programs.setdefault(block, program)
            by_block.setdefault(block, []).append(name)
    for block, names in by_block.items():
        evidence = [_native_evidence(signals[name]) for name in names]
        try:
            promotion = native_portable.promote(programs[block],
                                                [native["code"] for native in evidence])
        except native_portable.PromotionError:
            continue
        definition = promotion.definition
        for name, native in zip(names, evidence):
            signals[name] = ir_signal.protocol_signal(
                definition["id"], {}, name=signals[name].get("name") or name,
                transmission=promotion.transmissions[native_portable.code_key(native["code"])],
                provenance={"kind": "structural-native-import", "backend": NAME})
        device.setdefault("portable_protocol_definitions", {})[definition["id"]] = definition
        changed += len(names)
    return changed + sony_codes_repeated(device)


def _same_device_key(device: dict) -> tuple:
    def squash(text):
        return "".join(ch for ch in str(text or "").lower() if ch.isalnum())
    return squash(device.get("mfr") or device.get("manufacturer")), squash(device.get("model"))


def repair_recorded_signals(device: dict, sources: list[dict]) -> dict[str, int]:
    """Commands a remote handed back as recordings that an older Afterglow rendered from
    a protocol, made that protocol again; {render generation: commands} (in place).

    The protocol comes from the same device elsewhere - the user's library, their other
    projects - by manufacturer and model, else by label, and the same command name. It is
    taken only if a known rendering of it (`render_history`) is exactly the recording, so
    Logitech's own recordings and learned codes are never touched.
    """
    from . import render_history
    recordings = {name: signal for name, signal in (device.get("signals") or {}).items()
                  if signal.get("kind") == "waveform"
                  and (_native_evidence(signal).get("format") == "device-sequence")}
    if not recordings:
        return {}
    key, label = _same_device_key(device), (device.get("label") or "").strip().lower()
    alike = [other for other in sources if other is not device and (
        (all(key) and _same_device_key(other) == key)
        or (label and (other.get("label") or "").strip().lower() == label))]
    if not alike:
        return {}
    installed = ir_protocol.catalog()
    repaired: dict[str, int] = {}
    for name, recording in recordings.items():
        for other in alike:
            candidate = (other.get("signals") or {}).get(name)
            if not candidate or candidate.get("kind") != "protocol":
                continue
            definitions = other.get("portable_protocol_definitions") or {}
            library = {**installed, **definitions}
            generation = render_history.rendered_by(recording, candidate, library)
            if generation is None:
                continue
            device["signals"][name] = deepcopy(candidate)
            own = definitions.get(candidate["protocol"])
            if own is not None:
                device.setdefault("portable_protocol_definitions", {})[
                    candidate["protocol"]] = deepcopy(own)
            repaired[generation.id] = repaired.get(generation.id, 0) + 1
            break
    return repaired


def migrate_legacy_device(source: dict, *, device_id: str = "",
                          library: Path | None = None) -> dict:
    """Convert a legacy Harmony device/library record to a portable project device."""
    out = _common_device(source, device_id)
    block_id = _block_id(source.get("protocol"), library)
    reference = source.get("protocol")
    # Only a *filename* reference is an error. A record naming a block by an arbitrary
    # label ("Denon-K") never resolved to an id and correctly carries its commands as
    # opaque native evidence, which is lossless. A record naming `something.json` is
    # different: it points at the native catalogue this project used to ship and no
    # longer does, so nothing will ever resolve it and the device cannot be rebuilt.
    if block_id is None and isinstance(reference, str) and reference.endswith(".json"):
        from ...problems import Problem, say
        raise Problem(say("build.old_device",
                          device=source.get("label") or source.get("model") or device_id),
                      details=f"names protocol {reference!r}, from before the portable "
                              "protocol format")
    # Inline evidence first: a record that carries its own definition is self-contained.
    # The library lookup is the fallback for a dumped device in a private or external
    # database, whose native block sits beside it rather than inside it.
    block_definition = (source.get("protocol_definitions") or {}).get(block_id)
    if block_definition is None:
        block_definition = _protocol_definition(source.get("protocol"), block_id, library)
    # Old Afterglow projects omitted the codec when they meant NEC; that was the
    # original builder's documented default. Preserve that exact legacy meaning at
    # migration time, then discard the codec from the portable result.
    codec = (source.get("encoding") or {}).get("codec", source.get("codec")) or "nec"
    encoding = source.get("encoding") or {}
    raw_codes = source.get("raw_codes") or {}
    raw_ir = source.get("raw_ir") or {}
    supplied_signals = source.get("signals") or {}

    for entry in source.get("commands") or []:
        if isinstance(entry, dict):
            name = str(entry["name"])
            label = entry.get("label", name)
            hard_key = entry.get("hard_key")
            row = [name, label, "", "", hard_key]
            signal = entry.get("signal") if isinstance(entry.get("signal"), dict) else None
            raw_code = entry.get("raw")
            capture = _capture(entry.get("capture", ""), library)
            value = entry.get("value")
        else:
            row = list(entry)
            while len(row) < 5:
                row.append(None if len(row) == 4 else "")
            name, label = str(row[0]), row[1]
            signal = supplied_signals.get(name)
            raw_code = raw_codes.get(name)
            capture = None
            index = ssir.raw_index(raw_code or "")
            if index is not None:
                capture = raw_ir.get(str(index))
            value = row[3]

        if signal is not None:
            signal = ir_signal.normalise(signal)
        elif capture is not None:
            signal = ir_signal.normalise(capture)
        elif raw_code:
            signal = _decode_protocol_code(block_id, raw_code, name=name, codec=codec)
            if signal is None:
                native = {"format": "command-code", "code": raw_code}
                if block_id:
                    native["protocol_block_id"] = block_id
                if block_definition:
                    native["protocol_definition"] = block_definition
                signal = ir_signal.backend_opaque(
                    {NAME: native}, name=name,
                    provenance={"kind": "legacy-device", "backend": NAME})
        elif str(value or "").strip() and codec in ("nec", "necext", "samsung"):
            # The first builder sent NEC-extended whenever the record had `necext_addr`,
            # whatever its codec said (an Apple TV saved as codec "nec" with E5 87 and
            # empty address cells); taking the codec alone made an address of "".
            if codec == "necext" or source.get("necext_addr"):
                address = encoding.get("address") or source.get("necext_addr") or []
                parameters = {"address_low": address[0], "address_high": address[1],
                              "command": value}
                protocol_id = "nec-ext"
            else:
                address = (encoding.get("address") or [row[2]])[0]
                parameters = {"address": address, "command": value}
                protocol_id = "samsung32" if codec == "samsung" else "nec1"
            # an old record's address and command cells are the hexadecimal text its
            # editor showed and its builder read (builder.codes._b)
            ir_signal.typed_parameters({"kind": "protocol", "parameters": parameters})
            signal = ir_signal.protocol_signal(
                protocol_id, parameters, name=name,
                provenance={"kind": "legacy-device", "backend": NAME})
        else:
            raise ValueError(
                f"{source.get('label') or source.get('model') or device_id or 'a device'}: "
                f"command {name!r} has no code - no address and command, no recorded or "
                "native code. Remove it, or add the device again from its model")

        from ... import device_json
        address, command = device_json.command_fields(signal)
        if not row[2]:
            row[2] = address
        if not row[3] or raw_code:
            row[3] = command
        out["commands"].append(row)
        out["signals"][name] = signal

    # A record that keeps a Code with its program - a library entry, an old project -
    # gets the same conversion as an import, so nothing it carries stays native-only.
    promote_native_signals(out)
    project_devices.validate(out)
    return out


def _native_requirement(signal: dict, library, emissions: dict) -> tuple[
        str | None, dict | None, str | None]:
    if signal["kind"] == "protocol":
        mapping = protocol_mapping(signal["protocol"])
        needs_generic_lifecycle = False
        if mapping and mapping.get("emitter"):
            portable = ir_protocol.protocol(signal["protocol"], library)
            lifecycle = signal.get("transmission") or portable.get("transmission") or {}
            # a command's own sequence - a press raised to its device's minimum - is
            # not what the reviewed codec sends, which knows the protocol's alone
            needs_generic_lifecycle = bool(lifecycle.get("release")) or bool(
                signal.get("transmission"))
            if not needs_generic_lifecycle:
                from . import ir_emit
                definition = emissions.get(signal["protocol"])
                if definition is None:
                    definition = ir_emit.emit(signal["protocol"], mapping, library=library)
                    emissions[signal["protocol"]] = definition
                return definition["id"], definition, None

        # No reviewed family is required here. Compile the portable meaning itself and
        # accept it only after the generated block and this command's complete lifecycle
        # pass the carrier VM gate. A failure is not fatal yet: `ir_compile` may still use
        # an exact fixed waveform when press and hold genuinely have the same meaning.
        from . import ir_emit
        from .builder import codes
        try:
            portable = ir_protocol.protocol(signal["protocol"], library)
            definition = ir_emit.emit_generic(
                portable, parameters=signal["parameters"],
                transmission=signal.get("transmission"))
            code = codes.generic_code(
                portable, ir_emit.element_order(portable), signal["parameters"], 0,
                transmission=signal.get("transmission"))
        except (KeyError, LookupError, ValueError):
            # A bespoke Code does not encode release. If generic lifecycle compilation
            # failed, leaving the mapped block here would make the ordinary codec appear
            # usable and silently erase release. Force normal lowering to refuse instead.
            block_id = None if needs_generic_lifecycle else (mapping or {}).get("block_id")
            return block_id, None, None
        emissions.setdefault(signal["protocol"], definition)
        return definition["id"], definition, code
    if signal["kind"] == "backend-opaque":
        native = _native_evidence(signal)
        return (native.get("protocol_block_id"), native.get("protocol_definition"), None)
    return None, None, None


def _lower_for_playback(devices: list[dict], library) -> list[dict]:
    """Every command as the press and hold sequences a playback remote stores.

    No protocol program is involved, so nothing is refused for lack of one: whatever
    renders plays. A command that cannot be rendered is named, with its device.
    """
    from . import ssir_sequence
    lowered, problems = [], []
    # the fewest frames a press sends, as the 900 sends it (lowered into the press)
    from collections.abc import Mapping
    devices = deepcopy(devices)
    _press_minimum(devices, library if isinstance(library, Mapping)
                   else ir_protocol.catalog(library))
    for source in devices:
        cancel.checkpoint()          # a stopped build stops here (cancel.py)
        device = project_devices.clean(source)
        device.pop("schema", None)
        sequences = {}
        for name, *_rest in device.get("commands") or []:
            signal = (device.get("signals") or {}).get(name)
            try:
                if signal is None:
                    raise ValueError("it has no signal")
                sequences[name] = ssir_sequence.for_signal(
                    signal, press_presilence=int(device.get("press_presilence", 1000)),
                    hold_presilence=int(device.get("hold_presilence", 50)),
                    library=library)
            except (LookupError, ValueError) as exc:
                logging.getLogger(__name__).info("cannot play back %s / %s: %s",
                                                 device.get("label"), name, exc)
                problems.append(tr("'{device}': {command} - {reason}", command=name,
                                   device=device.get("label") or device.get("id"),
                                   reason=_unplayable(signal, exc)))
        device["_sequences"] = sequences
        lowered.append(device)
    if problems:
        from ...problems import Problem
        raise Problem(tr("This remote cannot send these commands:") + "\n"
                      + "\n".join(f"  - {line}" for line in problems) + "\n"
                      + tr("Remove them from their device, learn them again from the original "
                           "remote, or add the device again with Find model."))
    return lowered


def _unplayable(signal, exc) -> str:
    """Why a command cannot be played back, in words for the person: the reason the
    renderer gave is for the log."""
    from .ssir_sequence import MissingCarrier
    if isinstance(exc, MissingCarrier):
        return str(exc)
    if signal is None:
        return tr("no code was saved for it")
    if signal.get("kind") == "backend-opaque":
        return tr("its code is in another remote's own format")
    if isinstance(exc, LookupError):
        return tr("it uses a kind of IR code this copy of Afterglow does not know")
    return tr("its code cannot be played back")


def _recognise_recordings(devices: list[dict], library):
    """Each recording this remote cannot store - a press and a different repeat, as a
    Harmony One keeps every command - replaced in place by the protocol command it is
    (ir_recognise): one of the library's, else one of the recording's own frame shape,
    added to its device, when this remote's generic protocol element can play it; else,
    when its press is only its repeat sent a few times, the one fixed waveform it then is
    (a Samsung36's frame, split by a space no element plays). One SsIr entry holds a
    single waveform; a protocol keeps the repeat, in less room. The library returned
    holds the added protocols."""
    from ... import ir_recognise
    from . import ir_emit

    def playable(definition, command):
        try:
            ir_emit.emit_generic(definition, parameters=command["parameters"],
                                 transmission=command.get("transmission"))
        except (LookupError, ValueError, ir_emit.NativeEmissionError):
            return False
        return True

    catalog = dict(library) if isinstance(library, dict) else ir_protocol.catalog(library)
    for device in devices:
        cancel.checkpoint()          # a stopped build stops here (cancel.py)
        for name, signal in list((device.get("signals") or {}).items()):
            sections = signal.get("sections") or {}
            if (signal.get("kind") != "waveform" or not sections.get("intro_pulses")
                    or not sections.get("repeat_pulses")):
                continue
            known = ir_recognise.recognise(signal, catalog)
            if known is None:
                inferred = ir_recognise.infer(signal)
                if inferred is not None and playable(*inferred):
                    definition, known = inferred
                    catalog.setdefault(definition["id"], definition)
                    device.setdefault("portable_protocol_definitions", {}).setdefault(
                        definition["id"], definition)
                else:
                    known = ir_recognise.repeated(signal)
            if known is not None:
                device["signals"][name] = known
    return catalog


# the fewest frames a press sends (press_minimum.py), shared with every remote
_press_minimum = press_minimum.raise_presses


def lower_devices(devices: list[dict], profile, *, library=None) -> list[dict]:
    """Portable project devices -> transient dictionaries consumed by arch-15 builder."""
    library = ir_protocol.LIBRARY if library is None else library
    if (profile.infrared or {}).get("playback") == "device-sequence":
        return _lower_for_playback(devices, library)
    lowered = []
    emissions = {}
    devices = deepcopy(devices)                   # recognition replaces signals in place
    library = _recognise_recordings(devices, library)
    _press_minimum(devices, library)
    for source in devices:
        cancel.checkpoint()          # a stopped build stops here (cancel.py)
        device = project_devices.clean(source)
        device.pop("schema", None)
        requirements = {
            name: _native_requirement(signal, library, emissions)
            for name, signal in device.get("signals", {}).items()
        }
        block_ids = {
            block_id for block_id, _definition, _code in requirements.values() if block_id}
        device["command_protocols"] = {
            name: block_id
            for name, (block_id, _definition, _code) in requirements.items()
            if block_id
        }
        # Retain the old transient field only when it is truthful. Builder validation
        # uses command_protocols; this is a compatibility aid for legacy callers.
        device["protocol"] = next(iter(block_ids)) if len(block_ids) == 1 else None
        definitions = {}
        for name, (block_id, definition, code) in requirements.items():
            if code is not None:
                device.setdefault("raw_codes", {})[name] = code
            if not block_id or definition is None:
                continue
            existing = definitions.get(block_id)
            if (existing is not None
                    and protocol_json.encode(existing) != protocol_json.encode(definition)):
                raise ValueError(f"conflicting native definitions for block {block_id}")
            if existing is not None:
                continue
            definitions[block_id] = definition
        if definitions:
            device["protocol_definitions"] = definitions
        lowered.append(device)
    ir_compile.prepare_devices(lowered, profile, library=library)
    return lowered


def capability(signal: dict, profile, *, library=None) -> dict:
    """Explain whether this backend can faithfully lower one portable signal."""
    library = ir_protocol.LIBRARY if library is None else library
    ir_signal.validate(signal)
    if signal["kind"] == "backend-opaque":
        # a recording's index in the file it was read from, without the recording:
        # renumbered by a build, it would play another command's (ir_compile refuses it)
        recorded = ssir.raw_index(str(_native_evidence(signal).get("code") or ""))
        if recorded is not None:
            return {"supported": False, "strategy": "unsupported", "reason": (
                f"it names recording {recorded} of the configuration it was read "
                "from, which does not have it - learn it again")}
    probe = {
        "schema": project_devices.SCHEMA,
        "id": "capability-probe",
        "label": "Capability probe",
        "type": "Misc",
        "mfr": "",
        "model": "",
        "commands": [["Probe", "Probe", "", "", None]],
        "signals": {"Probe": deepcopy(signal)},
    }
    try:
        lowered = lower_devices([probe], profile, library=library)[0]
        if "_sequences" in lowered:
            # A playback remote (the 1100) stores what each command sends, so whatever
            # rendered plays - a recording as much as a protocol command, which this
            # used to look up as a protocol and refuse.
            if signal["kind"] == "waveform":
                return {"supported": True, "strategy": "waveform",
                        "reason": "recorded waveform"}
        # a recording lowering recognised is the protocol command it was found to be
        signal = (lowered.get("signals") or {}).get("Probe", signal)
        code = (lowered.get("raw_codes") or {}).get("Probe")
        if code and ssir.is_raw(code):
            index = ssir.raw_index(code)
            waveform = (lowered.get("raw_ir") or {}).get(str(index))
            if waveform is None:
                raise ValueError("backend produced a waveform reference with no waveform")
            ssir.encode_capture(waveform)
            return {"supported": True, "strategy": "waveform", "reason": "recorded waveform"}
        if signal["kind"] == "backend-opaque":
            return {
                "supported": True,
                "strategy": "imported-command",
                "reason": "preserved imported command",
                "validation": "source-roundtrip",
            }
        mapping = protocol_mapping(signal["protocol"])
        validation = (mapping or {}).get("validation")
        if (mapping or {}).get("code_codec"):
            # the Code the build will frame, once: a value its codec cannot carry is
            # refused here as it is there, not reported supported
            from .builder import codes
            codes.portable_code(signal, 0)
        # ``reason`` is shown to users, one row per command, in the Add Device wizard.
        # It used to read "portable protocol (vm validated)" - our evidence tier, printed
        # 77 times when adding a television. That is engineering bookkeeping, and it
        # changes nothing a user would do: they add the device either way, and they have
        # a far better test available for free, which is to press the button and watch
        # the appliance. It could also mislead in both directions, since an anchor was
        # measured against somebody else's hardware, not theirs.
        #
        # So the tier stays in the payload for tooling and tests, and out of the prose.
        # A user-facing reason is worth words only when a command is *excluded*.
        return {
            "supported": True,
            "strategy": "native-protocol",
            "reason": "protocol command",
            "validation": validation or "vm-validated",
        }
    except (KeyError, LookupError, ValueError) as exc:
        return {"supported": False, "strategy": "unsupported", "reason": str(exc)}


def cycle_without_values(spec: dict) -> bool:
    """Whether a device's input cycle lost its input names; see the builder's note."""
    from .builder.devices import cycle_without_values as check
    return check(spec)


# What a configuration says about the person it belongs to, measured over 18 Harmony 900
# configurations: one <User> block with an account id, a first name and a last name. The
# container header names no one ("Cookie: Monster", "UserId: 0" are libconcord's template),
# and RF blaster MAC addresses identify hardware, not a person. The replacements are the
# scaffold's own, which a remote has already run with.
ANONYMOUS_USER = {"Id": "10000000", "FirstName": "Harmony", "LastName": "User"}


def anonymise(tree_dir) -> list[str]:
    """Replace the owner's identity in an unpacked configuration, in place.

    Returns a line per field changed. Device and activity names are left alone: they are
    what makes a donated configuration useful, and the person sharing it chooses them.
    """
    path = Path(tree_dir) / "userconfig" / "UserConfiguration.xml"
    text = path.read_text(encoding="utf-8")
    changed = []
    block = re.search(r"<User>.*?</User>", text, re.S)
    if block is None:
        return changed
    user = block.group(0)
    for tag, value in ANONYMOUS_USER.items():
        pattern = rf"(<{tag}>)([^<]*)(</{tag}>)"
        found = re.search(pattern, user)
        if found and found.group(2) != value:
            user = re.sub(pattern, rf"\g<1>{value}\g<3>", user, count=1)
            changed.append(f"owner {tag} replaced")
    if changed:
        path.write_text(text[:block.start()] + user + text[block.end():], encoding="utf-8")
    return changed


def build_tree(devices, work, **kwargs) -> None:
    """Build the Harmony PK configuration tree from already-lowered devices.

    Keyword form is the portable contract every backend answers to; `BuildRequest` is
    this backend's own shape for it, so an unknown keyword fails here by name rather
    than being carried further in.
    """
    from . import builder
    builder.build(devices, work, builder.BuildRequest(**kwargs))


def import_project(extracted_dir, out_file=None) -> dict:
    """Read one extracted arch-15 configuration into the portable project model."""
    from . import importer
    return importer._build_project_harmony_pk(extracted_dir, out_file=out_file)


def import_with_notes(extracted_dir, out_file=None) -> tuple[dict, list[str]]:
    """import_project, and what it left out and why, for Import Complete to say."""
    from . import importer
    return importer._import_with_notes(extracted_dir, out_file=out_file)


def space_used(payload: bytes, profile) -> dict:
    """What the built configuration takes on a 900 or 1100 (space.py):

    - ``memory``: the screen program's count for UserConfiguration.xml (ui_memory.py), by
      the reader the profile names (``count``: "900" or "1100");
    - ``zip``: the file as sent, held whole in the remote's working memory (/tmp is RAM)
      while it is written;
    - ``unpacked``: its files as the remote's flash stores them, each rounded up to a KiB
      plus a KiB for its place in the file table (report-3-1100.md, section 8).
    """
    from . import ui_memory
    model = next((m.get("count", "900") for m in (getattr(profile, "space", None) or {})
                  .get("measures", ()) if m.get("id") == "memory"), "900")
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        files = [info for info in archive.infolist() if not info.is_dir()]
        unpacked = sum(-(-info.file_size // 1024) * 1024 + 1024 for info in files)
        xml = archive.read("userconfig/UserConfiguration.xml")
    return {"memory": ui_memory.count(xml, model), "zip": len(payload),
            "unpacked": unpacked}


# what takes the space splits the finished file alone (accounting.py), so the space bar's
# own build of the same project can be split without building it again
SPACE_BREAKDOWN_READS_FILE = True


def space_breakdown(project: dict, profile, build):
    """Each measure split by device and activity (space_detail.py, accounting.py)."""
    from . import accounting
    return accounting.space_breakdown(project, profile, build)


def validate_payload(payload: bytes, profile) -> dict:
    """Validate the PK carrier independently of the builder that produced it."""
    # A remote that plays stored sequences (the 1100) keeps its action lists inside
    # UserConfiguration.xml and has no ActionLists.xml.
    playback = ((getattr(profile, "infrared", None) or {}).get("playback")
                == "device-sequence")
    required = {"userconfig/UserConfiguration.xml", "userconfig/SsIr.bin"}
    if not playback:
        required.add("userconfig/ActionLists.xml")
    try:
        with zipfile.ZipFile(io.BytesIO(payload)) as archive:
            bad = archive.testzip()
            if bad:
                raise ValueError(f"ZIP entry {bad!r} fails its CRC")
            names = set(archive.namelist())
            missing = sorted(required - names)
            if missing:
                raise ValueError(f"configuration is missing {', '.join(missing)}")
            xml_files = [name for name in ("userconfig/UserConfiguration.xml",
                                            "userconfig/ActionLists.xml") if name in names]
            for name in xml_files:
                ET.fromstring(archive.read(name))
            if "userconfig/IrProto.bin" in names:
                irproto = archive.read("userconfig/IrProto.bin")
                if len(irproto) < 8:
                    raise ValueError("IrProto.bin is shorter than its integrity header")
                stored_crc, stored_size = struct.unpack("<II", irproto[:8])
                actual_crc = zlib.crc32(irproto[8:]) & 0xFFFFFFFF
                if stored_size != len(irproto) - 8 or stored_crc != actual_crc:
                    raise ValueError("IrProto.bin length or CRC32 is stale")
                for name in xml_files:
                    hashes = re.findall(
                        rb"(?:ProtocolCacheHash\">|<Hash>)(0x[0-9A-Fa-f]+)",
                        archive.read(name))
                    if hashes and any(int(value, 16) != actual_crc for value in hashes):
                        raise ValueError(f"{name} carries a stale protocol cache hash")
    except (ET.ParseError, zipfile.BadZipFile) as exc:
        raise ValueError(f"invalid Harmony PK payload: {exc}") from exc
    return {
        "ok": True,
        "validator": "harmony-pk/zip-and-critical-files",
        "entries": len(names),
        "protocol_cache": "consistent" if "userconfig/IrProto.bin" in names else "absent",
    }


def _entries(payload: bytes) -> dict[str, str]:
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        return {
            name: hashlib.sha256(archive.read(name)).hexdigest()
            for name in archive.namelist()
            if not name.endswith("/")
        }


def compare_payloads(recovery: bytes, candidate: bytes, _profile) -> dict:
    """File-level change report for review before a first hardware write."""
    before, after = _entries(recovery), _entries(candidate)
    return {
        "kind": "pk-entry-sha256",
        "added": sorted(after.keys() - before.keys()),
        "removed": sorted(before.keys() - after.keys()),
        "changed": sorted(
            name for name in before.keys() & after.keys() if before[name] != after[name]),
        "unchanged": sum(
            before[name] == after[name] for name in before.keys() & after.keys()),
    }


def compare_readback(written: bytes, readback: bytes, _profile) -> dict:
    """Whether a remote read back after a write holds every file that was written.

    The remote is never read back byte for byte. It unpacks the configuration into its
    own filesystem (`.preinstall` clears only `userconfig/`) and a read zips that
    filesystem up again: a new archive, holding the files written plus those the remote
    keeps itself - preferences under `platformconfig/` that the build left out, and
    `userconfig/RamInitialise.bin`. Those extra files are listed, not failed; a written
    file that is missing or different is a failed write.
    """
    sent, held = _entries(written), _entries(readback)
    missing = sorted(sent.keys() - held.keys())
    different = sorted(name for name in sent.keys() & held.keys() if sent[name] != held[name])
    return {
        "kind": "pk-entry-sha256",
        "matches": not missing and not different,
        "missing": missing,
        "different": different,
        "kept_by_remote": sorted(held.keys() - sent.keys()),
        "same": len(sent) - len(missing) - len(different),
    }
