"""An 880 image under construction: its structures as blocks that name one another, and
the one step that gives every block an address and every name a number.

A block is what container.py reads - a kind and its fields - except that a pointer holds
the `Node` it leads to, and an instruction may hold a `Number`: a place in one of the
image's tables, by name. So a screen is written before the screen it opens exists, and
nothing in the generator knows an address or an ordinal.

Format reference: docs/harmony_880/image.md
"""
from __future__ import annotations

from dataclasses import dataclass, field

from . import container

CALL, SHOW, MAP, DRAW, SET = 0x7F, 0x7E, 0x72, 0x73, 0x80
BANDS = 0x1F                     # the `1F` instruction: its operand's high byte says what
CONTEXT, START, STOP = 0xFF, 0xEB, 0xEA
# past this many instructions a list is split into lists of the other size: running one
# puts all of it at the head of the firmware's queue at once
SPLIT_PAST, SPLIT_INTO = 14, 8
TESTS = (0x70, 0x71)
TWO_ARMS = 0x8000


class Node:
    """A structure of the image. ``after`` is the block it has to follow directly."""

    __slots__ = ("kind", "fields", "after", "start")

    def __init__(self, kind: str, fields: dict, after: Node | None = None):
        self.kind, self.fields, self.after = kind, fields, after
        self.start: int | None = None


@dataclass(frozen=True)
class Number:
    """The place of ``name`` in ``table``, in an operand's low byte or the whole of it,
    ``high`` above it."""
    table: str
    name: object
    high: int = 0


@dataclass(frozen=True)
class Pair:
    """An operand of two places: a value map's number above a variable's."""
    high: Number
    low: Number


@dataclass
class Table:
    """One of the image's numbered tables: names in order, each with its block."""
    most: int
    names: dict = field(default_factory=dict)
    nodes: list = field(default_factory=list)

    def reserve(self, name) -> None:
        if name in self.names:
            raise ValueError(f"two entries are named {name!r}")
        self.names[name] = len(self.nodes)
        self.nodes.append(None)

    def put(self, name, node: Node) -> None:
        if name not in self.names:
            self.reserve(name)
        self.nodes[self.names[name]] = node


class Image:
    """The tables, and the action lists made as they are asked for: two lists that do the
    same are one."""

    def __init__(self):
        self.tables = {"list": Table(0xFFFF), "screen": Table(0xFFFF), "context": Table(0xFF),
                       "program": Table(0xFFFF), "timer": Table(0xFF), "map": Table(0xFF),
                       "variable": Table(0x7F)}
        self.lists: dict[tuple, Number] = {}

    def do(self, steps) -> tuple:
        """The one instruction that runs ``steps``: itself, or a call to their list. A
        nested list is a list of its own, which a test that fails ends."""
        steps = [self.do(step) if isinstance(step, list) else step for step in steps]
        if not steps:
            return (0, 0)
        if len(steps) == 1:
            return steps[0]
        return self.call(steps)

    def call(self, steps) -> tuple:
        """A call to ``steps`` as a list of their own, one step or many."""
        steps = tuple(self.do(step) if isinstance(step, list) else step for step in steps)
        if len(steps) > SPLIT_PAST:
            steps = tuple(self.call(part) if len(part) > 1 else part[0]
                          for part in _parts(steps))
            if len(steps) > SPLIT_PAST:
                return self.call(steps)
        if steps not in self.lists:
            number = Number("list", len(self.lists))
            self.lists[steps] = number
            self.tables["list"].put(number.name, Node("actions", {"atoms": list(steps)}))
        return (self.lists[steps], CALL)

    def number(self, value) -> int:
        """An operand as the number it holds."""
        if isinstance(value, Pair):
            return self.number(value.high) << 8 | self.number(value.low)
        if isinstance(value, Number):
            names = self.tables[value.table].names
            if value.name not in names:
                raise ValueError(f"no {value.table} is named {value.name!r}")
            return value.high << 8 | names[value.name]
        return value

    def atom(self, atom: tuple) -> tuple[int, int]:
        operand, opcode = atom
        if isinstance(opcode, Number):               # writing a variable: `80 | number`
            opcode = SET | self.number(opcode)
        operand = self.number(operand)
        if not (0 <= operand <= 0xFFFF and 0 <= opcode <= 0xFF):
            raise ValueError(f"an instruction does not fit: {opcode:#x} {operand:#x}")
        return operand, opcode


def _parts(steps: tuple) -> list[tuple]:
    """``steps`` in runs of at most `SPLIT_INTO`, a test kept with what it decides and
    everything after a test that can end its list."""
    out, run, at = [], [], 0
    while at < len(steps):
        size = 1
        operand, opcode = steps[at]
        if opcode in TESTS:
            high = operand.high << 8 if isinstance(operand, Number) else operand
            size = 3 if high & TWO_ARMS else len(steps) - at
        if run and len(run) + size > SPLIT_INTO:
            out.append(tuple(run))
            run = []
        run += steps[at:at + size]
        at += size
    if run:
        out.append(tuple(run))
    return out


def _resolved(image: Image, node: Node, at) -> dict:
    """A block's fields with every pointer an offset (``at``) and every name a number."""
    fields, kind = dict(node.fields), node.kind

    def each(rows, *places):
        return [tuple(at(value) if place in places else value
                      for place, value in enumerate(row)) for row in rows]
    if "targets" in fields:
        fields["targets"] = [at(target) for target in fields["targets"]]
    if kind == "header":
        fields["sections"] = [at(section) for section in fields["sections"]]
    elif kind == "command table":
        # a command's pointer leads seven bytes into its record
        fields["targets"] = [target + 7 for target in fields["targets"]]
    elif kind == "command":
        fields["self"] = at(node)
        fields["groups"] = [[at(part) for part in group] for group in fields["groups"]]
    elif kind == "screen":
        fields["bindings"] = at(fields["bindings"])
    elif kind == "page":
        fields["bindings"], fields["program"] = at(fields["bindings"]), at(fields["program"])
    elif kind == "bindings":
        rows = []
        for *tag, atom in fields["rows"]:
            operand, opcode = image.atom(atom)
            rows.append((*tag, operand & 0xFF, operand >> 8, opcode))
        fields["rows"] = rows
    elif kind == "actions":
        fields["atoms"] = [image.atom(atom) for atom in fields["atoms"]]
    elif kind == "timer":
        fields["instruction"] = image.atom(fields["instruction"])
    elif kind == "variable":
        fields["transitions"] = [(0, source, target, *image.atom(atom))
                                 for source, target, atom in fields["transitions"]]
    elif kind == "value map":
        fields["cases"] = each(fields["cases"], 1)
        fields["ranges"] = each(fields["ranges"], 2)
    elif kind == "event map":
        fields["fallback"] = image.number(fields["fallback"])
        fields["rows"] = [(event, image.number(screen)) for event, screen in fields["rows"]]
    elif kind == "number sender":
        fields["instructions"] = [image.atom(atom) for atom in fields["instructions"]]
    elif kind == "digits":
        fields["atoms"] = [image.atom(atom) for atom in fields["atoms"]]
    elif kind == "program":
        fields["instructions"] = [_drawn(image, item, at) for item in fields["instructions"]]
    return fields


def _drawn(image: Image, item: dict, at) -> dict:
    out = dict(item)
    if "target" in out:
        out["target"] = at(out["target"])
    if out["opcode"] == "atom":
        out["operand"], out["category"] = image.atom((out["operand"], out["category"]))
    if out["opcode"] == "switch":
        out["selector"] = image.number(out["selector"])
        out["cases"] = [(value, at(target)) for value, target in out["cases"]]
        out["ranges"] = [(low, high, at(target)) for low, high, target in out["ranges"]]
    return out


def _leads_to(node: Node) -> list[Node]:
    """Every block ``node`` points at, in the order it does."""
    out = []

    def walk(value):
        if isinstance(value, Node):
            out.append(value)
        elif isinstance(value, dict):
            for item in value.values():
                walk(item)
        elif isinstance(value, (list, tuple)):
            for item in value:
                walk(item)
    walk(node.fields)
    return out


def link(image: Image, header: Node, form: container.Form = container.ARCH_8) -> bytes:
    """The image ``header`` leads to: each block placed once, in the order it is first
    pointed at, blocks that follow another directly behind it, and the whole sealed."""
    followers: dict[int, Node] = {}
    seen, order, waiting = {id(header)}, [], [header]
    while waiting:
        node = waiting.pop()
        order.append(node)
        for target in reversed(_leads_to(node)):
            if id(target) not in seen:
                seen.add(id(target))
                waiting.append(target)
    for node in order:
        if node.after is not None:
            if id(node.after) not in seen or id(node.after) in followers:
                raise ValueError(f"a {node.kind} has no block of its own to follow")
            followers[id(node.after)] = node

    def nowhere(target):
        return None if target is None else 0
    placed, cursor = [], form.origin
    for node in order:
        if node.after is not None:
            continue
        while node is not None:
            node.start = cursor
            cursor += len(container.encode(container.Block(
                cursor, node.kind, _resolved(image, node, nowhere)), form))
            placed.append(node)
            node = followers.get(id(node))
    if len(placed) != len(order):
        raise ValueError("a block follows itself")

    out = bytearray()
    for node in placed:
        fields = _resolved(image, node, lambda target: None if target is None else target.start)
        data = container.encode(container.Block(node.start, node.kind, fields), form)
        if node.start != form.origin + len(out):
            raise ValueError(f"the {node.kind} at {node.start:#x} moved while it was placed")
        out += data
    return form.seal(bytes(out))
