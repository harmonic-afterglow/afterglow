"""What a build names must be there: every device an activity points at, every command a
step, key, button, favourite or power state sends.

The remote takes what it is given. A role naming a device the file does not have, or a
SendCommand naming a command the device lacks, builds, verifies and flashes, and the key
then does nothing. The other remotes' builders refuse those with a sentence; this one
does the same, before anything is written.
"""
from __future__ import annotations

POWER_FIELDS = ("power_cmd", "power_on_cmd", "power_off_cmd")


def check(specs, activities) -> None:
    """Raise ValueError naming the first thing that points at nothing: every place a
    project names a device or a command (project_references) - a device's power, inputs,
    input cycle, states and number keys, an activity's roles, steps, keys, buttons,
    screen pages, favourites, the key after a favourite and Sound and Picture layouts.

    A device's own page and its icons may name a command it no longer has: the page is
    built without that button (project_devices.screen_buttons) and an icon sends
    nothing."""
    from .... import project_references as refs
    by_id = {refs.canonical(spec.get("id")): spec for spec in specs or []}

    def label(did) -> str:
        return repr(by_id[did].get("label") or did)

    for ref in refs.walk({"devices": list(specs or []), "activities": list(activities or [])}):
        if ref.container in ("screen", "icons") or ref.kind == refs.INPUT:
            continue
        if ref.device not in by_id:
            raise ValueError(f"{ref.where} names device {ref.device!r}, which the project "
                             "does not have")
        if ref.kind != refs.COMMAND:
            continue
        if not isinstance(ref.name, str) or not ref.name:
            raise ValueError(f"{ref.where} sends no command to {label(ref.device)}: "
                             "choose one")
        if refs.canonical(ref.name) not in refs.commands_of(by_id[ref.device]):
            raise ValueError(f"{ref.where} sends {ref.name!r} to {label(ref.device)}, "
                             "which has no such command")

    for act in activities or []:
        where = f"activity {act.get('label') or act.get('id')!r}"
        for favourite in act.get("image_buttons") or []:
            if favourite[1] == "channel" and not str(favourite[2] or "").strip():
                raise ValueError(f"{where}, favourite {favourite[0]!r} has no channel "
                                 "number")
