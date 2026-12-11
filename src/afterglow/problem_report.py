"""A problem report: one zip to attach when something went wrong.

A report of "the remote does the wrong thing" needed a second round trip for the log,
the build and the remote's identity. Help > Save a Problem Report writes them in one
file: the session log, libconcord's part of it on its own, what this Afterglow and the
remote last connected are, and - only when the person ticks it - the project.

Nothing personal by default. A path is cut to its file name, so no folder and no account
name leaves the computer; the project, when included, goes without its owner's name and
with its RF bases' addresses masked. Everything written is plain ASCII.
"""
from __future__ import annotations

import getpass
import json
import platform
import re
import sys
import time
import zipfile
from copy import deepcopy
from pathlib import Path

# A path: a drive or a root, then folders, then what it names. What it names is kept.
_PATH = re.compile(r"""(?<![\w.:/\\])(?:[A-Za-z]:[\\/]|~?/)(?:[^\s'"<>|\\/]+[\\/])+""")
_MAC = re.compile(r"\b([0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}\b")
# The project's fields that are a person's, never written.
_OWNER = ("first_name", "last_name")


def scrub(text: str) -> str:
    """``text`` with every path cut to its file name, the account's name taken out, and
    anything not plain ASCII replaced."""
    text = _PATH.sub("", text)
    try:
        user = getpass.getuser()
    except Exception:                                  # noqa: BLE001 - no account name
        user = ""
    if len(user) > 2:
        text = re.sub(re.escape(user), "<user>", text, flags=re.IGNORECASE)
    return text.encode("ascii", "replace").decode("ascii")


def _libconcord(log: str) -> str:
    """libconcord's part of the log: each session's calls and its own trace."""
    out, keep = [], False
    for line in log.splitlines():
        if re.search(r" (INFO|WARNING|ERROR) libconcord( calls)?, ", line):
            keep = True
        elif not line.startswith("    "):
            keep = False
        if keep:
            out.append(line)
    return "\n".join(out) + ("\n" if out else "")


def _identity(identity: dict | None) -> str:
    if not identity:
        return "none this session"
    shown = ("model", "skin", "arch", "firmware", "software_type", "board", "flash",
             "config_used", "config_total")
    return " - ".join(f"{key} {identity[key]}" for key in shown
                      if identity.get(key) not in (None, ""))


def about(project: dict | None, identity: dict | None, now: float | None = None,
          extra=()) -> str:
    """What this Afterglow is (and ``extra`` lines the window adds: its Qt), the remote
    its project is for, and the remote last connected."""
    from . import __version__, remotes
    lines = [f"Afterglow {__version__} - {sys.platform} - {platform.machine()} - "
             f"Python {platform.python_version()}", *extra]
    settings = (project or {}).get("settings") or {}
    if settings.get("remote"):
        try:
            profile = remotes.get(settings["remote"])
            skin = settings.get("skin") or profile.skin
            lines.append(f"Project's remote: {remotes.model_name(profile, skin)} "
                         f"- skin {skin} - {profile.status}")
        except LookupError:
            lines.append(f"Project's remote: {settings['remote']} (no such profile)")
    if project is not None:
        lines.append(f"Project: {len(project.get('devices') or [])} devices - "
                     f"{len(project.get('activities') or [])} activities")
    lines.append(f"Remote last connected: {_identity(identity)}")
    moment = time.gmtime(now if now is not None else time.time())
    lines.append(f"Report made: {time.strftime('%Y-%m-%d %H:%M:%S UTC', moment)}")
    return scrub("\n".join(lines) + "\n")


def project_copy(project: dict) -> dict:
    """The project as a report carries it: no owner's name, no folders, RF bases'
    addresses masked."""
    project = deepcopy(project)
    settings = project.get("settings") or {}
    for key in _OWNER:
        settings.pop(key, None)
    if settings.get("out_file"):
        settings["out_file"] = Path(str(settings["out_file"])).name
    for asset in project.get("assets") or []:
        if isinstance(asset, dict) and asset.get("source"):
            asset["source"] = Path(str(asset["source"]).replace("\\", "/")).name
    text = json.dumps(project, indent=2, ensure_ascii=True, default=str)
    return json.loads(_MAC.sub("xx:xx:xx:xx:xx:xx", scrub(text)))


def write(target, *, log_paths=(), project: dict | None = None,
          identity: dict | None = None, extra=()) -> Path:
    """Write the report to ``target`` (a .zip). ``project`` is included only when given
    - the person ticked it."""
    target = Path(target)
    log = ""
    for path in log_paths:
        path = Path(path)
        if path.is_file():
            log = path.read_text(encoding="utf-8", errors="replace") + log
    log = scrub(log)
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("about.txt", about(project, identity, extra=extra))
        archive.writestr("afterglow.log", log or "(nothing logged yet)\n")
        archive.writestr("libconcord.txt", _libconcord(log) or "(no remote session)\n")
        if project is not None:
            archive.writestr("project.json",
                             json.dumps(project_copy(project), indent=2) + "\n")
    return target
