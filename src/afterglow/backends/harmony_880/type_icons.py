"""Which type a menu row's picture stands for.

Logitech's menus draw a picture behind the name of each activity and device, by its type,
and keep no other record of the type. `SHOWN` has each of its pictures - the same ones have
other sums in the 785's and the 720's taller cells, and in some files of the 890 and 895 -
by the start of the SHA-256 of its stored bytes, never its pixels, with the type its name
in the configurations gives it. A build of this program draws the scaffold's pictures, or a
theme's (theming.py), which are known by the same sum.

One picture may stand for several types here: then the one Logitech drew it for is read,
and `Found.others` names the rest, for the import to say.

Format reference: docs/harmony_880/image.md, "Type icons"
"""
from __future__ import annotations

import functools
from collections import defaultdict
from dataclasses import dataclass

from ... import paths
from . import artwork, theming

digest = theming.digest
DEVICES, ACTIVITIES = "devices", "activities"
SCAFFOLD = "harmony-880"
# a row with nothing but the line below it draws no more than this many rows of pixels
LINE_ROWS = 3

SHOWN = {
    "activities/VirtualCdJukebox": "0729bf8f665cfff2",
    "activities/VirtualCdMulti": "49f7787a73cb59d3 7f0a4bd7261d19b2 e6ecb6d5ec9724e4",
    "activities/VirtualDvd": "075f869bd2ab1fbe 28fb195148300df5 48730881e682449d 54e9bf7f12249d3b",
    "activities/VirtualGameConsole": (
        "4e840dbb101ac921 b28db7671d6534ea e8032a3292e5b0d2 e8fd256fbaa722a8"),
    "activities/VirtualPvr": "0e7a3469a187ba19 13a7c68a847bc9bb 52efa722ea4360d7",
    "activities/VirtualRadioSimple": "00672622f34c5562 dc1104c8e3fd67ae ed5681f906800aaa",
    "activities/VirtualTape": "7586bb8776078ddb",
    "activities/VirtualTelevisionN": (
        "301b8eb8214c7e9f 36c3f6a169d1895d 3771b2ab0fa5c822 d91ed5d5eb4583b2 "
        "e4426368c07f1bf5"),
    "activities/VirtualVcr": "639a1645354b5aba",
    "devices/Amplifier": "306fa5b485bf6787 7a8bfafaf2a13069 c4e51b9f14fc6697",
    "devices/Cassette": "4ddde16757065ad5",
    "devices/Cd": "e29deb6869259529",
    "devices/ClimateControl": "fcd5605291421b89",
    "devices/DvdCd": "4eaeb45a2985a360 70517f099a97b26c 9b9801a210af45ee cff488e4439f2154",
    "devices/DvdCdRadio": "e8d8e730437fbed3",
    "devices/DvdRecorder": "bb77afe90b790637",
    "devices/GameConsole": "193fcf8faa0e5ae2 391b8ab6996a313b 7955cbfa2bff72bc d0a4407cfc321554",
    "devices/Light": "083349756600e069 fc56c4757753a931",
    "devices/MediaCenterPC": "28a94752260d03bd 4d875275a3ff5e99 afe86d7483a516a7 faf339f82c21e60d",
    "devices/Projector": "4843af22315496da",
    "devices/Pvr": "07fbb9858d0b673f 422f7840d8c1a209 b8612e64b3bcc267",
    "devices/Receiver": (
        "5ebbcb314f43d265 6ea5ed2faa3e1b41 7618e020e5c6296c 7d725ba6404add2c "
        "cf156928fab66db9"),
    "devices/Satellite": "a7f86a5d04127411",
    "devices/SetTopBox": "49b252d502484a90",
    "devices/Television": (
        "3e762d939dd7c111 868f1c6a8d2b4a82 a37ff71c32467163 d10f8f4a92d38219 "
        "f50325ef40a22ddb"),
    "devices/Vcr": "1f3f4a508d710b99 c124eed0a0e385b2",
}


@dataclass(frozen=True)
class Found:
    """A row's picture: its ``type``, None for a picture of no type; the ``others`` it may
    as well stand for."""
    type: str | None
    others: tuple[str, ...] = ()


@functools.lru_cache(maxsize=1)
def _logitech() -> dict[str, str]:
    return {mark: role for role, marks in SHOWN.items() for mark in marks.split()}


@functools.lru_cache(maxsize=1)
def scaffold() -> artwork.Pictures:
    folder = paths.scaffolds() / SCAFFOLD
    return artwork.Pictures(folder, artwork.manifest(folder)["pictures"])


@functools.lru_cache(maxsize=1)
def _own() -> dict[str, tuple[str, ...]]:
    """The scaffold's pictures, by their stored bytes: the types each is drawn for."""
    pictures, out = scaffold(), defaultdict(list)
    for role in pictures.entries:
        if role.startswith("icons/"):
            out[digest(pictures.body(role))].append(role.removeprefix("icons/"))
    return {mark: tuple(roles) for mark, roles in out.items()}


def find(mark: str, kind: str) -> Found:
    """What a picture on a row of ``kind`` stands for."""
    role = _logitech().get(mark)
    if role is not None:
        return Found(role.partition("/")[2] if role.startswith(kind) else None)
    roles = [role for role in _own().get(mark) or theming.icons(mark)
             if role.startswith(f"{kind}/")]
    # the type Logitech's own files show the picture for, before any that borrows it
    roles.sort(key=lambda role: (role not in SHOWN, role))
    names = [role.partition("/")[2] for role in roles]
    return Found(names[0], tuple(names[1:])) if names else Found(None)
