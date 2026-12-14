#!/usr/bin/env python3
r"""
irproto.py - encoder/decoder for the IrProto.bin protocol blob (PK payloads).

Format (reverse-engineered from irgen via Ghidra + verified byte-exact against the
Rotel dump and the 3-block factory OOB config; see VM_NOTES.md):

  FILE:     [0:4] u32 CRC32(payload)   [4:8] u32 len(payload)   [8:] payload
  PAYLOAD:  [0:6]  fixed prefix  01 01 05 00 00 01
            [6:8]  u16  block count N
            [8 + 2i : ] u16 offset_i     ->  block i starts at (offset_i + 5)
            [ ... ] the N block bodies, concatenated

  BLOCK (NEC/Samsung family, 38 kHz):
            [0]     flag (0x01)
            [1:5]   u32  carrier period in ns   (26315 -> 38.00 kHz)
            [5]     u8   PWM parameter (50 in every currently known block)
            [6]     u8   element-table count
            [7:9]   u16  LEADER-MARK repeat count in units:
                         16 * 562 = 8992 ~= 9000  (NEC leader mark)
                          8 * 562 = 4496 ~= 4500  (Samsung leader mark)
            ...     element defs (durations 4490 lead-space / 2230 repeat live here)

Build a Samsung protocol by cloning the working NEC block (Protocol 0) and dropping
the leader-mark count 16 -> 8, then appending it as a new protocol index.
"""
import struct
import zlib

PREFIX = bytes.fromhex("010105000001")     # 6-byte protocol-table prefix
PROTOCOL_BASE = 5                           # firmware's base for every stored pointer
U16 = lambda b, o: b[o] | (b[o + 1] << 8)
# Supported native programs are compiled from portable protocol definitions. Unknown
# imported programs are materialized transiently and carried with backend-opaque evidence.


class IrProtoError(ValueError):
    """The payload is not a well-formed IrProto table.

    These are checks on *data read from a file*, not on this module's own logic, so they
    are raised rather than asserted: `python -O` removes assertions, and the length and
    CRC checks below are the only thing standing between a corrupt IrProto.bin and a
    configuration built from it.
    """


def read_payload(path):
    with open(path, "rb") as file:
        raw = file.read()
    if len(raw) < 8:
        raise IrProtoError(f"IrProto payload is {len(raw)} bytes, too short for its header")
    crc, n = struct.unpack_from("<I", raw, 0)[0], struct.unpack_from("<I", raw, 4)[0]
    payload = raw[8:]
    if len(payload) != n:
        raise IrProtoError(f"len mismatch: header={n} actual={len(payload)}")
    if (zlib.crc32(payload) & 0xffffffff) != crc:
        raise IrProtoError("CRC32 mismatch")
    return payload


def parse_proto(payload):
    """Split the payload into its list of block bodies (bytes)."""
    if payload[:6] != PREFIX:
        raise IrProtoError(f"bad prefix {payload[:6].hex()}")
    count = U16(payload, 6)
    starts = [U16(payload, 8 + 2 * i) + 5 for i in range(count)]   # block start = offset + 5
    bounds = starts + [len(payload)]
    blocks = [payload[bounds[i]:bounds[i + 1]] for i in range(count)]
    return blocks, starts


# element-offset RELOCATION
# Element defs are addressed as (base + offset) where base is the protocol-data pointer
# at payload+5, set once at load, NOT per-block. So a block's internal element-table
# offsets are ABSOLUTE and must be rewritten when (and ONLY when) the block MOVES.
#
# For the NEC/Samsung-family block, the offset fields are exactly these 7 u16 slots -- VERIFIED
# byte-exact against factory firmware: relocating precisely these by the block's position delta
# reproduces the factory's relocated NEC block. (element table {7,9} + the two element defs.)
# We only ever move the Samsung clone (a copy of the NEC block), so these are the right fields.
# NOTE: repacking a donor's blocks unchanged needs NO offset knowledge -- each block lands at its
# original position (delta 0), so nothing is rewritten and the payload round-trips byte-exact.
CANON_POS = 10                                 # canonical NEC block position in our template
NEC_OFFSET_FIELDS = (7, 9, 21, 23, 25, 55, 57)

def relocate_block(block, old_pos, new_pos, offset_fields=NEC_OFFSET_FIELDS):
    """Shift a block's absolute element-offset fields by (new_pos - old_pos). No-op when the
    block doesn't move. offset_fields defaults to the verified NEC/Samsung set."""
    b = bytearray(block)
    delta = new_pos - old_pos
    if delta:
        for o in offset_fields:
            if o + 1 < len(b):
                struct.pack_into("<H", b, o, (U16(b, o) + delta) & 0xffff)
    return bytes(b)


# multi-protocol ASSEMBLER (donor blocks)
# Combine generated programs and legacy evidence into one IrProto. Each block's
# element-offset fields are relocated to its assembled position using its verified
# per-block pointer set. Runtime protocol index = list order.
def assemble(block_ids, definitions=None, lib_dir=None):
    """Assemble an IrProto payload from an ordered list of canonical block IDs.

    Each block is generated at the position it will occupy; see protocol_json.assemble,
    which this delegates to.
    """
    from . import protocol_json
    cat = protocol_json.catalog()
    for block_id, definition in (definitions or {}).items():
        if definition.get("id") != block_id:
            raise ValueError(
                f"protocol definition key {block_id!r} contains id "
                f"{definition.get('id')!r}")
        if block_id in cat:
            built_in = protocol_json.encode(cat[block_id], position=CANON_POS)
            external = protocol_json.encode(definition, position=CANON_POS)
            if built_in != external:
                raise ValueError(
                    f"External protocol block {block_id} conflicts with the built-in block")
        else:
            cat[block_id] = definition
    missing = [block_id for block_id in block_ids if block_id not in cat]
    if missing:
        # A block the importer could not make self-contained reaches here as an id with
        # no definition. `cat[bid]` then raised a bare KeyError naming a hex digest,
        # which tells nobody anything. Say which device cannot be rebuilt and why the
        # block is unusable, because the honest outcome is a named refusal rather than
        # a config assembled around a block cannot be reproduce.
        raise ValueError(
            "cannot assemble IrProto: no self-contained definition for protocol "
            f"block(s) {', '.join(sorted(set(missing)))}. They were imported as "
            "native-only evidence because the source block could not be made "
            "relocatable; the devices using them can be read but not rebuilt.")
    return protocol_json.assemble([cat[bid] for bid in block_ids])


def write_payload(path, payload):
    """Write payload back with a correct [CRC32][len] header (rehash still syncs the XML)."""
    crc = zlib.crc32(payload) & 0xffffffff
    with open(path, "wb") as f:
        f.write(struct.pack("<I", crc))
        f.write(struct.pack("<I", len(payload)))
        f.write(payload)
    return crc


# leader durations (VERIFIED on hardware)
# The IR emitter (IrgenIntrHandler) plays durations as u16 words read from the block:
#   bit 15 = mark(1)/space(0),  bits 0..14 = microseconds.
# The leader's two durations are a plain u16 pair at block-rel 28 (mark) and 30 (space):
#   NEC:      block[28:30]=0xA31E (8990us MARK)   block[30:32]=0x118A (4490us SPACE)
#   Samsung:  block[28:30]=0x9194 (4500us MARK)   block[30:32]=0x1194 (4500us SPACE)
# Confirmed on the remote: editing block[30:32] moved the emitted leader space 4490->3000,
# and setting block[28:30]=0x9194 made the TV/capture decode genuine Samsung (addr 0x07).
LEADER_MARK_OFF, LEADER_SPACE_OFF = 28, 30      # block-relative u16 offsets




def block_info(block):
    period = struct.unpack_from("<I", block, 1)[0]
    lm, ls = U16(block, LEADER_MARK_OFF), U16(block, LEADER_SPACE_OFF)
    return dict(flag=block[0], period_ns=period, khz=1e9 / period / 1000,
                pwm_parameter=block[5], element_count=block[6],
                lead_mark_us=lm & 0x7fff, lead_space_us=ls & 0x7fff, size=len(block))
