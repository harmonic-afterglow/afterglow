"""What takes the space on a 900 or 1100, owner by owner (space_detail.py).

Each of the three measures (backend.space_used) is split exactly:

- **memory**: every term of the count (ui_memory.py) is a sum over the top-level elements
  of UserConfiguration.xml, so each Device and Activity element is its owner's, and inside
  it each child (screen buttons, favourites, commands...) is a sub-part. The element's
  own part ("itself") is what is left, so the sub-parts always add up.
- **zip** and **unpacked**: a picture is the owner's whose XML names it, or Shared when
  several do; the XML file is split by each owner's share of its bytes (deflate cannot be
  split exactly, but the shares add up to the file); the other files are named rows.

An activity's pictures (its favourites' logos, its own icon) are in the activity's number
in all three measures: in memory as the few count units their names take, in the file
measures as the pictures themselves.
"""
from __future__ import annotations

import io
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path, PurePosixPath

from ...i18n import later, tr, translated
from ... import ezhex
from ...space_detail import (ACTIVITY, DEVICE, FIXED, OTHER, PART, Part, owner_name,
                             shared_rows, tell_users)
from . import ui_memory as U

XML = "userconfig/UserConfiguration.xml"
SUB_NAMES = {
    "ControlGroup": later("Screen buttons"), "ChannelList": later("Favourites"),
    "Icon": later("Its icon"), "Label": later("Its name"), "Background": later("Background"),
    "SlideShow": later("Slide show"), "ActionList": later("Sequences"),
    "Properties": later("Settings"), "Power": later("Power"),
    "States": later("Inputs and states"), "Numeric": later("Number keys"),
    "EnterActions": later("Start sequence"), "LeaveActions": later("End sequence"),
    "Property": later("Settings"), "Commands": later("Commands"),
    "Role": later("Roles (which device does what)")}
ITSELF = later("Itself (name, type, ids, its place in the lists)")
PLAYED = later("What each command plays, pressed and held (its sequences)")
OFF_STEP = later("Its step in the Off activity (powering it off)")
FILES = {"userconfig/ActionLists.xml": later("All sequences (one file, ActionLists.xml)"),
         "userconfig/IrProto.bin": later("IR codes of all devices (IrProto.bin, SsIr.bin)"),
         "userconfig/SsIr.bin": later("IR codes of all devices (IrProto.bin, SsIr.bin)")}


def space_breakdown(project: dict, profile, build):
    artifact = build(project)
    payload = ezhex.read(Path(artifact).read_bytes()).payload
    model = next((m.get("count", "900") for m in (profile.space or {}).get("measures", ())
                  if m.get("id") == "memory"), "900")
    return artifact, split(payload, project, model)


def split(payload: bytes, project: dict, model: str = "900") -> dict:
    archive = zipfile.ZipFile(io.BytesIO(payload))
    xml = archive.read(XML)
    root = ET.fromstring(xml)
    owners = _owners(root, project)
    return {"memory": _memory(root, owners, model),
            "zip": _files(archive, root, owners, "zip", len(payload)),
            "unpacked": _files(archive, root, owners, "unpacked", None)}


# --- who owns each top-level element ------------------------------------------------

def _owners(root, project) -> dict:
    """{element: (key, name)} for every top-level Device and Activity the project made;
    anything else (the Off activity, the remote's own) is the configuration's.

    The builder writes them in the project's order, renumbering ids the remote cannot
    use (assemble._numbers), so they are matched by place, or by id if the counts differ.
    """
    out = {}
    for kind, tag, specs in ((DEVICE, "Device", project.get("devices") or ()),
                             (ACTIVITY, "Activity", project.get("activities") or ())):
        elements = [c for c in root if c.tag == tag
                    and (c.findtext("Id") or "").strip() != "-1"]
        if len(elements) == len(specs):
            pairs = zip(elements, specs)
        else:
            by_id = {str(spec.get("id")): spec for spec in specs}
            pairs = [(e, by_id[(e.findtext("Id") or "").strip()]) for e in elements
                     if (e.findtext("Id") or "").strip() in by_id]
        for element, spec in pairs:
            key = (kind, str(spec.get("id")))
            out[element] = (key, owner_name(kind, spec.get("label") or str(spec.get("id"))))
    return out


# --- memory ---------------------------------------------------------------------------

def _value(model, dom, kept, objects, device=0, activity=0) -> int:
    if model == "nodes":
        return dom
    if model == "1100":
        return dom + 5 * objects + 250 * device + 125 * activity
    return dom + 2 * kept + 2 * objects


def _element_objects(c, rules) -> int:
    """ui_memory._objects for one top-level element."""
    if c.tag not in rules:
        return 0
    n = 1 if c.tag != "Properties" else U.HASHMAP
    for s in c:
        if s.tag not in rules[c.tag] and c.tag != "Properties":
            continue
        if s.tag == "Presentation":
            n += U._pres_objects(s)
        elif s.tag == "Properties":
            n += U.HASHMAP
        elif s.tag == "Power" and c.tag == "Activity":
            n += 1
    roles = c.findall("Role") if c.tag == "Activity" else []
    if roles:
        n += U.HASHMAP + len(roles)
        for r in roles:
            for s in r.findall("Presentation"):
                n += U._pres_objects(s)
    return n


def _element_value(c, rules, model) -> int:
    kept = U._kept(c, rules[c.tag]) if c.tag in rules else 0
    return _value(model, U._dom(c), kept, _element_objects(c, rules),
                  c.tag == "Device", c.tag == "Activity")


def _rule(rule, tag):
    if not isinstance(rule, dict):
        return "skip"
    return rule.get(tag, rule.get("*", "skip"))


def _sub_parts(c, rules, model) -> dict:
    """{sub-part name: count} inside one Device or Activity element."""
    out: dict = {}
    rule = rules.get(c.tag, {})

    def add(name, n):
        if n:
            out[name] = out.get(name, 0) + n
    for s in c:
        sub_rule = _rule(rule, s.tag)
        if s.tag == "Presentation":
            for p in s:
                prule = _rule(sub_rule, p.tag)
                kept = U._kept(p, prule) if prule != "skip" else 0
                if p.tag == "ControlGroup":
                    buttons = p.findall("Button")
                    objects = 1 + U.HASHMAP + 1 + len(buttons) + (
                        1 if any(b.find("Position") is not None for b in buttons) else 0)
                elif p.tag == "ChannelList":
                    channels = p.findall("Channel")
                    slots = [int(x.findtext("Slot") or 0) for x in channels]
                    objects = 1 + max(len(channels), max(slots or [0]))
                elif p.tag == "SlideShow":
                    objects = 2 + U.HASHMAP
                else:
                    objects = 0
                add(SUB_NAMES.get(p.tag, p.tag), _value(model, U._dom(p), kept, objects))
        elif s.tag == "Role":
            objects = 1 + sum(U._pres_objects(x) for x in s.findall("Presentation"))
            kept = U._kept(s, sub_rule) if sub_rule != "skip" else 0
            add(SUB_NAMES["Role"], _value(model, U._dom(s), kept, objects))
        elif s.tag in SUB_NAMES:
            kept = U._kept(s, sub_rule) if sub_rule != "skip" else 0
            objects = (U.HASHMAP if s.tag == "Properties" and sub_rule != "skip"
                       else 1 if s.tag == "Power" and sub_rule != "skip" else 0)
            add(SUB_NAMES[s.tag], _value(model, U._dom(s), kept, objects))
    return out


def _picture_names_cost(c, model) -> int:
    """What the pictures' names in an element add to the count: each <Image> is kept as
    text by the 900's reader."""
    total = 0
    for image in c.iter("Image"):
        total += _value(model, U._dom(image), U._kept(image, None), 0)
    return total


def _extras(root, owners) -> dict:
    """{owner element: [elements elsewhere in the file that are its]}: what grows with a
    device though it sits outside its Device element - its command sequences (the 1100's
    top-level ActionList elements, "<device id>_<command>_<press or hold>") and its
    step in the Off activity (the Action that powers it off, and its Power/Off entry).
    Left under Fixed, they made Fixed grow with every device."""
    # devices only: what is matched here names a device (an ActionList's prefix, the
    # Off activity's DeviceId and Power/Off), and an activity with the same number must
    # never be taken for it
    by_id = {(c.findtext("Id") or "").strip(): c for c in owners if c.tag == "Device"}
    out: dict = {}
    for c in root:
        if c.tag == "ActionList":
            owner = by_id.get((c.get("name") or "").split("_")[0])
            if owner is not None:
                out.setdefault(owner, []).append(c)
        elif c.tag == "Activity" and c not in owners:          # the Off activity
            for action in c.iterfind("EnterActions/Action"):
                found = action.find("Operation/Parameter[@name='DeviceId']")
                owner = by_id.get((found.text or "").strip()) if found is not None else None
                if owner is not None:
                    out.setdefault(owner, []).append(action)
            for off in c.iterfind("Power/Off"):
                owner = by_id.get((off.text or "").strip())
                if owner is not None:
                    out.setdefault(owner, []).append(off)
    return out


def _extra_groups(found) -> list:
    """(row name, elements) for an owner's elements outside its own."""
    played = [x for x in found if x.tag == "ActionList"]
    off = [x for x in found if x.tag != "ActionList"]
    return [(label, xs) for label, xs in ((PLAYED, played), (OFF_STEP, off)) if xs]


def _inside(element) -> set:
    return {id(x) for x in element.iter()}


def _bytes(element) -> int:
    """An element's bytes in the file, without the text after it."""
    return len(ET.tostring(element, encoding="unicode").encode()) - len(
        (element.tail or "").encode())


def _memory(root, owners, model) -> list:
    rules = U.RULES_1100 if model == "1100" else U.RULES
    own = 1 + sum(1 for t in (root.text, *[c.tail for c in root]) if U._has_text(t))
    fixed = [Part(tr("The configuration's own lists"), _value(model, own, 1, 1 + 2 * U.HASHMAP))]
    parts = []
    extras = _extras(root, owners)
    theirs = {id(x) for found in extras.values() for x in found}
    for c in root:
        value = _element_value(c, rules, model)
        if id(c) in theirs:
            continue                          # a device's sequences: counted with it
        if c in owners:
            key, name = owners[c]
            subs = _sub_parts(c, rules, model)
            children = [Part(translated(n), v) for n, v in subs.items()]
            children.append(Part(translated(ITSELF), value - sum(subs.values())))
            for label, found in _extra_groups(extras.get(c, [])):
                n = sum(_value(model, U._dom(x), 0, 0) for x in found)
                children.append(Part(translated(label), n))
                value += n
            pictures = _picture_names_cost(c, model)
            parts.append(Part(name, value, key[0], key=key, children=children,
                              pictures=pictures))
        elif c.tag in ("User", "Controller", "Properties"):
            fixed.append(Part(tr("The remote's and its owner's settings"), value))
        elif c.tag == "Activity":
            inside = _inside(c)                # once per Off activity, not per step
            steps = sum(_value(model, U._dom(x), 0, 0) for found in extras.values()
                        for x in found if id(x) in inside)
            fixed.append(Part(tr("The Off activity every configuration has"),
                              value - steps))
        else:
            fixed.append(Part(tr("{name} list", name=c.tag), value))
    return parts + [_fixed(fixed)]


def _fixed(children) -> Part:
    merged: dict = {}
    for c in children:
        merged[c.name] = merged.get(c.name, 0) + c.size
    return Part(tr("Fixed: every configuration carries it"), sum(merged.values()), FIXED,
                children=[Part(n, v) for n, v in merged.items() if v],
                note=tr("What any configuration for this remote takes, whatever it holds."))


# --- zip and unpacked -------------------------------------------------------------------

def _zip_cost(info) -> int:
    """A file's bytes in the archive: its data, local header and directory entry."""
    name = len(info.filename.encode())
    return info.compress_size + 30 + name + len(info.extra) + 46 + name \
        + len(info.comment)


def _unpacked_cost(info) -> int:
    return -(-info.file_size // 1024) * 1024 + 1024


def _files(archive, root, owners, measure, whole) -> list:
    cost = _zip_cost if measure == "zip" else _unpacked_cost
    infos = [i for i in archive.infolist() if not i.is_dir()]
    names = {key: name for key, name in owners.values()}
    texts = {element: ET.tostring(element, encoding="unicode") for element in owners}
    # pictures: by the owners whose XML names them
    owned: dict = {}            # key -> [Part]
    shared: dict = {}
    fixed: list = []
    other: dict = {}
    for info in infos:
        name = info.filename
        if "/image/" in name:
            base = PurePosixPath(name).name
            users = [element for element, text in texts.items() if base in text]
            label = _describe(users, base)
            n = cost(info)
            keys = frozenset(owners[e][0] for e in users)
            if not keys:
                fixed.append(Part(tr("Pictures no device or activity names"), n, pictures=n))
            elif len(keys) == 1:
                (key,) = keys
                owned.setdefault(key, []).append(Part(label, n, pictures=n,
                                                      note=tr("The picture file {file}.",
                                                              file=base)))
            else:
                shared[(label, keys)] = shared.get((label, keys), 0) + n
        elif name == XML:
            continue
        elif name in FILES:
            other[FILES[name]] = other.get(FILES[name], 0) + cost(info)
        else:
            fixed.append(Part(tr("Files every configuration carries"), cost(info)))
    # the settings file: each owner's share of its bytes
    xml_info = archive.getinfo(XML)
    extras = _extras(root, owners)
    shares = _shares(cost(xml_info), {e: len(t.encode()) + sum(_bytes(x) for x in
                                                               extras.get(e, ()))
                                      for e, t in texts.items()},
                     len(archive.read(XML)))
    parts = []
    for element, (key, title) in owners.items():
        pictures = owned.get(key, [])
        xml_part = Part(tr("What it adds to the settings file (UserConfiguration.xml)"),
                        shares[element])
        children = [xml_part] + pictures
        picture_bytes = sum(p.size for p in pictures)
        parts.append(Part(title, sum(c.size for c in children), key[0], key=key,
                          children=children, pictures=picture_bytes))
    fixed.append(Part(tr("The settings file's own part (the remote, its owner, the Off "
                         "activity)"), shares[None]))
    rows = parts + [_fixed(fixed)]
    rows += [Part(translated(n), v, OTHER, note=tr("Belongs to no one device or activity."))
             for n, v in other.items()]
    common = shared_rows(shared, names)
    if common is not None:
        rows.append(common)
        tell_users(parts, shared, names)
    if whole is not None:           # the archive's own directory end and header extras
        rows.append(Part(tr("The file's directory and headers"), whole - sum(r.size
                                                                         for r in rows),
                         OTHER, note=tr("The zip file's own bookkeeping.")))
    return rows


def _describe(users, base) -> str:
    """A picture as the owner knows it: the favourite's station, else its file name."""
    for element in users:
        for channel in element.iter("Channel"):
            if (channel.findtext("Image") or "").strip() == base:
                station = (channel.findtext("Station") or "").strip()
                if station:
                    return tr("{station} logo", station=station)
    return tr("Picture {name}", name=base)


def _shares(total: int, weights: dict, whole: int) -> dict:
    """`total` split by each element's bytes of the file (`whole`), the rest to None;
    rounded so the shares add up to `total` exactly (largest remainders)."""
    exact = {e: total * w / whole for e, w in weights.items()}
    exact[None] = total - sum(exact.values())
    floors = {e: int(v) for e, v in exact.items()}
    left = total - sum(floors.values())
    for e in sorted(exact, key=lambda e: exact[e] - floors[e], reverse=True)[:left]:
        floors[e] += 1
    return floors


__all__ = ["space_breakdown", "split", "PART"]
