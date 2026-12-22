"""Java object serialisation (stream protocol 2), read and written byte for byte.

A Harmony 1000 configuration is Logitech's UI toolkit plus its data: every file under
`data/` but the IR and RF stores is an `ObjectOutputStream` of the toolkit's objects
(docs/harmony_1000/configuration.md). This module reads such a stream into plain Python
objects and writes them back. Reading then writing a stream Logitech's server made gives
the same bytes, which is the test that the writer writes what Java would.

What is kept to make that possible:

- **Identity.** Java writes an object, string or class descriptor once and refers back to it
  by handle after that. The reader returns the same Python object for every reference, and
  strings as `JString` (a `str` that keeps its own identity), so the writer emits a reference
  exactly where the stream had one. When building objects to write, reuse an object to have
  it referred to; equal but separate objects are written twice, as Java would.
- **Descriptors.** A `ClassDesc` keeps the class name, `serialVersionUID`, flags and field
  list as written. Field values are written in the descriptor's field order.
- **Block data.** Custom `writeObject`/`writeExternal` output is a mix of raw bytes and
  objects. The reader joins adjacent raw chunks into one `bytes`; the writer splits raw runs
  into chunks of at most 1024 bytes, which is how Java's stream buffers them.

Not supported, because no Harmony 1000 stream uses them: enums, proxy classes, exceptions
in the stream and `TC_RESET`.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field

MAGIC = 0xACED
VERSION = 5
BASE_HANDLE = 0x7E0000
MAX_BLOCK = 1024

TC_NULL = 0x70
TC_REFERENCE = 0x71
TC_CLASSDESC = 0x72
TC_OBJECT = 0x73
TC_STRING = 0x74
TC_ARRAY = 0x75
TC_CLASS = 0x76
TC_BLOCKDATA = 0x77
TC_ENDBLOCKDATA = 0x78
TC_BLOCKDATALONG = 0x7A
TC_LONGSTRING = 0x7C

SC_WRITE_METHOD = 0x01
SC_SERIALIZABLE = 0x02
SC_EXTERNALIZABLE = 0x04
SC_BLOCK_DATA = 0x08

PRIMITIVES = {"B": ">b", "C": ">H", "D": ">d", "F": ">f", "I": ">i", "J": ">q", "S": ">h",
              "Z": ">?"}


class JavaStreamError(ValueError):
    """The bytes are not a Java object stream this module can read."""


class JString(str):
    """A string from a stream. Unlike a plain `str` it is never shared by the interpreter,
    so two strings the stream wrote separately stay two objects."""

    __slots__ = ()


@dataclass(eq=False)
class Field:
    """One field of a class descriptor: its type code (`B C D F I J S Z L [`), name, and for
    an object or array field the JVM type string (`Ljava/lang/String;`)."""

    type: str
    name: str
    signature: str | None = None


@dataclass(eq=False)
class ClassDesc:
    name: str
    suid: int
    flags: int
    fields: list[Field] = field(default_factory=list)
    annotation: list = field(default_factory=list)
    superclass: ClassDesc | None = None

    def chain(self) -> list[ClassDesc]:
        """This class and its serialisable superclasses, top-most first: the order their
        data is written in."""
        out, desc = [], self
        while desc is not None:
            out.append(desc)
            desc = desc.superclass
        return out[::-1]

    @property
    def externalizable(self) -> bool:
        return bool(self.flags & SC_EXTERNALIZABLE)


@dataclass(eq=False)
class ClassData:
    """The part of an object one class in its chain wrote: the default field values, and,
    for a class with its own `writeObject`, what that wrote after them (`annotation`)."""

    values: dict = field(default_factory=dict)
    annotation: list | None = None


@dataclass(eq=False)
class JObject:
    desc: ClassDesc
    data: list[ClassData] = field(default_factory=list)
    external: list | None = None          # an Externalizable's writeExternal output

    @property
    def classname(self) -> str:
        return self.desc.name

    def values(self) -> dict:
        """Every class's field values in one mapping (a subclass's win)."""
        out: dict = {}
        for part in self.data:
            out.update(part.values)
        return out

    def custom(self) -> list:
        """What the object's own serialisation code wrote: `writeExternal`'s output, or
        every class's `writeObject` annotation in chain order."""
        if self.external is not None:
            return self.external
        return [item for part in self.data for item in (part.annotation or [])]


@dataclass(eq=False)
class JArray:
    desc: ClassDesc
    items: list | bytes = field(default_factory=list)

    @property
    def element(self) -> str:
        return self.desc.name[1]


@dataclass(eq=False)
class JClass:
    desc: ClassDesc


# -- modified UTF-8 (DataOutput.writeUTF) ---------------------------------------------------

def encode_mutf8(text: str) -> bytes:
    out = bytearray()
    for unit in _utf16_units(text):
        if 0x0001 <= unit <= 0x007F:
            out.append(unit)
        elif unit <= 0x07FF:
            out += bytes((0xC0 | (unit >> 6), 0x80 | (unit & 0x3F)))
        else:
            out += bytes((0xE0 | (unit >> 12), 0x80 | ((unit >> 6) & 0x3F), 0x80 | (unit & 0x3F)))
    return bytes(out)


def decode_mutf8(data: bytes) -> str:
    units, i, n = [], 0, len(data)
    while i < n:
        b = data[i]
        if b < 0x80:
            units.append(b)
            i += 1
        elif b >> 5 == 0b110 and i + 1 < n:
            units.append(((b & 0x1F) << 6) | (data[i + 1] & 0x3F))
            i += 2
        elif b >> 4 == 0b1110 and i + 2 < n:
            units.append(((b & 0x0F) << 12) | ((data[i + 1] & 0x3F) << 6) | (data[i + 2] & 0x3F))
            i += 3
        else:
            raise JavaStreamError(f"bad modified UTF-8 byte {b:#x} at {i}")
    return b"".join(u.to_bytes(2, "big") for u in units).decode("utf-16-be", "surrogatepass")


def _utf16_units(text: str):
    raw = text.encode("utf-16-be", "surrogatepass")
    for i in range(0, len(raw), 2):
        yield (raw[i] << 8) | raw[i + 1]


# -- reading ---------------------------------------------------------------------------------

class _Reader:
    def __init__(self, data: bytes):
        self.b, self.p, self.handles = data, 0, []

    def take(self, n: int) -> bytes:
        if n < 0 or self.p + n > len(self.b):
            raise JavaStreamError(f"stream ends inside an item at {self.p:#x}")
        out = self.b[self.p:self.p + n]
        self.p += n
        return out

    def u8(self) -> int:
        return self.take(1)[0]

    def unpack(self, fmt: str):
        return struct.unpack(fmt, self.take(struct.calcsize(fmt)))[0]

    def peek(self) -> int:
        if self.p >= len(self.b):
            raise JavaStreamError("stream ends where an item was expected")
        return self.b[self.p]

    def handle(self, value) -> int:
        self.handles.append(value)
        return len(self.handles) - 1

    def reference(self):
        index = self.unpack(">i") - BASE_HANDLE
        if not 0 <= index < len(self.handles):
            raise JavaStreamError(f"reference to unknown handle {index:#x}")
        return self.handles[index]

    def contents(self, until_end_block: bool) -> list:
        """Items up to TC_ENDBLOCKDATA (consumed) or the end of the stream, with adjacent
        block data joined."""
        out: list = []
        while True:
            if until_end_block:
                if self.peek() == TC_ENDBLOCKDATA:
                    self.p += 1
                    return out
            elif self.p >= len(self.b):
                return out
            tag = self.peek()
            if tag in (TC_BLOCKDATA, TC_BLOCKDATALONG):
                self.p += 1
                size = self.u8() if tag == TC_BLOCKDATA else self.unpack(">i")
                chunk = self.take(size)
                if out and isinstance(out[-1], bytes):
                    out[-1] += chunk
                else:
                    out.append(chunk)
            else:
                out.append(self.object())

    def object(self):
        tag = self.u8()
        if tag == TC_NULL:
            return None
        if tag == TC_REFERENCE:
            return self.reference()
        if tag in (TC_STRING, TC_LONGSTRING):
            size = self.unpack(">H" if tag == TC_STRING else ">q")
            index = self.handle(None)
            text = JString(decode_mutf8(self.take(size)))
            self.handles[index] = text
            return text
        if tag == TC_CLASSDESC:
            self.p -= 1
            return self.classdesc()
        if tag == TC_CLASS:
            value = JClass(self.classdesc())
            self.handle(value)
            return value
        if tag == TC_ARRAY:
            return self.array()
        if tag == TC_OBJECT:
            return self.new_object()
        raise JavaStreamError(f"unsupported stream item {tag:#04x} at {self.p - 1:#x}")

    def classdesc(self) -> ClassDesc | None:
        tag = self.u8()
        if tag == TC_NULL:
            return None
        if tag == TC_REFERENCE:
            desc = self.reference()
            if not isinstance(desc, ClassDesc):
                raise JavaStreamError("a class descriptor reference points at something else")
            return desc
        if tag != TC_CLASSDESC:
            raise JavaStreamError(f"expected a class descriptor, found {tag:#04x}")
        name = decode_mutf8(self.take(self.unpack(">H")))
        suid = self.unpack(">q")
        desc = ClassDesc(name, suid, 0)
        self.handle(desc)
        desc.flags = self.u8()
        for _ in range(self.unpack(">H")):
            code = chr(self.u8())
            fname = decode_mutf8(self.take(self.unpack(">H")))
            signature = self.object() if code in "L[" else None
            desc.fields.append(Field(code, fname, signature))
        desc.annotation = self.contents(until_end_block=True)
        desc.superclass = self.classdesc()
        return desc

    def primitive(self, code: str):
        return self.unpack(PRIMITIVES[code])

    def array(self) -> JArray:
        desc = self.classdesc()
        value = JArray(desc)
        self.handle(value)
        size = self.unpack(">i")
        code = desc.name[1]
        # every element takes at least a byte, so a count beyond what is left is corrupt
        if not 0 <= size <= len(self.b) - self.p:
            raise JavaStreamError(f"array of {size} elements at {self.p:#x} overruns the stream")
        if code == "B":
            value.items = self.take(size)
        elif code in "L[":
            value.items = [self.object() for _ in range(size)]
        else:
            value.items = [self.primitive(code) for _ in range(size)]
        return value

    def new_object(self) -> JObject:
        desc = self.classdesc()
        value = JObject(desc)
        self.handle(value)
        if desc.externalizable:
            if not desc.flags & SC_BLOCK_DATA:
                raise JavaStreamError(f"{desc.name}: protocol-1 externalizable data")
            value.external = self.contents(until_end_block=True)
            return value
        for cls in desc.chain():
            part = ClassData()
            for f in cls.fields:
                part.values[f.name] = (self.object() if f.type in "L["
                                       else self.primitive(f.type))
            if cls.flags & SC_WRITE_METHOD:
                part.annotation = self.contents(until_end_block=True)
            value.data.append(part)
        return value


def read(data: bytes) -> list:
    """The items of a whole stream: objects, and `bytes` for raw data written outside one."""
    return _items(_Reader(data))


def _items(reader: _Reader) -> list:
    data = reader.b
    if len(data) < 4 or reader.unpack(">H") != MAGIC or reader.unpack(">H") != VERSION:
        raise JavaStreamError("not a Java object stream (no AC ED 00 05)")
    return reader.contents(until_end_block=False)


def bare_class(name: str) -> str:
    """A class name of a stream or a class file as `a/b/C`: no array or type marks."""
    name = name.replace(".", "/")
    if name.startswith("["):
        name = name.lstrip("[")
        name = name[1:-1] if name.startswith("L") else ""
    return name


def class_names(data: bytes) -> list[str]:
    """Every class the one object of a stream needs to be read, as `a/b/C`."""
    reader = _Reader(data)
    items = _items(reader)
    if len(items) != 1 or isinstance(items[0], bytes):
        raise JavaStreamError(f"expected one object, found {len(items)} items")
    return list(dict.fromkeys(bare_class(value.name) for value in reader.handles
                              if isinstance(value, ClassDesc)))


def read_object(data: bytes):
    """The one object a stream holds."""
    items = read(data)
    if len(items) != 1 or isinstance(items[0], bytes):
        raise JavaStreamError(f"expected one object, found {len(items)} items")
    return items[0]


# -- writing ---------------------------------------------------------------------------------

class _Writer:
    def __init__(self):
        self.out = bytearray()
        self.handles: dict[int, int] = {}
        self.keep: list = []              # holds objects so their id() stays unique

    def pack(self, fmt: str, value) -> None:
        self.out += struct.pack(fmt, value)

    def utf(self, text: str) -> None:
        raw = encode_mutf8(text)
        if len(raw) > 0xFFFF:
            raise ValueError(f"name too long for writeUTF: {len(raw)} bytes")
        self.pack(">H", len(raw))
        self.out += raw

    def assign(self, value) -> None:
        self.handles[id(value)] = len(self.handles)
        self.keep.append(value)

    def referenced(self, value) -> bool:
        index = self.handles.get(id(value))
        if index is None:
            return False
        self.out.append(TC_REFERENCE)
        self.pack(">i", BASE_HANDLE + index)
        return True

    def contents(self, items: list) -> None:
        for item in items:
            if isinstance(item, (bytes, bytearray)):
                for start in range(0, len(item), MAX_BLOCK):
                    chunk = item[start:start + MAX_BLOCK]
                    if len(chunk) <= 0xFF:
                        self.out += bytes((TC_BLOCKDATA, len(chunk)))
                    else:
                        self.out.append(TC_BLOCKDATALONG)
                        self.pack(">i", len(chunk))
                    self.out += chunk
            else:
                self.object(item)

    def object(self, value) -> None:
        if value is None:
            self.out.append(TC_NULL)
        elif self.referenced(value):
            pass
        elif isinstance(value, str):
            raw = encode_mutf8(value)
            self.assign(value)
            if len(raw) <= 0xFFFF:
                self.out.append(TC_STRING)
                self.pack(">H", len(raw))
            else:
                self.out.append(TC_LONGSTRING)
                self.pack(">q", len(raw))
            self.out += raw
        elif isinstance(value, ClassDesc):
            self.classdesc(value)
        elif isinstance(value, JClass):
            self.out.append(TC_CLASS)
            self.classdesc(value.desc)
            self.assign(value)
        elif isinstance(value, JArray):
            self.array(value)
        elif isinstance(value, JObject):
            self.new_object(value)
        else:
            raise TypeError(f"cannot write {type(value).__name__} into a Java stream")

    def classdesc(self, desc: ClassDesc | None) -> None:
        if desc is None:
            self.out.append(TC_NULL)
            return
        if self.referenced(desc):
            return
        self.out.append(TC_CLASSDESC)
        self.utf(desc.name)
        self.pack(">q", desc.suid)
        self.assign(desc)
        self.out.append(desc.flags)
        self.pack(">H", len(desc.fields))
        for f in desc.fields:
            self.out.append(ord(f.type))
            self.utf(f.name)
            if f.type in "L[":
                self.object(f.signature)
        self.contents(desc.annotation)
        self.out.append(TC_ENDBLOCKDATA)
        self.classdesc(desc.superclass)

    def primitive(self, code: str, value) -> None:
        self.pack(PRIMITIVES[code], value)

    def array(self, value: JArray) -> None:
        self.out.append(TC_ARRAY)
        self.classdesc(value.desc)
        self.assign(value)
        self.pack(">i", len(value.items))
        code = value.element
        if code == "B":
            self.out += bytes(value.items) if isinstance(value.items, (bytes, bytearray)) \
                else struct.pack(f">{len(value.items)}b", *value.items)
        elif code in "L[":
            for item in value.items:
                self.object(item)
        else:
            for item in value.items:
                self.primitive(code, item)

    def new_object(self, value: JObject) -> None:
        desc = value.desc
        self.out.append(TC_OBJECT)
        self.classdesc(desc)
        self.assign(value)
        if desc.externalizable:
            self.contents(value.external or [])
            self.out.append(TC_ENDBLOCKDATA)
            return
        chain = desc.chain()
        if len(value.data) != len(chain):
            raise ValueError(f"{desc.name}: {len(value.data)} class data parts for a chain "
                             f"of {len(chain)}")
        for cls, part in zip(chain, value.data):
            for f in cls.fields:
                if f.name not in part.values:
                    raise ValueError(f"{cls.name}: no value for field {f.name!r}")
                item = part.values[f.name]
                if f.type in "L[":
                    self.object(item)
                else:
                    self.primitive(f.type, item)
            if cls.flags & SC_WRITE_METHOD:
                self.contents(part.annotation or [])
                self.out.append(TC_ENDBLOCKDATA)


def write(items: list) -> bytes:
    """A whole stream holding `items` (objects, and `bytes` for raw data)."""
    writer = _Writer()
    writer.pack(">H", MAGIC)
    writer.pack(">H", VERSION)
    writer.contents(items)
    return bytes(writer.out)


def write_object(value) -> bytes:
    return write([value])
