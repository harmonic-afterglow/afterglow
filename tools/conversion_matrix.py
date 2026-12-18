#!/usr/bin/env python3
"""Every remote moved to every other remote: what breaks, and what goes without a word.

    python3 tools/conversion_matrix.py MANIFEST.json OUT_DIR [--jobs N] [--only SRC]

MANIFEST maps a profile id to one configuration file of that remote:
``{"harmony-900": "/path/backup.ezhex", ...}``. Configurations are the owner's data:
keep the manifest and OUT_DIR outside the repository.

Each source is imported the way the window imports (importer.import_file, recording
repair, the settings the window drops, the library learning from it). Then, for every
other profile, the same steps as Change Remote and a build:

  1. migrate.migrate(project, target) - the review list the window shows;
  2. the moved project saved as JSON, as the window saves it;
  3. ConfigBuildService.build_result - the Flash tab's build, limits and space included;
  4. importer.import_file on what was built, compared with the moved project.

A cell is one of: ``raised`` (migrate raised), ``build-refused`` (a Problem, a limit or
the space check: worded for the person), ``build-raised`` (anything else), ``differs``
(built, and reading it back differs) or ``ok``. Besides, every loss from the source
project to the moved one that no review row names is listed as ``unsaid``.

The diagonal is the source built for its own remote with no move: how much a plain
round trip differs, against which the other cells are read.

Run it sandboxed (AFTERGLOW_HOME and XDG_* in a scratch folder) and under tools/capped;
it writes nothing but OUT_DIR and the sandbox.
"""
from __future__ import annotations

import argparse
from collections import Counter
import concurrent.futures as futures
import json
import re
import sys
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
sys.path.insert(0, str(SRC))

# Fields that say where a thing came from or how it is stored, not what it does.
VOLATILE = {"id", "schema", "native", "portable_protocol_definitions", "free_keys_filled",
            "properties_complete", "manufacturer_id", "source", "imported_from"}
# Settings that are about the file and the build, not the remote.
FILE_SETTINGS = {"remote", "skin", "out_file", "template", "base_dir", "keep_base_irproto"}

# A field of a device or activity, as the report groups differences.
CATEGORIES = {
    "commands": "commands", "signals": "commands",
    "enter": "sequences", "leave": "sequences", "power_on_devices": "sequences",
    "power_leave_devices": "sequences", "power_off_devices": "sequences",
    "hard_macros": "buttons", "bound_keys": "buttons", "soft_buttons": "buttons",
    "screen_buttons": "buttons", "layout_buttons": "buttons", "layouts": "buttons",
    "screen_groups": "buttons",
    "image_buttons": "favourites", "channels": "favourites",
    "type": "device types",
    "inputs": "inputs", "input": "inputs",
    "power_cmd": "power", "power_on_cmd": "power", "power_off_cmd": "power",
    "power_delay": "pauses", "input_delay": "pauses", "key_delay": "pauses",
}


def category(path: tuple) -> str:
    if not path:
        return "project"
    if path[0] == "settings":
        return "lights" if any("light" in str(p) for p in path) else "settings"
    if path[0] in ("devices", "activities"):
        if len(path) == 2:
            return path[0]
        field = str(path[2])
        if "light" in field:
            return "lights"
        if "delay" in field or (len(path) > 3 and any(
                isinstance(p, str) and p.startswith("delay") for p in path)):
            return "pauses"
        return CATEGORIES.get(field, field)
    return str(path[0])


# --- the project as the person sees it ------------------------------------------------

# Fields holding a device or activity by id, outside the steps (lists) that do.
REFERENCE_FIELDS = {"control", "volume", "display", "device", "input_device",
                    "power_off_all", "start_activity"}
# Lists whose order means nothing: a difference there is only a reordering.
UNORDERED = {"commands", "bound_keys", "inputs", "power_on_devices", "power_off_devices",
             "power_leave_devices", "signals", "power_off_all", "online_inputs"}


def _commands(rows) -> dict:
    """A device's command rows as name -> the keys it is on, whatever row shape the
    remote's importer gives (a 900 row carries more columns than a One row)."""
    out = {}
    for row in rows or []:
        if not row:
            continue
        slots = row[4] if len(row) > 4 else None
        slots = [slots] if isinstance(slots, str) else list(slots or [])
        out[str(row[0])] = sorted(str(s) for s in slots if s)
    return out


def normalised(project: dict) -> dict:
    """Devices and activities keyed by label, ids replaced by labels where they refer to
    one, pictures as present or not, commands by name and key: what two builds of one
    project should share."""
    names = {}
    for kind in ("devices", "activities"):
        for item in project.get(kind) or []:
            if item.get("id") is not None:
                names[str(item["id"])] = f"@{item.get('label')}"

    def ref(value):
        return names.get(value, value) if isinstance(value, str) else value

    def walk(value, key=None, in_list=False):
        if isinstance(value, dict):
            out = {}
            for k, v in value.items():
                if k in VOLATILE:
                    continue
                if k == "signals" and isinstance(v, dict):
                    out[k] = sorted(v)
                elif k == "commands" and isinstance(v, list):
                    out[k] = _commands(v)
                elif k in REFERENCE_FIELDS and isinstance(v, str):
                    out[k] = ref(v)
                else:
                    out[str(ref(k) if in_list or key in ("hard_macros",) else k)] = \
                        walk(v, k)
            return out
        if isinstance(value, list):
            items = [walk(v, key, True) for v in value]
            return sorted(items, key=_key) if key in UNORDERED else items
        if value is None:
            return ""
        if isinstance(value, str):
            if re.search(r"\.(png|bmp|jpe?g|gif)$", value, re.I):
                return "<image>"
            return ref(value) if in_list else value
        return value

    out = {}
    for kind in ("devices", "activities"):
        out[kind] = {}
        for item in project.get(kind) or []:
            label = str(item.get("label"))
            while label in out[kind]:
                label += "'"
            out[kind][label] = walk(item)
    out["settings"] = {k: walk(v, k) for k, v in (project.get("settings") or {}).items()
                       if k not in FILE_SETTINGS}
    return out


def diff(a, b, path=()):
    """(path, was, now) for every place `b` differs from `a`; a missing side is None.
    Lists are compared as the items they hold: what went, what came, or only their
    order - a list one step shorter is one difference, not one per later step."""
    if isinstance(a, dict) and isinstance(b, dict):
        for k in list(a) + [k for k in b if k not in a]:
            yield from diff(a.get(k), b.get(k), path + (k,))
    elif isinstance(a, list) and isinstance(b, list):
        if a == b:
            return
        went = Counter(_key(v) for v in a)
        came = Counter(_key(v) for v in b)
        if went == came:
            yield path + ("(order)",), len(a), len(b)
            return
        lost, added = went - came, came - went
        if lost:
            yield path + ("(lost)",), [json.loads(k) for k in lost.elements()], None
        if added:
            yield path + ("(added)",), None, [json.loads(k) for k in added.elements()]
    elif a != b:
        if _empty(a) and _empty(b):
            return
        yield path, a, b


def _key(value):
    return json.dumps(value, sort_keys=True, default=str)


def _empty(value):
    return value in (None, "", [], {}, 0, False)


def short(value, limit=90):
    text = json.dumps(value, default=str, ensure_ascii=True)
    return text if len(text) <= limit else text[:limit - 3] + "..."


def summarise(rows):
    """Differences grouped by category: count and the first few, each one line."""
    out = {}
    for path, was, now in rows:
        cat = category(path)
        entry = out.setdefault(cat, {"count": 0, "examples": []})
        entry["count"] += 1
        if len(entry["examples"]) < 6:
            entry["examples"].append(
                f"{'/'.join(map(str, path))}: {short(was, 60)} -> {short(now, 60)}")
    return out


# --- what a project does, by count ---------------------------------------------------
#
# A remote that keeps no names of its own (the 5xx) reads a device back as "Device 10"
# and a command under its own word ("On" for PowerOn): the fields above then differ
# everywhere. Counting what each device and activity does is blind to that, so a
# count that drops is a loss whatever the names became.

def _steps(steps) -> tuple[int, int]:
    """(commands sent, milliseconds waited) by a list of steps: a channel number is a
    command per digit, as a remote that keeps no numbers reads it back."""
    sent = waited = 0
    for step in steps or []:
        if not step:
            continue
        kind = step[0] if isinstance(step, list) else step.get("kind")
        if kind == "delay":
            waited += int(step[2] if len(step) > 2 else step[1] or 0) \
                if isinstance(step, list) else int(step.get("ms") or 0)
        elif kind == "number" and isinstance(step, list) and len(step) > 2:
            sent += len(str(step[2]))
        else:
            sent += 1
    return sent, waited


# A device's own waits: what it needs to turn on, switch input, start an app.
DEVICE_DELAYS = ("power_delay", "input_delay", "app_power_delay", "inter_device_delay")


VOLUME_KEYS = {"VolumeUp", "VolumeDown", "VolumeMute", "Mute"}


def _bound(device: dict | None) -> dict:
    """A device's own key bindings: key -> command."""
    out = {}
    for row in (device or {}).get("commands") or []:
        slots = row[4] if len(row) > 4 else None
        for slot in [slots] if isinstance(slots, str) else slots or []:
            if slot:
                out.setdefault(str(slot), str(row[0]))
    return out


def effective_keys(project: dict, activity: dict) -> dict:
    """What each key does in an activity, however the remote's format says it: its own
    steps, else the command the volume or control device has on that key. Key ->
    (device label, number of commands); a device rather than a command name, as a
    remote with its own words for commands reads them back renamed."""
    devices = {str(d.get("id")): d for d in project.get("devices") or []}
    out = {}
    for key, steps in (activity.get("hard_macros") or {}).items():
        if isinstance(steps, list) and steps:
            first = next((s for s in steps if isinstance(s, list) and len(s) > 1), None)
            device = devices.get(str(first[1])) if first else None
            out[key] = (str((device or {}).get("label")), _steps(steps)[0])
    # an activity that lists its keys routes only those from its devices (the builders)
    bound = activity.get("bound_keys")
    for role, keys in (("volume", VOLUME_KEYS), ("control", None)):
        device = devices.get(str(activity.get(role)))
        for key, _command in _bound(device).items():
            if key in out or (bound is not None and key not in bound) or \
                    (keys is not None and key not in keys) or \
                    (keys is None and key in VOLUME_KEYS and activity.get("volume")):
                continue
            out[key] = (str(device.get("label")), 1)
    return out


def behaviour(project: dict) -> dict:
    out = {"devices": [], "activities": []}
    for d in project.get("devices") or []:
        out["devices"].append((str(d.get("label")), {
            "commands": len(d.get("commands") or []),
            "key bindings": sum(1 for row in d.get("commands") or []
                                if len(row) > 4 and row[4]),
            "inputs": len(d.get("inputs") or []),
            "power": sum(1 for k in ("power_cmd", "power_on_cmd", "power_off_cmd")
                         if d.get(k)),
            "screen buttons": len([b for b in d.get("screen_buttons") or [] if b]),
            **{f"{k.replace('_', ' ')} ms": int(d.get(k) or 0) for k in DEVICE_DELAYS},
        }))
    for a in project.get("activities") or []:
        enter, enter_wait = _steps(a.get("enter"))
        leave, leave_wait = _steps(a.get("leave"))
        keys = effective_keys(project, a)
        out["activities"].append((str(a.get("label")), {
            "start steps": enter, "start pauses ms": enter_wait,
            "end steps": leave, "end pauses ms": leave_wait,
            "devices on": len(a.get("power_on_devices") or []),
            "keys": len(keys),
            "key steps": sum(count for _device, count in keys.values()),
            "keys to the same device": keys,
            # the 1100 keeps them in groups of its own
            "screen buttons": len([b for b in a.get("soft_buttons") or [] if b]) + sum(
                len(group[1]) for group in a.get("screen_groups") or []
                if isinstance(group, list) and len(group) > 1),
            "favourites": len(a.get("image_buttons") or []) + len(a.get("channels") or []),
            "roles": sum(1 for k in ("control", "volume", "display") if a.get(k)),
        }))
    return out


def _paired(was: list, now: list):
    """Items paired by label, the rest in their order: a label the remote could not keep
    is still the same device."""
    now_by = {}
    for i, (label, _c) in enumerate(now):
        now_by.setdefault(label, i)
    used, pairs, loose = set(), [], []
    for label, counts in was:
        i = now_by.get(label)
        if i is not None and i not in used:
            used.add(i)
            pairs.append((label, counts, now[i][1]))
        else:
            loose.append((label, counts))
    rest = [now[i] for i in range(len(now)) if i not in used]
    for (label, counts), other in zip(loose, rest):
        pairs.append((label, counts, other[1]))
    gone = [label for label, _c in loose[len(rest):]]
    return pairs, gone


def behaviour_lost(moved: dict, again: dict) -> list[str]:
    """Each count that dropped from the moved project to what the build reads back."""
    out = []
    a, b = behaviour(moved), behaviour(again)
    for kind in ("devices", "activities"):
        pairs, gone = _paired(a[kind], b[kind])
        out += [f"{kind[:-1] if kind == 'devices' else 'activity'} {label!r}: gone"
                for label in gone]
        for label, was, now in pairs:
            for field, count in was.items():
                if isinstance(count, dict):         # key -> (device, commands)
                    moved_away = sorted(k for k, (device, _n) in count.items()
                                        if k in now.get(field, {})
                                        and now[field][k][0] != device)
                    if moved_away:
                        out.append(f"activity {label!r}: keys sending to another "
                                   f"device: {', '.join(moved_away)}")
                    continue
                # a wait that changed either way is a change; a count only when it drops
                if (now.get(field, 0) != count if field.endswith(" ms") and count
                        else now.get(field, 0) < count):
                    out.append(f"{'device' if kind == 'devices' else 'activity'} "
                               f"{label!r}: {field} {count} -> {now.get(field, 0)}")
    return out


# --- what the review said -------------------------------------------------------------

def unsaid(source_n: dict, moved_n: dict, review: list[str], labels=None) -> list[str]:
    """Losses from the source to the moved project that no review row names: a device
    or activity row names its holder, a general row its subject, a remote's setting its
    label (`labels`: setting -> as the Remote Settings tab names it). A key binding
    that went from one key to another is a rename when the review says keys were
    renamed."""
    said = " ".join(review).casefold()
    labels = labels or {}
    rows = [row for row in diff(source_n, moved_n)]
    added = {row[0][:-1] for row in rows if row[0] and row[0][-1] == "(added)"}
    out = []
    for path, was, now in rows:
        if _empty(was):
            continue                     # something added, not lost
        cat = category(path)
        holder = str(path[1]) if len(path) > 1 else ""
        if path[0] in ("devices", "activities") and holder.casefold() in said:
            continue
        if path[-1] == "(lost)" and path[:-1] in added and "renamed:" in said:
            continue
        if path[0] == "settings" and len(path) > 1:
            key = str(path[1])
            if any(name.casefold() in said for name in
                   (key.replace("_", " "), str(labels.get(key) or key))):
                continue
        elif cat.casefold() in said:
            continue
        out.append(f"[{cat}] {'/'.join(map(str, path))}: {short(was, 60)} -> "
                   f"{short(now, 60)}")
    return out


def moved_lost(source: dict, moved: dict, review: list[str]) -> list[str]:
    """What the move itself took away, by count, where no review row names the device
    or activity it was taken from."""
    said = " ".join(review).casefold()
    return [line for line in behaviour_lost(source, moved)
            if line.split("'")[1].casefold() not in said]


def setting_labels(profile) -> dict:
    from afterglow import preferences
    try:
        return {key: d.get("label") for key, d in preferences.definitions(profile).items()}
    except Exception:                                       # noqa: BLE001
        return {}


# --- one source, one target -----------------------------------------------------------

def import_like_the_window(path: str, learn: bool) -> dict:
    from afterglow import importer, recording_repair
    imported = importer.import_file(path)
    data = imported.project
    recording_repair.repair(data)
    for key in ("template", "base_dir", "keep_base_irproto"):
        data["settings"].pop(key, None)
    if learn:
        try:
            from afterglow.library import learn as learn_into
            learn_into(data, path)
        except Exception:                                   # noqa: BLE001 - as the window
            pass
    return {"project": data, "warnings": list(imported.warnings or [])}


def first_frame_in_ours(tb) -> str:
    frames = traceback.extract_tb(tb)
    ours = [f for f in frames if str(SRC) in f.filename]
    frame = (ours or frames)[-1] if frames else None
    if frame is None:
        return ""
    return f"{Path(frame.filename).relative_to(SRC) if str(SRC) in frame.filename else frame.filename}:{frame.lineno} {frame.name}"


def cell(source_id: str, project_file: str, target_id: str, out_dir: str,
         skin=None) -> dict:
    """One cell of the matrix, in its own process."""
    from copy import deepcopy

    from afterglow import limits, migrate, problems, remotes, space
    from afterglow.build_service import ConfigBuildService
    from afterglow.importer import import_file

    started = time.monotonic()
    result = {"source": source_id, "target": target_id, "skin": skin}
    name = target_id if skin is None else f"{target_id}@{skin}"
    project = json.loads(Path(project_file).read_text())
    target = remotes.get(target_id)
    result["experimental"] = not target.verified
    report = []
    try:
        if source_id == target_id and skin is None:
            moved = deepcopy(project)
        else:
            moved, report = migrate.migrate(project, target, skin)
            if skin in target.skins:            # as change_remote sets it
                moved.setdefault("settings", {})["skin"] = skin
        result["review"] = [f"{r['change']}: {r['subject']} - {r['detail']}" for r in report]
        json.dumps(moved)                       # the window saves it as JSON
    except Exception as exc:                    # noqa: BLE001 - the point is to see it
        result.update(status="raised", error=f"{type(exc).__name__}: {exc}",
                      where=first_frame_in_ours(exc.__traceback__),
                      trace=traceback.format_exc()[-3000:])
        return _done(result, started)
    try:
        labels = setting_labels(remotes.for_project(project))
    except LookupError:
        labels = {}
    result["unsaid"] = unsaid(normalised(project), normalised(moved), result["review"],
                              labels)
    result["moved_lost"] = moved_lost(project, moved, result["review"])
    cell_dir = Path(out_dir) / "builds" / f"{source_id}--{name}"
    cell_dir.mkdir(parents=True, exist_ok=True)
    (cell_dir / "moved.json").write_text(json.dumps(moved, indent=1, default=str))
    log: list[str] = []
    try:
        built = ConfigBuildService(cell_dir, log.append).build_result(moved)
    except (problems.Problem, limits.TooMuch, space.TooBig) as exc:
        result.update(status="build-refused", error=f"{type(exc).__name__}: {exc}",
                      where=first_frame_in_ours(exc.__traceback__), build_log=log[-30:])
        return _done(result, started)
    except Exception as exc:                    # noqa: BLE001
        said = problems.explain(exc, "build") if hasattr(problems, "explain") else None
        result.update(status="build-raised", error=f"{type(exc).__name__}: {exc}",
                      said=str(said)[:400] if said else None,
                      where=first_frame_in_ours(exc.__traceback__),
                      trace=traceback.format_exc()[-3000:], build_log=log[-30:])
        return _done(result, started)
    result["build_log"] = [line for line in log if not line.startswith(("Packing",))][-40:]
    result["left_out"] = [line for line in log if "left out" in line or "NOTE" in line]
    try:
        again = import_file(str(built.artifact)).project
    except Exception as exc:                    # noqa: BLE001
        result.update(status="reimport-raised", error=f"{type(exc).__name__}: {exc}",
                      where=first_frame_in_ours(exc.__traceback__),
                      trace=traceback.format_exc()[-3000:])
        return _done(result, started)
    (cell_dir / "reimported.json").write_text(json.dumps(again, indent=1, default=str))
    Path(built.artifact).unlink(missing_ok=True)    # the projects say it; 144 files fill a disk
    rows = list(diff(normalised(moved), normalised(again)))
    # what the build filled in (a default the remote writes) is not a loss
    lost = [row for row in rows if not _empty(row[1])]
    result["differs"] = summarise(lost)
    result["filled_in"] = {k: v["count"] for k, v in
                           summarise([row for row in rows if _empty(row[1])]).items()}
    result["behaviour_lost"] = behaviour_lost(moved, again)
    result["status"] = "differs" if lost else "ok"
    return _done(result, started)


def _done(result, started):
    result["seconds"] = round(time.monotonic() - started, 1)
    return result


COLOURS = {"ok": "#2e7d32", "differs": "#9e9d24", "build-refused": "#ef6c00",
           "build-raised": "#c62828", "raised": "#6a1b9a", "reimport-raised": "#ad1457",
           "harness-error": "#424242"}


def reassess(out: Path) -> None:
    """The review checked again against each cell's saved moved project: for a change
    to `unsaid` without building everything again."""
    from afterglow import remotes
    for path in sorted((out / "cells").glob("*.json")):
        c = json.loads(path.read_text())
        name = c["target"] if c.get("skin") is None else f"{c['target']}@{c['skin']}"
        moved = out / "builds" / f"{c['source']}--{name}" / "moved.json"
        if not moved.exists():
            continue
        source = json.loads((out / "sources" / f"{c['source']}.json").read_text())
        labels = setting_labels(remotes.get(c["source"]))
        again = moved.parent / "reimported.json"
        if again.exists():
            c["behaviour_lost"] = behaviour_lost(json.loads(moved.read_text()),
                                                 json.loads(again.read_text()))
        c["moved_lost"] = moved_lost(source, json.loads(moved.read_text()),
                                     c.get("review") or [])
        c["unsaid"] = unsaid(normalised(source), normalised(json.loads(moved.read_text())),
                             c.get("review") or [], labels)
        path.write_text(json.dumps(c, indent=1))


def grid(out: Path) -> None:
    """grid.html and grid.md from the cells written: a row per source, a column per
    target; a cell's status, and a star where a loss went unsaid by the review."""
    cells = [json.loads(p.read_text()) for p in sorted((out / "cells").glob("*.json"))]
    def col(c):
        return c["target"] if c.get("skin") is None else f"{c['target']}@{c['skin']}"
    sources = sorted({c["source"] for c in cells})
    targets = sorted({col(c) for c in cells})
    at = {(c["source"], col(c)): c for c in cells}
    short_name = {t: t.replace("harmony-", "") for t in targets}
    md = ["| from \\ to | " + " | ".join(short_name[t] for t in targets) + " |",
          "|---|" + "---|" * len(targets)]
    html = ["<!DOCTYPE html><meta charset=utf-8><title>Conversion matrix</title>",
            "<style>body{font:13px sans-serif}td,th{border:1px solid #999;padding:3px 5px;"
            "text-align:center}td{color:#fff}th{background:#eee}</style><table><tr><th>"
            "from \\ to</th>" + "".join(f"<th>{short_name[t]}</th>" for t in targets)
            + "</tr>"]
    for s in sources:
        row_md, row_html = [], []
        for t in targets:
            c = at.get((s, t))
            if c is None:
                row_md.append("")
                row_html.append("<td style='background:#fff'></td>")
                continue
            status = c["status"]
            star = "*" if c.get("unsaid") or c.get("moved_lost") else ""
            tip = (c.get("error") or "; ".join(
                f"{k} {v['count']}" for k, v in (c.get("differs") or {}).items()))[:300]
            row_md.append(status + star)
            row_html.append(f"<td style='background:{COLOURS.get(status, '#000')}' "
                            f"title='{tip.replace(chr(39), '')}'>{status}{star}</td>")
        md.append(f"| {s.replace('harmony-', '')} | " + " | ".join(row_md) + " |")
        html.append(f"<tr><th>{s.replace('harmony-', '')}</th>" + "".join(row_html)
                    + "</tr>")
    html.append("</table><p>* a loss from the source to the moved project that no review "
                "row names. Diagonal: the source built for its own remote, no move.</p>")
    (out / "grid.md").write_text("\n".join(md) + "\n")
    (out / "grid.html").write_text("\n".join(html) + "\n")
    print(f"wrote {out / 'grid.html'}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("manifest")
    parser.add_argument("out")
    parser.add_argument("--jobs", type=int, default=3)
    parser.add_argument("--only", action="append", help="source profile id(s) to run")
    parser.add_argument("--targets", action="append", help="target profile id(s)")
    parser.add_argument("--timeout", type=int, default=900)
    parser.add_argument("--skins", action="store_true",
                        help="every model Change Remote offers but each profile's own")
    parser.add_argument("--grid", action="store_true", help="only write the grid")
    args = parser.parse_args(argv)
    if args.grid:
        reassess(Path(args.out))
        grid(Path(args.out))
        return

    from afterglow import remotes
    manifest = json.loads(Path(args.manifest).read_text())
    out = Path(args.out)
    (out / "sources").mkdir(parents=True, exist_ok=True)
    profiles = {p.id: p for p in remotes.load_all()}
    buildable = sorted(pid for pid, p in profiles.items() if p.buildable)
    skipped = sorted(pid for pid, p in profiles.items() if not p.buildable)
    print(f"profiles: {len(profiles)}; buildable {buildable}; not offered {skipped}",
          flush=True)

    sources = {}
    for pid, path in sorted(manifest.items()):
        if args.only and pid not in args.only:
            continue
        saved = out / "sources" / f"{pid}.json"
        if not saved.exists():
            try:
                got = import_like_the_window(path, learn=True)
            except Exception as exc:            # noqa: BLE001
                print(f"IMPORT {pid}: {type(exc).__name__}: {exc}", flush=True)
                (out / "sources" / f"{pid}.error.txt").write_text(traceback.format_exc())
                continue
            saved.write_text(json.dumps(got["project"], indent=1, default=str))
            (out / "sources" / f"{pid}.warnings.json").write_text(
                json.dumps(got["warnings"], indent=1))
        sources[pid] = str(saved)
        print(f"source {pid}: imported", flush=True)

    targets = [(t, None) for t in buildable if not args.targets or t in args.targets]
    if args.skins:                  # the other models of a profile, as the list offers
        targets = [(p.id, skin) for p in map(profiles.get, buildable)
                   for skin in p.other_skins
                   if not args.targets or p.id in args.targets]
    results_dir = out / "cells"
    results_dir.mkdir(exist_ok=True)
    # a cell already written is kept: a stopped run carries on where it stopped
    jobs = [(s, f, t, k) for s, f in sources.items() for t, k in targets
            if not (results_dir / f"{s}--{t if k is None else f'{t}@{k}'}.json").exists()]
    print(f"{len(jobs)} cell(s) to run", flush=True)
    with futures.ProcessPoolExecutor(max_workers=args.jobs) as pool:
        running = {pool.submit(cell, s, f, t, str(out), k): (s, t if k is None else
                                                              f"{t}@{k}")
                   for s, f, t, k in jobs}
        for done in futures.as_completed(running):
            s, t = running[done]
            try:
                result = done.result(timeout=args.timeout)
            except Exception as exc:            # noqa: BLE001 - a worker that died
                result = {"source": s, "target": t, "status": "harness-error",
                          "error": f"{type(exc).__name__}: {exc}"}
            (results_dir / f"{s}--{t}.json").write_text(json.dumps(result, indent=1))
            print(f"{s} -> {t}: {result.get('status')} "
                  f"{(result.get('error') or '')[:120]}", flush=True)
    grid(out)


if __name__ == "__main__":
    main()
