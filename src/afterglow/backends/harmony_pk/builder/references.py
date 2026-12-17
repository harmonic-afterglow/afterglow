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
    from ....problems import Problem, say, sentence_start
    by_id = {refs.canonical(spec.get("id")): spec for spec in specs or []}

    def label(did) -> str:
        return str(by_id[did].get("label") or did)

    # a type the project has none of: a device from a remote whose files hold no type
    # (the 688 family, a Logitech 800), moved here - this remote acts on the type
    for spec in specs or []:
        if not spec.get("type"):
            raise Problem(say("build.device_no_type", device=label(refs.canonical(
                spec.get("id")))),
                details=f"device {spec.get('id')!r} has no type")

    for ref in refs.walk({"devices": list(specs or []), "activities": list(activities or [])}):
        if ref.container in ("screen", "icons") or ref.kind == refs.INPUT:
            continue
        if ref.device not in by_id:
            raise Problem(say("build.device_gone", where=ref.where),
                          details=f"{ref.where} names device {ref.device!r}")
        if ref.kind != refs.COMMAND:
            continue
        if not isinstance(ref.name, str) or not ref.name:
            raise Problem(say("build.no_command", where=sentence_start(ref.where),
                              device=label(ref.device)))
        if refs.canonical(ref.name) not in refs.commands_of(by_id[ref.device]):
            raise Problem(say("build.command_gone", where=ref.where,
                              device=label(ref.device), command=ref.name))

    for act in activities or []:
        where = f"activity '{act.get('label') or act.get('id')}'"
        for favourite in act.get("image_buttons") or []:
            if favourite[1] == "channel" and not str(favourite[2] or "").strip():
                raise Problem(say("build.favourite_no_number", where=where,
                                  favourite=favourite[0]))
