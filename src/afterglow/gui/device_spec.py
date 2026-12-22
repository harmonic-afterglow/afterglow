"""A device as the wizard and the editor take it in and hand it back.

Both dialogs start from what the project or the library says about a device, write their
pages' answers over it, and add the codes brought in while they were open. What no page
shows is carried across whole. Nothing here needs Qt.
"""
import copy
from pathlib import Path

# Keys that describe where a library entry came from rather than what the device is.
# They belong to the library file format and mean nothing to a project or the builder.
_LIBRARY_ONLY = frozenset({
    "names", "fingerprint", "source", "notes", "manufacturer", "encoding",
    "remote_models", "_template_name", "_source_file", "_database_root",
})

# Power is stored either as one toggle command or as a discrete on/off pair, so the
# keys belonging to the mode that was not chosen have to go before the chosen one is
# written - otherwise switching a device from toggle to discrete leaves both behind.
_POWER_KEYS = ("power_cmd", "power_on_cmd", "power_off_cmd")


def _portable_if_possible(device):
    """Accept old project/library records only at the UI's input edge.

    Normal application callers already provide portable devices. This defensive
    migration keeps an old saved project editable without letting native fields flow
    through the widgets or back into a newly saved project.
    """
    if not device:
        return device
    from .. import device_json, project_devices

    if project_devices.is_portable(device):
        return project_devices.clean(device)
    try:
        root = device.get("_database_root")
        return device_json.to_project_device(
            device,
            str(device.get("id") or ""),
            library=Path(root) if root else None,
        )
    except (KeyError, LookupError, TypeError, ValueError):
        # A partially entered device may not have enough IR evidence to migrate yet.
        # Keep it inspectable; collection gives the precise missing-signal error.
        return device


def _carry(base: dict) -> dict:
    """The starting point for a device spec: everything the base already said.

    Both editors used to assemble a fresh dictionary out of named widget values, which
    meant anything not named was dropped on the floor. Raw codes, inputs, properties,
    numeric and states were each lost that way, found one at a time and months apart,
    and every field the library gains would have been next.

    Starting from the base and overwriting only what the widgets own inverts the
    default: a field nobody here recognises survives instead of vanishing.
    """
    spec = {key: copy.deepcopy(value) for key, value in (base or {}).items()
            if key not in _LIBRARY_ONLY}
    for key in _POWER_KEYS:
        spec.pop(key, None)
    return spec


def _still_sent(definitions, signals: dict) -> dict:
    """The definitions a command of ``signals`` is sent with."""
    used = {signal.get("protocol") for signal in signals.values()}
    return {name: definition for name, definition in (definitions or {}).items()
            if name in used}


def _attach_copied(spec: dict, copied: dict) -> None:
    """The definitions of protocols copied in with commands from another device, under
    any the device has itself (its own win where both name one). One whose commands are
    gone again, removed or with a model picked in their place, is left out."""
    copied = _still_sent(copied, spec.get("signals") or {})
    if copied:
        spec["portable_protocol_definitions"] = {
            **copied, **(spec.get("portable_protocol_definitions") or {})}


def _attach_learned(spec: dict, existing: dict, learned: dict) -> None:
    """Fold the codes this dialog brought in - learned, typed, from a file - into the
    device's signal map, with the definitions of any protocol only an IRP defines."""
    if not learned:
        return
    from .. import irp_portable

    signals = dict(spec.get("signals") or existing.get("signals") or {})
    for name, capture in learned.items():
        signals[name] = capture
    spec["signals"] = signals
    carried = irp_portable.definitions_for(learned.values())
    if carried:
        spec["portable_protocol_definitions"] = {
            **(spec.get("portable_protocol_definitions")
               or _still_sent(existing.get("portable_protocol_definitions"), signals)),
            **carried}
