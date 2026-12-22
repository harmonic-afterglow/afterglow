"""The toolkit's action model, read from and built into Java-serialised objects.

An `action.Action` is `(instruction, target, operands)`: the target is a subsystem, the
instruction one of its operations, the operands an `Object[]` (Integers, Strings, nested
actions, state variables, binding lists). An `action.ActionList` runs its actions in order.
A `binding.Binding` pairs a `dispatcher.Event` (a name and an optional value) with an
action. docs/harmony_1000/configuration.md has the subsystem table.
"""

from __future__ import annotations

from dataclasses import dataclass

from . import jser

TK = "com.logitech.harmony.remoteuitoolkit."

# subsystem id -> (name, {instruction: name})
SUBSYSTEMS = {
    0: ("Menu", {0: "changeMenu", 1: "setPage", 2: "deltaPage", 3: "pushMenu", 4: "popMenu",
                 5: "drawMenu", 6: "selectItem", 7: "setField", 8: "displayPopup",
                 9: "dismissPopup", 10: "switchScreen", 11: "savePressedButton",
                 12: "releasePressedButton", 13: "unbufferedChangeMenu"}),
    2: ("Command", {0: "startConfiguration", 1: "eventProcessingFinished"}),
    3: ("Decoder", {0: "processValue", 1: "doAction"}),
    4: ("DeviceController", {0: "forwardAction"}),
    6: ("Infrared", {0: "send", 1: "delay", 2: "flush", 3: "stop"}),
    7: ("InfraredCapture", {0: "start"}),
    8: ("Logging", {0: "writeWordValue", 1: "writeFromState", 2: "doAction"}),
    9: ("Lookup", {0: "fromState", 1: "accumulator"}),
    10: ("Numeric", {0: "sendFromAccumulator", 1: "sendNumericInstruction"}),
    11: ("Processor", {1: "setAccumulator", 2: "mathExpr", 3: "setMode", 4: "reenterMode",
                       5: "pushBinding", 6: "removeBinding", 7: "setPowerManagementBinding",
                       8: "noop", 9: "beep", 10: "componentControl", 11: "changeLightMode"}),
    12: ("Ram", {0: "setToByteConstant", 1: "setFromByteConstant", 2: "setFromWordConstant"}),
    13: ("RF", {0: "send"}),
    14: ("State", {0: "increment", 1: "decrement", 2: "setToConstant", 3: "setFromConstant",
                   4: "forceNextTransition", 5: "setField", 6: "setValue", 7: "forceValue",
                   8: "evaluate"}),
    15: ("TimedAction", {0: "queue", 1: "cancel", 2: "cancelAll"}),
    16: ("Zwave", {0: "executeOperation", 2: "setNodeIdToConstant", 3: "getNodeIdList"}),
    17: ("ActionList", {0: "perform"}),
    18: ("Field", {0: "handleEvent", 1: "register", 2: "unregister", 3: "evaluate"}),
    19: ("Event", {0: "process"}),
    20: ("SystemProperties", {0: "setProperty"}),
    21: ("Environment", {0: "changeLightMode", 1: "setAwake"}),
}
BY_NAME = {f"{name}.{op}": (target, instruction) for target, (name, ops) in SUBSYSTEMS.items()
           for instruction, op in ops.items()}


def short(classname: str) -> str:
    return classname[len(TK):] if classname.startswith(TK) else classname


def is_a(value, name: str) -> bool:
    """Whether `value` is a JObject of toolkit class `name` (e.g. "action.Action")."""
    return isinstance(value, jser.JObject) and value.classname == TK + name


# -- reading ---------------------------------------------------------------------------------

@dataclass
class Act:
    target: int
    instruction: int
    operands: list

    @property
    def name(self) -> str:
        sub, ops = SUBSYSTEMS.get(self.target, (f"ss{self.target}", {}))
        return f"{sub}.{ops.get(self.instruction, f'i{self.instruction}')}"


def action(value: jser.JObject) -> Act:
    raw, operands = value.external[0], value.external[1]
    instruction = int.from_bytes(raw[0:4], "big", signed=True)
    target = int.from_bytes(raw[4:8], "big", signed=True)
    items = operands.items if isinstance(operands, jser.JArray) else []
    return Act(target, instruction, list(items))


def action_list(value: jser.JObject) -> list:
    """The actions an ActionList runs, in order."""
    array_list = value.external[0]
    return [item for item in array_list.custom() if isinstance(item, jser.JObject)]


def event(value: jser.JObject) -> tuple[str, object]:
    """(name, value) of a dispatcher.Event."""
    raw = value.external[0]
    size = int.from_bytes(raw[0:2], "big")
    name = jser.decode_mutf8(raw[2:2 + size])
    rest = value.external[1:]
    return name, rest[0] if rest else None


def binding(value: jser.JObject) -> tuple:
    """(event, action) of a binding.Binding."""
    objects = [item for item in value.external if not isinstance(item, bytes)]
    return objects[0], objects[1]


def binding_list(value: jser.JObject) -> list:
    """The bindings in a BindingList (a HashMap of event to binding)."""
    return [item for item in value.custom()
            if is_a(item, "binding.Binding")]


def describe(value, depth: int = 0) -> str:
    """A one-line reading of an action, list, event or operand, for people."""
    if depth > 6:
        return "..."
    if value is None:
        return "null"
    if isinstance(value, jser.JObject):
        name = value.classname
        if name in ("java.lang.Integer", "java.lang.Short", "java.lang.Byte",
                    "java.lang.Long", "java.lang.Boolean"):
            return repr(value.values()["value"])
        if is_a(value, "action.Action"):
            a = action(value)
            return f"{a.name}({', '.join(describe(o, depth + 1) for o in a.operands)})"
        if is_a(value, "action.ActionList"):
            return "{" + "; ".join(describe(a, depth + 1) for a in action_list(value)) + "}"
        if is_a(value, "dispatcher.Event"):
            n, v = event(value)
            return n if v is None else f"{n}={describe(v, depth + 1)}"
        if is_a(value, "state.StateVariable"):
            return "$" + str(value.values()["m_name"])
        if is_a(value, "base.Activity"):
            return "<Activity>"
        return f"<{short(name)}>"
    if isinstance(value, jser.JArray):
        return "[" + ", ".join(describe(i, depth + 1) for i in value.items) + "]"
    if isinstance(value, str):
        return repr(str(value))
    return repr(value)


def walk(root):
    """Every object reachable from `root`, once each."""
    seen, stack = set(), [root]
    while stack:
        value = stack.pop()
        if id(value) in seen:
            continue
        seen.add(id(value))
        if isinstance(value, jser.JObject):
            yield value
            for part in value.data:
                stack.extend(part.values.values())
                stack.extend(part.annotation or [])
            stack.extend(value.external or [])
        elif isinstance(value, jser.JArray) and not isinstance(value.items, (bytes, bytearray)):
            stack.extend(value.items)


# -- building --------------------------------------------------------------------------------

class Kit:
    """Builds toolkit objects with the class descriptors of a template configuration.

    Java checks each descriptor against the class on the remote (name, serialVersionUID,
    fields), so new objects reuse the descriptors Logitech's own streams carry rather than
    descriptors made up here. `Kit.collect(objects...)` gathers them from template objects.
    """

    def __init__(self):
        self.descs: dict[str, jser.ClassDesc] = {}

    @classmethod
    def collect(cls, *roots) -> "Kit":
        kit = cls()
        for root in roots:
            kit.add(root)
        return kit

    def add(self, root) -> None:
        stack, seen = [root], set()
        while stack:
            value = stack.pop()
            if id(value) in seen:
                continue
            seen.add(id(value))
            desc = getattr(value, "desc", None)
            while isinstance(desc, jser.ClassDesc):
                self.descs.setdefault(desc.name, desc)
                desc = desc.superclass
            if isinstance(value, jser.JObject):
                for part in value.data:
                    stack.extend(part.values.values())
                    stack.extend(part.annotation or [])
                stack.extend(value.external or [])
            elif isinstance(value, jser.JArray) and not isinstance(value.items,
                                                                    (bytes, bytearray)):
                stack.extend(value.items)

    def desc(self, name: str) -> jser.ClassDesc:
        full = name if name.startswith(("java.", "[", TK)) else TK + name
        try:
            return self.descs[full]
        except KeyError:
            raise KeyError(f"the template has no class {full}") from None

    # plain Java values
    def integer(self, value: int) -> jser.JObject:
        desc = self.desc("java.lang.Integer")
        return jser.JObject(desc, [jser.ClassData({}, None), jser.ClassData({"value": value})])

    def objects(self, items) -> jser.JArray:
        return jser.JArray(self.desc("[Ljava.lang.Object;"), list(items))

    def array_list(self, items) -> jser.JObject:
        items = list(items)
        size = len(items).to_bytes(4, "big")
        return jser.JObject(self.desc("java.util.ArrayList"),
                            [jser.ClassData({"size": len(items)}, [size] + items)])

    def hash_map(self, classname: str, pairs, extra: dict | None = None) -> jser.JObject:
        """A HashMap (or subclass) holding `pairs`, as Java 1.6 writes one: load factor,
        threshold, then capacity and size and the entries."""
        pairs = list(pairs)
        capacity = 16
        while len(pairs) > capacity * 0.75:
            capacity *= 2
        desc = self.desc(classname)
        parts = []
        for cls in desc.chain():
            if cls.name == "java.util.HashMap":
                body = [capacity.to_bytes(4, "big") + len(pairs).to_bytes(4, "big")]
                for key, value in pairs:
                    body += [key, value]
                parts.append(jser.ClassData({"loadFactor": 0.75,
                                             "threshold": int(capacity * 0.75)}, body))
            else:
                values = dict((extra or {}).get(cls.name, {}))
                parts.append(jser.ClassData(values, [] if cls.flags & jser.SC_WRITE_METHOD
                                            else None))
        return jser.JObject(desc, parts)

    # the action model
    def action(self, name: str, *operands) -> jser.JObject:
        target, instruction = BY_NAME[name]
        raw = instruction.to_bytes(4, "big", signed=True) + target.to_bytes(4, "big",
                                                                              signed=True)
        return jser.JObject(self.desc("action.Action"),
                            external=[raw, self.objects(self.operand(o) for o in operands)])

    def operand(self, value):
        if isinstance(value, bool) or value is None:
            return value
        if isinstance(value, int):
            return self.integer(value)
        if isinstance(value, str) and not isinstance(value, jser.JString):
            return jser.JString(value)
        return value

    def action_list(self, actions) -> jser.JObject:
        return jser.JObject(self.desc("action.ActionList"),
                            external=[self.array_list(actions)])

    def event(self, name: str, value=None) -> jser.JObject:
        raw = jser.encode_mutf8(name)
        return jser.JObject(self.desc("dispatcher.Event"),
                            external=[len(raw).to_bytes(2, "big") + raw, self.operand(value)])

    def binding(self, event: jser.JObject, action: jser.JObject,
                override: bool = True) -> jser.JObject:
        return jser.JObject(self.desc("binding.Binding"),
                            external=[event, action, bytes([1 if override else 0])])

    def binding_list(self, bindings) -> jser.JObject:
        pairs = [(binding(b)[0], b) for b in bindings]
        return self.hash_map(TK + "binding.bindinglist.BindingList", pairs)

    def activity(self, startup, leave, reenter, bindings) -> jser.JObject:
        return jser.JObject(self.desc("base.Activity"),
                            external=[startup, leave, reenter, self.binding_list(bindings)])

    def state_variable(self, name: str, uid: bytes, minimum: int, maximum: int,
                       transitions: dict, current: int = 0,
                       remember: bool = True) -> jser.JObject:
        """A state variable. `transitions` maps (from, to) to the action that moves it; from
        65534 means any value, the same included. Keys are written "name::from::to", and
        `m_keys` maps each lower-cased key to it, as the toolkit's CaseInsensitiveHashMap
        keeps them."""
        keys = {pair: jser.JString(f"{name}::{pair[0]}::{pair[1]}") for pair in transitions}
        mapping = self.hash_map(
            TK + "collections.CaseInsensitiveHashMap",
            [(keys[pair], action) for pair, action in transitions.items()],
            extra={TK + "collections.CaseInsensitiveHashMap": {
                "m_keys": self.hash_map("java.util.HashMap", [
                    (jser.JString(key.lower()), key) for key in keys.values()])}})
        uid_array = jser.JArray(self.desc("[B"), bytes(uid))
        values = {"m_currentValue": current, "m_maxVal": maximum, "m_minVal": minimum,
                  "m_remember": remember, "m_name": jser.JString(name),
                  "m_transitions": mapping, "m_uid": uid_array}
        return jser.JObject(self.desc("state.StateVariable"), [jser.ClassData(values, None)])


# -- editing object graphs ---------------------------------------------------------------------

def children(value):
    """The values `value` holds directly, in order."""
    if isinstance(value, jser.JObject):
        for part in value.data:
            yield from part.values.values()
            yield from part.annotation or []
        yield from value.external or []
    elif isinstance(value, jser.JArray) and not isinstance(value.items, (bytes, bytearray)):
        yield from value.items


def clone(value, memo: dict | None = None, keep=lambda value: False):
    """A deep copy of an object graph: new objects and arrays, sharing kept where the
    original shares, class descriptors and strings shared (they cannot change). An object
    `keep` says yes to is not copied but referred to - a state variable, which the remote
    resolves by name anyway."""
    memo = {} if memo is None else memo
    if not isinstance(value, (jser.JObject, jser.JArray)):
        return value
    if id(value) in memo:
        return memo[id(value)]
    if keep(value):
        memo[id(value)] = value
        return value
    if isinstance(value, jser.JArray):
        if isinstance(value.items, (bytes, bytearray)):
            out = jser.JArray(value.desc, bytes(value.items))
            memo[id(value)] = out
            return out
        out = jser.JArray(value.desc, [])
        memo[id(value)] = out
        out.items = [clone(item, memo, keep) for item in value.items]
        return out
    out = jser.JObject(value.desc, [], None)
    memo[id(value)] = out
    out.data = [jser.ClassData({k: clone(v, memo, keep) for k, v in part.values.items()},
                               None if part.annotation is None else
                               [clone(v, memo, keep) for v in part.annotation])
                for part in value.data]
    if value.external is not None:
        out.external = [clone(v, memo, keep) for v in value.external]
    return out


def substitute(root, swap) -> None:
    """Replace, everywhere under `root`, each value `swap(value)` gives another for (it
    returns the value itself to leave it). Every reference to a replaced object changes,
    and what replaces it is not searched again."""
    seen = set()
    stack = [root]

    def fix(value):
        new = swap(value)
        if new is not value:
            return new, False
        return value, True

    while stack:
        value = stack.pop()
        if id(value) in seen:
            continue
        seen.add(id(value))
        if isinstance(value, jser.JObject):
            containers = [part.values for part in value.data]
            lists = [part.annotation for part in value.data if part.annotation is not None]
            if value.external is not None:
                lists.append(value.external)
        elif isinstance(value, jser.JArray) and not isinstance(value.items,
                                                                (bytes, bytearray)):
            containers, lists = [], [value.items]
        else:
            continue
        for mapping in containers:
            for key, item in mapping.items():
                item, walk = fix(item)
                mapping[key] = item
                if walk:
                    stack.append(item)
        for items in lists:
            for index, item in enumerate(items):
                item, walk = fix(item)
                items[index] = item
                if walk:
                    stack.append(item)


def strings(root):
    """Every string under `root`: string values and the text of raw data (names written
    with writeUTF), for checking what a stream says."""
    for value in walk_all(root):
        if isinstance(value, str):
            yield value
        elif isinstance(value, (bytes, bytearray)) and len(value) > 2:
            size = int.from_bytes(value[:2], "big")
            if size == len(value) - 2:
                try:
                    yield jser.decode_mutf8(value[2:])
                except (UnicodeDecodeError, ValueError):
                    pass


def walk_all(root):
    """Every value under `root`, objects once each, plain values as often as they occur."""
    seen, stack = set(), [root]
    while stack:
        value = stack.pop()
        if isinstance(value, (jser.JObject, jser.JArray)):
            if id(value) in seen:
                continue
            seen.add(id(value))
            yield value
            stack.extend(children(value))
        else:
            yield value


# -- reading a few more of the toolkit's objects --------------------------------------------------

def state_name(value) -> str | None:
    return str(value.values()["m_name"]) if is_a(value, "state.StateVariable") else None


def lookup_table(value) -> list:
    """[(key, value)] of an ActionLookupTable's exact matches."""
    items = value.values()["m_exactMatches"].custom()[1:]
    return [(items[i], items[i + 1]) for i in range(0, len(items), 2)]


def integer_value(value) -> int | None:
    if isinstance(value, jser.JObject) and value.classname == "java.lang.Integer":
        return value.values()["value"]
    return None
