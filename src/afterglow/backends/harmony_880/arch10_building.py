"""What a build for an 890 or 895 has that the 880's has not: its header, and what only
architecture 10's places hold.

The generator (generate.py) makes the screens, lists and devices alike for the whole family;
the wiring says what differs of the platform. Here are the starting values, which these
remotes keep in one block of memory and not with each variable, the archive the
configuration carries about itself, and the empty table of an extender's commands: a build
has none (docs/harmony_880/arch10.md).

Format reference: docs/harmony_880/arch10.md
"""
from __future__ import annotations

import datetime
import struct
import zlib

from . import arch10
from .linking import Node

WIDE = "entry"                   # the one variable of two bytes
STARTS = 11                      # what a remote does first, by what it has been doing
NO_DEVICE, PLATFORM = 0, -1      # a variable's number: the platform's count down from here
ARCHIVE_NAME = b"MetaData.xml"
ARCHIVE = (b'<MetaData><Class name="HarmonyAssistant" id="0"><Record name="AssistantMenu" '
           b'id="0"><Field name="Show" type="boolean"><Variant name="true" id="1"/><Variant '
           b'name="false" id="0"/></Field></Record></Class></MetaData>')


def archive(stamp: dict) -> bytes:
    """The archive every configuration held carries, dated: which settings the
    configuration has for the remote's own menus."""
    year, month, day = stamp["year"] + 2000, stamp["month"] + 1, stamp["day"] + 1
    date = (max(year - 1980, 0) << 9 | month << 5 | day) << 16 \
        | stamp["hour"] << 11 | stamp["minute"] << 5 | stamp["second"] // 2
    packer = zlib.compressobj(9, zlib.DEFLATED, -15)
    body = packer.compress(ARCHIVE) + packer.flush()
    sums = struct.pack("<III", zlib.crc32(ARCHIVE), len(body), len(ARCHIVE))
    how = struct.pack("<HHHI", 20, 8, 8, date)
    local = (b"PK\3\4" + how + bytes(12) + struct.pack("<HH", len(ARCHIVE_NAME), 0)
             + ARCHIVE_NAME + body + b"PK\7\x08" + sums)
    listed = (b"PK\1\2" + struct.pack("<H", 20) + how + sums
              + struct.pack("<HHHHHII", len(ARCHIVE_NAME), 0, 0, 0, 0, 0, 0) + ARCHIVE_NAME)
    return local + listed + b"PK\5\6" + struct.pack(
        "<HHHHIIH", 0, 0, 1, 1, len(listed), len(local), 0)


def sections(builder, when: datetime.datetime) -> dict[int, Node]:
    """Every place of the header but for the lists and the fonts, which are not known until
    all of them are made."""
    tables, source = builder.image.tables, builder.wiring.wiring

    def table(kind, name):
        return Node(kind, {"targets": tables[name].nodes})
    memory = _starting_values(builder, when)
    places = Node("parameters", {"places": [
        len(memory) + arch10.MEMORY_FROM - 2 * back for back in range(6, 0, -1)]})
    return {
        0: Node("identity", {"skin": builder.skin, "version": 13}),
        1: Node("actions", {"atoms": [builder.do(steps) for steps in source["starts"]]}),
        2: Node("parameter table", {"targets": [
            places if number == arch10.PLACES_GROUP else Node("parameters", {"values": values})
            for number, values in enumerate(_parameters(source))]}),
        3: Node("archive", {"data": archive(builder.stamp)}),
        4: Node("build date", dict(builder.stamp)),
        5: builder.events(), 6: builder.device_table(), 7: Node("one zero", {}),
        8: Node("three zeros", {}), 9: table("screen table", "screen"),
        11: table("context table", "context"), 13: Node("extender table", {"targets": []}),
        14: table("program table", "program"), 15: table("timer table", "timer"),
        16: Node("memory", {"data": memory}),
        17: Node("variables", {"targets": tables["variable"].nodes}),
        18: table("value map table", "map"),
        19: Node("number sender table", {"targets": []}), 20: Node("digit entries", {})}


def _parameters(source: dict) -> list:
    """The wiring's groups, and one more these remotes have."""
    return [*source["parameters"], arch10.LAST_PARAMETERS]


def _starting_values(builder, when: datetime.datetime) -> bytes:
    """Gives each variable its place in memory and its number, and returns what the memory
    starts out as."""
    size, fixed = arch10.MEMORY[builder.skin]
    memory = bytearray(size)
    memory[size - len(fixed):] = fixed
    table, at = builder.image.tables["variable"], 0
    platform = set(builder.wiring.wiring["variables"]) - {"location", "activity"}
    mark = int(when.timestamp() * 1000)
    for number, (name, node) in enumerate(zip(table.names, table.nodes)):
        fields, width = node.fields, 2 if name == WIDE else 1
        start, inside = fields["first"], at - arch10.MEMORY_FROM
        if inside >= 0:
            memory[inside:inside + width] = start.to_bytes(width, "little")
        if name in platform:
            own = PLATFORM - number
        elif name in ("location", "activity"):
            own = NO_DEVICE
        else:
            own = int(name.partition(":")[0]) + 1
        fields.update(width=width, place=at, first=0, id=own,
                      changed=(mark + number) & 0xFFFFFFFF)
        at += width
    return bytes(memory)


