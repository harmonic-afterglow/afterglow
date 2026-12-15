"""How much memory the Harmony 900's and 1100's screen program needs for a configuration.

The 900 and 1100 run their screens in Flash Lite, which reads UserConfiguration.xml into
a DOM and then copies what it shows into ActionScript objects. Ten hardware points on the
900 put the limit where that heap fills; it is not the file's size. Ported from the
research tool `afterglow-research/900-ui-memory/measure.py` (reports `report-2-many-
devices.md` for the 900, `report-3-1100.md` for the 1100), keeping its counting rules:

- **dom**: elements plus non-whitespace text nodes - the XMLNodes Flash builds
  (ignoreWhite drops whitespace-only text);
- **kept**: the nodes `ObjectLoader.as` copies out, by its own rules (`RULES`);
- **objects**: the ActionScript objects it allocates (`_objects`; a HashMap is 5);
- the 900's count: **V = dom + 2 x kept + 2 x objects**;
- the 1100's (`XMLLoader.as` reads no device Properties and no activity Power, and keeps
  nothing in the DOM; a list clip per device and activity): **V11 = dom + 5 x objects +
  250 x devices + 125 x activities**;
- **nodes**: dom alone. On the 1100 it splits every emulator point, whatever the
  configuration's shape, where V11 does not (afterglow-research/ethanol-emu/STATUS.md);
  a profile picks it with "count": "nodes".
"""
from __future__ import annotations

import xml.etree.ElementTree as ET

# What ObjectLoader.as (900 firmware 61.7.5, app-main.swf) copies out of the DOM:
# tag -> the child tags it reads (None = reads the element's own text only).
_PRES = {"Label": None, "Icon": None, "Event": None, "FirstName": None, "LastName": None,
         "ControlGroup": {"Button": {"Label": None, "Icon": None, "ActionId": None,
                                     "Position": None}},
         "ChannelList": {"Channel": {"Station": None, "Number": None, "Slot": None,
                                     "Image": None}},
         "Background": {"*": None}, "SlideShow": {"Image": None, "Properties": {"*": None}}}
_PROPS = {"*": None}
RULES = {
    "User": {"Id": None, "Properties": _PROPS, "Presentation": _PRES},
    "Controller": {"Id": None, "Type": None, "Manufacturer": None, "Model": None,
                   "Presentation": _PRES},
    "Device": {"Id": None, "Type": None, "Manufacturer": None, "Model": None,
               "ControllerId": None, "Presentation": _PRES, "Properties": _PROPS},
    "Activity": {"Id": None, "Type": None, "Presentation": _PRES, "Properties": _PROPS,
                 "Role": {"Name": None, "DeviceId": None, "Presentation": _PRES},
                 "Power": {"On": None}},
    "Properties": _PROPS,
}
# The 1100's XMLLoader.as: convertDevice reads no Properties, convertActivity no Power.
RULES_1100 = dict(RULES,
                  Device={k: v for k, v in RULES["Device"].items() if k != "Properties"},
                  Activity={k: v for k, v in RULES["Activity"].items() if k != "Power"})
# A HashMap is itself, two Objects and two Arrays (HashMap.as constructor).
HASHMAP = 5


def _has_text(text) -> bool:
    return bool(text and text.strip())


def _dom(e: ET.Element) -> int:
    n = 1
    for t in (e.text, *[c.tail for c in e]):
        if _has_text(t):
            n += 1
    return n + sum(_dom(c) for c in e)


def _kept(e: ET.Element, rule) -> int:
    n = 1 + (1 if _has_text(e.text) else 0)
    if rule is None:
        return n
    for c in e:
        sub = rule.get(c.tag, rule.get("*", "skip"))
        if sub != "skip":
            n += _kept(c, sub)
    return n


def _pres_objects(p: ET.Element) -> int:
    n = 1                                              # Presentation
    groups = p.findall("ControlGroup")
    if groups:
        n += HASHMAP                                   # its map of control groups
    for g in groups:
        buttons = g.findall("Button")
        ordered = [b for b in buttons if b.find("Position") is not None]
        n += 1 + HASHMAP + 1 + len(buttons)            # group, button map, list, buttons
        if ordered:
            n += 1                                     # sortOn's new array
    channels = p.find("ChannelList")
    if channels is not None:
        found = channels.findall("Channel")
        slots = [int(c.findtext("Slot") or 0) for c in found]
        n += 1 + max(len(found), max(slots or [0]))    # list + channels and gap fillers
    if p.find("SlideShow") is not None:
        n += 2 + HASHMAP
    return n


def _objects(root: ET.Element, rules) -> int:
    n = 1 + 2 * HASHMAP                                # Config, device and activity maps
    for c in root:
        if c.tag not in rules:
            continue
        n += 1 if c.tag != "Properties" else HASHMAP
        for s in c:
            if s.tag not in rules[c.tag] and c.tag != "Properties":
                continue
            if s.tag == "Presentation":
                n += _pres_objects(s)
            elif s.tag == "Properties":
                n += HASHMAP
            elif s.tag == "Power" and c.tag == "Activity":
                n += 1
        roles = c.findall("Role") if c.tag == "Activity" else []
        if roles:
            n += HASHMAP + len(roles)
            for r in roles:
                for s in r.findall("Presentation"):
                    n += _pres_objects(s)
    return n


def counts(xml: bytes, model: str = "900") -> dict:
    """The terms of the count, for a UserConfiguration.xml."""
    rules = RULES_1100 if model == "1100" else RULES
    root = ET.fromstring(xml)
    return dict(
        dom=_dom(root),
        kept=1 + sum(_kept(c, rules[c.tag]) for c in root if c.tag in rules),
        objects=_objects(root, rules),
        devices=sum(1 for c in root if c.tag == "Device"),
        activities=sum(1 for c in root if c.tag == "Activity"),
    )


def count(xml: bytes, model: str = "900") -> int:
    """The memory count the remote's limit is set in, by the profile's "count": V
    ("900"), V11 ("1100") or the XML's nodes ("nodes")."""
    c = counts(xml, model)
    if model == "nodes":
        return c["dom"]
    if model == "1100":
        return c["dom"] + 5 * c["objects"] + 250 * c["devices"] + 125 * c["activities"]
    return c["dom"] + 2 * c["kept"] + 2 * c["objects"]
