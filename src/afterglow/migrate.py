"""Move a project to another remote, and say exactly what does not come with it.

A project is portable by design: devices are named commands with portable signals,
activities refer to them by role. What is not portable is what each remote can be told -
its device and activity types, the keys on its case, which pages of screen buttons and
favourites it has and what they can show, its models (skins), whether it has RF blasters, which properties it has, which signals its backend can reproduce. All of that
is in the target's profile, so migrating is reading the project against that profile.

Nothing is dropped quietly. Every rename, substitution and removal is a row in the
report, which the interface shows before anything is written, and the result is a new
project: the one it came from is left as it was.
"""
from __future__ import annotations

import logging
from copy import deepcopy

from .i18n import in_english, later, tr, translated, trn
from . import ir_protocol, ir_signal, project_devices, remotes
from .problems import say, sentence_start

LOG = logging.getLogger(__name__)

# A device or activity type the target lacks becomes the most generic one it has.
FALLBACK_DEVICE_TYPE = "HomeAppliance"
FALLBACK_ACTIVITY_TYPE = "VirtualGeneric"
# The all-off activity is the remote's own, not a type a user picks.
BUILT_IN_ACTIVITY_TYPES = {"PowerOff"}


def _row(report, subject, change, detail, sentence=None):
    """A report row; `sentence` is the same said whole, for a line of its own (the
    build's log), rather than glued from subject and detail."""
    report.append({"subject": subject, "change": change, "detail": detail,
                   "sentence": sentence or f"{subject}: {detail}"})


def _named_subject(scope: str, item: dict) -> str:
    """The device or activity a row is about."""
    name = repr(item.get("label"))
    return tr("Device {name}", name=name) if scope == "device" else \
        tr("Activity {name}", name=name)


def migrate(project: dict, target, skin=None) -> tuple[dict, list[dict]]:
    """The project rebuilt for `target` (a profile or an id), and what changed. `skin`
    is the model of it the owner chose (a 600, 650 or 665), where it is sold as several.

    Each report row is ``{"subject", "change", "detail"}``; `change` is one of
    ``renamed``, ``substituted``, ``removed``, ``hidden`` (kept in the project, not shown
    on the target) or ``todo`` (the owner has to do something before it builds); a row
    names keys and settings as the remote prints and shows them, not as a configuration
    calls them.
    """
    target = target if isinstance(target, remotes.RemoteProfile) else remotes.get(target)
    if not target.buildable:
        from .problems import say
        raise remotes.NotBuildable(say("build.read_only_move", model=target.model))
    try:
        source = remotes.for_project(project)
    except LookupError:
        source = None
    out = deepcopy(project)
    report: list[dict] = []
    settings = out.setdefault("settings", {})
    settings["remote"] = target.id

    _model(out, target, report, skin)
    _off_list(out, report)
    _keys(out, target, report, source)
    _types(out, target, report)
    _screen(out, target, report)
    _layouts(out, target, report)
    _waits_between(out, target, report)
    if source is not None:
        _favourites_form(out, source, target, report)
    if not target.can("rf_blaster"):
        _rf(out, report)
    if source is not None:
        _preferences(out, source, target, report)
    _properties(out, source, target, report)
    _tabs(out, target)
    _signals(out, target, report)
    # `_vital` is not run here, nor on opening a project: neither drops anything a
    # device cannot do without. Opening only says what is missing (dangling_said in
    # project_references); Save's warning and the build's refusal by name are where
    # something is actually dropped or stopped (decided 2026-12-11).
    return out, report


def _off_list(project, report):
    """Off naming a device the project no longer has: left by a delete from before
    deleting cleaned it. The 900 passed over it and every other remote refused to build."""
    chosen = project.get("power_off_all")
    if not chosen:
        return
    present = {str(device.get("id")) for device in project.get("devices") or []}
    kept = [did for did in chosen if str(did) in present]
    gone = len(chosen) - len(kept)
    if gone:
        project["power_off_all"] = kept
        _row(report, tr("Off"), "removed",
             trn("{n} device the project no longer has, which Off still listed",
                 "{n} devices the project no longer has, which Off still listed",
                 gone))


def _keys(project, target, report, source=None):
    label = source.key_label if source is not None else (lambda key: key)
    renamed = project_devices.rename_hard_keys(project, target.hard_key_aliases)
    if renamed:
        _row(report, tr("Physical keys"), "renamed",
             trn("{n} binding moved to the name {model} uses for that key",
                 "{n} bindings moved to the name {model} uses for that key",
                 renamed, model=target.model))
    keys = set(target.hard_keys)
    if not keys:
        return
    # One row per device and per activity, naming every key it loses: a remote with a
    # smaller keypad loses a dozen keys at once, and a row each buried everything else.
    for device in project.get("devices") or []:
        lost = []
        for command in project_devices.command_rows(device):
            if len(command) < 5 or not command[4]:
                continue
            slots = command[4] if isinstance(command[4], list) else [command[4]]
            missing = [slot for slot in slots if slot not in keys]
            if not missing:
                continue
            kept = [slot for slot in slots if slot in keys]
            command[4] = (kept if isinstance(command[4], list) else
                          (kept[0] if kept else None))
            lost += missing
        for conflict in project_devices.key_conflicts(device, target):
            _row(report, tr("Physical keys"), "todo", conflict, sentence=conflict)
        if lost:
            _row(report, _named_subject("device", device), "removed",
                 tr("keys {model} does not have: {keys}", model=target.model,
                    keys=", ".join(label(key) for key in dict.fromkeys(lost))))
    for activity in project.get("activities") or []:
        macros = activity.get("hard_macros") or {}
        lost = [slot for slot in macros if slot not in keys]
        for slot in lost:
            del macros[slot]
        if lost:
            _row(report, _named_subject("activity", activity), "removed",
                 tr("what these keys did, which {model} does not have: {keys}",
                    model=target.model, keys=", ".join(label(key) for key in lost)))
        if activity.get("bound_keys") is not None:
            activity["bound_keys"] = [key for key in activity["bound_keys"] if key in keys]


def _types(project, target, report):
    device_types = target.device_types
    if target.can("device_types"):
        # A remote that acts on a device's type (the 900, the 1100) cannot be given a
        # device without one - from a remote whose files hold none, the 688 family - and
        # no type is a safe guess: the owner picks one, the build says so until then.
        untyped = [str(device.get("label") or device.get("id"))
                   for device in project.get("devices") or [] if not device.get("type")]
        if untyped:
            _row(report, tr("Devices"), "todo",
                 tr("{devices}: no device type. Pick one in each device's editor before "
                    "building.", devices=", ".join(untyped)))
    if device_types:
        for device in project.get("devices") or []:
            kind = device.get("type")
            if kind and kind not in device_types:
                new = (FALLBACK_DEVICE_TYPE if FALLBACK_DEVICE_TYPE in device_types
                       else next(iter(device_types)))
                device["type"] = new
                _row(report, _named_subject("device", device), "substituted",
                     tr("type {type} is not on {model}; it is now {new}", type=kind,
                        model=target.model, new=new))
    activity_types = {identifier for _label, identifier in target.activity_types}
    if activity_types:
        for activity in project.get("activities") or []:
            kind = activity.get("type")
            if kind and kind not in activity_types | BUILT_IN_ACTIVITY_TYPES:
                new = (FALLBACK_ACTIVITY_TYPE if FALLBACK_ACTIVITY_TYPE in activity_types
                       else sorted(activity_types)[0])
                activity["type"] = new
                _row(report, _named_subject("activity", activity), "substituted",
                     tr("type {type} is not on {model}; it is now {new}", type=kind,
                        model=target.model, new=new))


def _model(project, target, report, chosen=None):
    """Which of the target's models the project is for (its skin: a 600, 650 or 665):
    the one the owner chose, else the project's own when the target is sold under it,
    else the target's own - which is what moving to it means, so it is not a row of the
    report ("skin 22 is not a Harmony 600 / 650 / 665's" was); and a theme folder only
    where the target offers themes."""
    settings = project["settings"]
    if chosen is not None and chosen in target.skins:
        settings["skin"] = chosen
    elif settings.get("skin") is not None and settings["skin"] not in target.skins:
        settings.pop("skin")
    # The circuit board follows the model, as the skin does: an 1100's board 0.5 is not
    # one a 900 is made on, and kept it stopped every build of the moved project.
    board = settings.get("board")
    if board is not None and (not target.board
                              or not target.same_board(board, target.board)):
        settings.pop("board")
    if settings.get("theme_folder") and "theme" not in target.settings_fields:
        _row(report, tr("Theme"), "removed",
             tr("{model} has no themes; {theme} is not used", model=target.model,
                theme=repr(settings.pop("theme_folder"))))
    for key, field, said in (
            ("background_picture", "background",
             later("{model} does not have a background picture")),
            ("slideshow_pictures", "slideshow", later("{model} does not have a slideshow"))):
        if settings.get(key) and field not in target.settings_fields:
            del settings[key]
            _row(report, tr("Your own pictures"), "removed", translated(said, model=target.model))
    if "slideshow" not in target.settings_fields:
        settings.pop("slideshow_seconds", None)


def _screen(project, target, report):
    """What a device's own page and an activity show on the screen, as far as the target
    shows it. A device's page without icons where the target draws none and without
    gaps where its pages fill their places in turn. An activity's buttons where it has
    an activity page of them, the same way; its favourites where it has them, without
    logos where it draws none (the 650's and 700's are names alone)."""
    from . import backends

    for device in project.get("devices") or []:
        page = device.get("screen_buttons")
        if not page or "screen" not in target.device_pages:
            continue
        where = _named_subject("device", device)
        if not target.screen_icons:
            icons = sum(1 for entry in page if entry and len(entry) > 2 and entry[2])
            shown = _shown_names(project)
            named = 0
            for entry in page:
                if entry and len(entry) > 2 and entry[2] and not entry[1]:
                    entry[1] = shown.get((str(device.get("id")), str(entry[0])), entry[0])
                    named += 1
            device["screen_buttons"] = page = [entry[:2] if entry else None
                                               for entry in page]
            if icons:
                _row(report, where, "removed", _icons_said(icons, target, named, 0))
        if None in page and not backends.screen_gaps(target):
            device["screen_buttons"] = [entry for entry in page if entry is not None]
            _row(report, where, "substituted",
                 tr("gaps between screen buttons closed up: {model} leaves no place on "
                    "its screen empty", model=target.model))
    pages = set(target.activity_pages)
    for activity in project.get("activities") or []:
        where = _named_subject("activity", activity)
        if activity.get("screen_groups") and not target.screen_groups:
            if "screen_buttons" in pages:
                _one_list(project, activity, target, where, report)
            else:
                count = sum(entry is not None for _name, group
                            in activity.pop("screen_groups") for entry in group)
                _row(report, where, "removed",
                     trn("{n} screen button: {model} has no page of them",
                         "{n} screen buttons: {model} has no page of them",
                         count, model=target.model))
        buttons = activity.get("soft_buttons")
        if buttons and "screen_buttons" not in pages:
            count = sum(entry is not None for entry in activity.pop("soft_buttons"))
            _row(report, where, "removed",
                 trn("{n} screen button: {model} has no page of them",
                     "{n} screen buttons: {model} has no page of them",
                     count, model=target.model))
        if (buttons or activity.get("screen_groups")) and not target.screen_icons \
                and "screen_buttons" in pages:
            icons, named, nameless = _labels_alone(project, activity)
            if icons:
                _row(report, where, "removed", _icons_said(icons, target, named, nameless))
        if buttons and "screen_buttons" in pages:
            if None in buttons and not backends.screen_gaps(target):
                activity["soft_buttons"] = [entry for entry in buttons if entry is not None]
                _row(report, where, "substituted",
                     tr("gaps between screen buttons closed up: {model} leaves no place on "
                        "its screen empty", model=target.model))
        favourites = [key for key in ("image_buttons", "channels") if activity.get(key)]
        if favourites and not target.has_favourites:
            for key in favourites:
                count = len(activity.pop(key))
                _row(report, where, "removed",
                     trn("{n} favourite: {model} has no favourites",
                         "{n} favourites: {model} has no favourites",
                         count, model=target.model)
                     if key == "image_buttons" else
                     trn("{n} channel: {model} has no favourites",
                         "{n} channels: {model} has no favourites",
                         count, model=target.model))
        elif favourites and not target.favourite_logos:
            logos = 0
            for entry in activity.get("image_buttons") or []:
                if len(entry) > 3 and entry[3]:
                    entry[3], logos = "", logos + 1
            for entry in activity.get("channels") or []:
                if len(entry) > 2 and entry[2]:
                    entry[2], logos = "", logos + 1
            if logos:
                _row(report, where, "removed",
                     trn("{n} favourite logo: {model}'s favourites are names alone",
                         "{n} favourite logos: {model}'s favourites are names alone",
                         logos, model=target.model))


def _one_list(project, activity, target, where, report):
    """The 1100's groups of an activity's buttons (its screen's tabs) as the one list a
    remote without groups builds. Each group repeats the sidebar's buttons, and the
    builders that flatten them showed the sidebar once a group; and the 1100 draws a
    button at a place of its own (a digit, Play) by that place, with no label, so it
    was a blank button there. Each button is listed once, and one drawn by its place
    takes its command's name."""
    groups = activity.pop("screen_groups")
    shown = _shown_names(project)
    listed, seen = list(activity.get("soft_buttons") or []), set()
    repeats = named = 0
    for _name, buttons in groups:
        for entry in buttons:
            if entry is None:
                continue
            if isinstance(entry, dict):
                place = entry.get("slot")
                entry = {key: value for key, value in entry.items()
                         if key not in ("slot", "position")}
                key = repr(sorted(entry.items()))
                if key in seen:
                    repeats += 1
                    continue
                seen.add(key)
                if place and not entry.get("label") and not entry.get("icon") \
                        and entry.get("command") and not entry.get("macro"):
                    name = shown.get((str(entry.get("device")), str(entry["command"])))
                    if name:
                        entry["label"], named = name, named + 1
            listed.append(entry)
    activity["soft_buttons"] = listed
    said = [trn("{n} groups of screen buttons made one list of {count}: {model} shows no groups",
                len(groups), count=sum(entry is not None for entry in listed),
                model=target.model)]
    if repeats:
        said.append(trn("{n} repeated in more than one group is listed once",
                        "{n} repeated in more than one group are listed once",
                        repeats))
    if named:
        said.append(trn("{n} that the remote drew by its place (digits, Play) now shows its "
                        "command's name",
                        "{n} that the remote drew by their place (digits, Play) now show their "
                        "command's name",
                        named))
    _row(report, where, "substituted", "; ".join(said))


def _shown_names(project) -> dict:
    """{(device id, command): the name its button shows} - the command's label where
    its device gives one, else its own name, both as Logitech's software had them."""
    return {(str(device.get("id")), str(row[0])): (row[1] if len(row) > 1 and row[1]
                                                    else row[0])
            for device in project.get("devices") or []
            for row in device.get("commands") or [] if row}


def _labels_alone(project, activity) -> tuple[int, int, int]:
    """An activity's screen buttons (and the 1100's groups of them) without icons, for a
    remote that draws labels alone: a button that was an icon alone takes its command's
    name, or it would be blank. How many icons went, how many buttons took a name, and
    how many had none to take (a sequence of steps)."""
    shown = _shown_names(project)
    icons = named = nameless = 0
    lists = [activity.get("soft_buttons") or []]
    lists += [buttons for _name, buttons in activity.get("screen_groups") or []]
    for entries in lists:
        for at, entry in enumerate(entries):
            if entry is None:
                continue
            if isinstance(entry, dict):
                icon = entry.pop("icon", None)
                label, command = entry.get("label"), (None if entry.get("macro")
                                                      else entry.get("command"))
                device = entry.get("device")
            else:
                entry = entries[at] = list(entry)
                icon = entry[3] if len(entry) > 3 else None
                if icon:
                    entry[3] = ""
                label, device, command = entry[0], entry[1], entry[2]
            if not icon:
                continue
            icons += 1
            if label:
                continue
            name = shown.get((str(device), str(command))) if command else None
            if not name:
                nameless += 1
                continue
            if isinstance(entry, dict):
                entry["label"] = name
            else:
                entry[0] = name
            named += 1
    return icons, named, nameless


def _icons_said(icons: int, target, named: int, nameless: int) -> str:
    said = [trn("{n} screen button icon: {model} draws labels alone",
                "{n} screen button icons: {model} draws labels alone",
                icons, model=target.model)]
    # tr: these follow "12 screen button icons: ... draws labels alone; "
    if named:
        said.append(trn("{n} that had no label now shows its command's name",
                        "{n} that had no label now show their command's name",
                        named))
    if nameless:
        said.append(trn("{n} that had no label has no command to name it by - give it a label in "
                        "the activity's Screen buttons",
                        "{n} that had no label have no command to name them by - give each a "
                        "label in the activity's Screen buttons",
                        nameless))
    return "; ".join(said)


def _layouts(project, target, report):
    """Sound and Picture pages where the target has none: kept in the project, not
    shown there. Their commands stay on the devices."""
    if target.layout_kinds():
        return
    named = [str(device.get("label") or device.get("id"))
             for device in project.get("devices") or [] if device.get("layout_buttons")]
    named += [str(activity.get("label") or activity.get("id"))
              for activity in project.get("activities") or [] if activity.get("layouts")]
    if named:
        _row(report, tr("Sound and Picture pages"), "hidden",
             tr("not shown on {model}: {names}. Their commands stay.", model=target.model,
                names=", ".join(named)))


def _waits_between(project, target, report):
    """A wait between devices (the 650's and 700's) where the remote has none: the One,
    800, 900 and 1100 have no such setting, and the 5xx format keeps no place for it - a
    5xx wait names one device and holds no other (measured on the 555's firmware,
    afterglow-research/danny-checks-2026-12-17). Kept in the project, so moving back
    brings it again."""
    if "inter_device_delay" in target.timing_fields:
        return
    named = [str(device.get("label") or device.get("id"))
             for device in project.get("devices") or [] if device.get("inter_device_delay")]
    if named:
        _row(report, tr("Waits between devices"), "hidden",
             tr("not used on {model}, which has no wait between devices: {names}. Kept in the "
                "project.", model=target.model, names=", ".join(named)))


def _favourites_form(project, source, target, report):
    """Favourites that are another thing on the target: a Media list becoming pages of
    logo buttons, pages becoming a list of names. Each profile says what its are
    (interface.favourites.form); nothing is said where either says nothing."""
    if not target.has_favourites:
        return                                  # removed instead (_screen)
    was = (source.interface.get("favourites") or {}).get("form")
    now = (target.interface.get("favourites") or {}).get("form")
    if not was or not now or was == now:
        return
    count = sum(1 for activity in project.get("activities") or []
                if activity.get("image_buttons") or activity.get("channels"))
    if count:
        _row(report, tr("Favourites"), "substituted",
             # tr: {now} and {was} are what a remote's favourites are: "a list of names"
             trn("{n} activity's favourites become {now} ({model}'s are {was}).",
                 "{n} activities' favourites become {now} ({model}'s are {was}).",
                 count, now=translated(now), model=source.model, was=translated(was)))


def _rf(project, report):
    rf = project.get("settings", {}).get("rf")
    if isinstance(rf, dict) and (rf.get("receivers") or rf.get("assign")):
        project["settings"]["rf"] = "front"
        _row(report, tr("RF blasters"), "removed",
             trn("{n} paired blaster: the remote has no RF; every device now uses its own "
                 "infrared",
                 "{n} paired blasters: the remote has no RF; every device now uses its own "
                 "infrared",
                 len(rf.get("receivers") or [])))


def _preferences(project, source, target, report):
    """Keep the remote's own settings the target has, as long as their value fits it."""
    from . import preferences
    settings = project.get("settings", {})
    wanted = preferences.definitions(target)
    dropped = []
    for key in preferences.definitions(source):
        if key not in settings:
            continue
        definition = wanted.get(key)
        value = str(settings[key])
        fits = definition is not None and (
            value in {v for _label, v in preferences.choices(definition)}
            if definition.get("choices") else
            value.isdigit() and preferences.bounds(definition)[0] <= int(value)
            <= preferences.bounds(definition)[1])
        if not fits:
            del settings[key]
            dropped.append(key)
    if dropped:
        # as the Remote Settings tab names them - "Time format", not "time_format"
        names = [translated((preferences.definitions(source).get(key) or {}).get("label") or "")
                 or key.replace("_", " ").capitalize() for key in dropped]
        _row(report, tr("Remote's own settings"), "removed",
             trn("{settings}: {model} does not have this setting, or not with its value",
                 "{settings}: {model} does not have these settings, or not with their value",
                 len(dropped), settings=", ".join(names), model=target.model))


def _properties(project, source, target, report):
    """Remove what the source remote has and the target does not.

    A property neither profile declares - per-command timing, or something nobody has
    catalogued yet - is carried, as everything unrecognised is: unknown is not absent.
    """
    from . import properties
    if not target.properties or source is None or not source.properties:
        return                       # nothing to compare against: judge nothing
    theirs, ours = properties.catalog(target), properties.catalog(source)
    for scope, items in (("device", project.get("devices") or []),
                         ("activity", project.get("activities") or [])):
        known, had = set(theirs.get(scope, {})), set(ours.get(scope, {}))
        for item in items:
            values = item.get("properties") or {}
            for name in [name for name in values if name in had and name not in known]:
                del values[name]
                _row(report, _named_subject(scope, item), "removed",
                     tr("property {name}: {model} does not have it", name=name,
                        model=target.model))


def _tabs(project, target):
    """An imported activity's properties are all it has (`properties_complete`), said of
    the remote it came from. Where that one's activities have no tabs and the target's
    do, none of the tabs is among them: the activity would show its page of buttons alone,
    with its favourites nowhere. It gets the target's own for its type instead."""
    flags = {tab["flag"] for tab in (target.activity_screens or {}).get("tabs") or []}
    for activity in project.get("activities") or []:
        if flags and activity.get("properties_complete") and \
                not flags & set(activity.get("properties") or {}):
            del activity["properties_complete"]


def _capability(target):
    from . import backends
    try:
        capability = getattr(backends.for_profile(target), "capability", None)
    except (LookupError, TypeError):
        capability = None
    return capability if callable(capability) else None


def unsendable(project, target) -> list[tuple[dict, list[tuple[str, str]]]]:
    """Each device with commands `target` cannot send, and those commands with why."""
    capability = _capability(target)
    if capability is None:
        return []
    shared = ir_protocol.catalog()
    out = []
    for device in project.get("devices") or []:
        library = {**shared, **(device.get("portable_protocol_definitions") or {})}
        lost = []
        for name, signal in (device.get("signals") or {}).items():
            verdict = capability(signal, target, library=library)
            if not verdict.get("supported"):
                lost.append((name, verdict.get("reason", "")))
        if lost:
            out.append((device, lost))
    return out


# A backend's reason a command cannot be sent is written for whoever reads its code
# ("an opaque command from another remote has no meaning to lower"). What the person
# reads is one of these; the backend's reason goes to the log.
# tr: each is put in brackets after "the ... cannot send it"
_PLAIN_REASONS = (
    (("extender",), later("it goes through the wireless extender, which Afterglow cannot use yet")),
    (("opaque",), later("its code is in another remote's own format")),
    (("unmodulated", "without a carrier"),
     later("it is sent without a carrier, which this remote cannot do")),
    (("carrier",), later("its carrier frequency is outside what this remote can send")),
    (("toggle", "sender state", "each press"),
     later("it changes with every press in a way this remote cannot copy")),
    (("hold",), later("what it does while a key is held is more than this remote can copy")),
    (("exceeds", "too long", "longer", "too many", "does not fit", "past"),
     later("its signal is longer than this remote can hold")),
    (("no signal", "nothing to play", "renders to nothing", "empty"),
     later("no code was saved for it")),
)


def plain_reason(reason: str) -> str:
    """Why a command cannot be sent, in words for the person."""
    folded = in_english(str(reason or "")).casefold()    # the words above are English
    for words, plain in _PLAIN_REASONS:
        if any(word in folded for word in words):
            return translated(plain)
    return tr("this remote cannot send this kind of code")


def _vital(device: dict, names: set[str]) -> list[str]:
    """Which of these commands a device cannot do without: its power commands, the ones
    that switch its inputs (each command among an input's steps), and the one that
    finishes a channel number."""
    from . import project_references as refs
    vital = {ref.name for ref in refs.walk({"devices": [device]})
             if ref.kind == refs.COMMAND and ref.holder is device
             and ref.part in (*refs.POWER_FIELDS, "input", "finish")}
    return sorted(name for name in names if name in vital)


def without_unsendable(project: dict, target) -> tuple[dict, list[str]]:
    """The project as `target` can send it, and a line for each command left out.

    A Sony TV read from a 900 configuration kept its commands as the 900's own Codes,
    and a Harmony 650 build of it stopped at the first one with "an opaque command has no
    portable IR meaning to lower", naming neither the device nor the command. A command
    the remote cannot send is now left out of the build, as moving the project to that
    remote leaves it out, and said by name. One the device cannot work without - its
    power, an input, the end of a channel number - stops the build instead, by name.
    """
    lost = unsendable(project, target)
    if not lost:
        return project, []
    for device, commands in lost:
        vital = _vital(device, {name for name, _reason in commands})
        if vital:
            from .problems import Problem
            reason = dict(commands)[vital[0]]
            raise Problem(
                tr("The {model} cannot send {commands} for '{device}' ({reason}), and the device "
                   "cannot work without it. Delete the device and add it again with Find model, "
                   "or learn the command from the original remote.",
                   model=_named(target, project), commands=", ".join(vital),
                   device=device.get("label"), reason=plain_reason(reason)),
                details=f"{device.get('label')!r} / {vital[0]}: {reason}")
    out, report = deepcopy(project), []
    _signals(out, target, report)
    # a device controlled through a wireless extender may lose every command it has
    reasons = {str(device.get("id")): commands[0][1] for device, commands in lost
               if any(ir_signal.through_extender((device.get("signals") or {}).get(name) or {})
                      for name, _reason in commands)}
    silent = [device for device in out.get("devices") or [] if not device.get("signals")
              and str(device.get("id")) in reasons]
    if silent and not any(device.get("signals") for device in out["devices"]):
        from .problems import Problem
        raise Problem(say("build.nothing_to_send", model=_named(target, project),
                          reason=plain_reason(reasons[str(silent[0].get("id"))])))
    return out, [say("left_out.device", device=f"'{device.get('label')}'",
                     model=_named(target, project),
                     reason=plain_reason(reasons[str(device.get("id"))]))
                 for device in silent] + [row["sentence"] for row in report]


def _named(target, project) -> str:
    """The remote by the model the project is for - "Harmony 650", not the profile's
    shared "Harmony 600 / 650 / 665"."""
    return remotes.model_name(target, (project.get("settings") or {}).get("skin"))


def _signals(project, target, report):
    """Commands the target's backend cannot reproduce are taken out, each one listed."""
    if _capability(target) is None:
        _row(report, tr("Infrared"), "substituted",
             tr("not checked: {model}'s backend cannot say what it reproduces",
                model=target.model),
             say("left_out.not_checked", model=target.model))
        return
    removed: set[tuple[str, str]] = set()
    for device, lost in unsendable(project, target):
        signals = device.get("signals") or {}
        gone = {name for name, _reason in lost}
        removed |= {(str(device.get("id")), name) for name in gone}
        device["signals"] = {k: v for k, v in signals.items() if k not in gone}
        device["commands"] = [c for c in device.get("commands") or [] if c[0] not in gone]
        for name, reason in lost:
            LOG.info("%s / %s left out for the %s: %s", device.get("label"), name,
                     target.model, reason)
            _row(report, f"'{device.get('label')}'", "removed",
                 tr("{command} - the {model} cannot send this command ({reason}). Learn it "
                    "again, or add the device again with Find model.", command=name,
                    model=_named(target, project), reason=plain_reason(reason)),
                 say("left_out.command", command=name, device=f"'{device.get('label')}'",
                     model=_named(target, project), reason=plain_reason(reason)))
    if removed:
        _references(project, removed, report)


def _references(project, removed, report):
    """Take out what still sends a removed command, wherever it is - an activity's steps,
    keys, buttons, screen pages, favourites and layouts, a device's own power, inputs,
    states and page (project_references) - so the project still builds, each one
    said."""
    from . import project_references as refs
    gone = []
    for did in sorted({did for did, _name in removed}):
        names = [name for other, name in removed if other == did]
        gone += refs.remove(project, refs.COMMAND, did, names)
    holders = []
    for ref in gone:
        if ref.holder is not None and all(ref.holder is not h for h in holders):
            holders.append(ref.holder)
    for holder in holders:
        mine = [ref for ref in gone if ref.holder is holder]
        is_activity = any(holder is a for a in project.get("activities") or [])
        # as project_references says it, whose places are told apart from it below
        holder_name = (tr("activity {name}", name=f"'{holder.get('label')}'") if is_activity else
                       tr("device {name}", name=f"'{holder.get('label')}'"))
        subject = sentence_start(holder_name)
        keys = holder.get("hard_macros") or {} if is_activity else {}
        for slot in dict.fromkeys(ref.part for ref in mine if ref.container == "hard_macros"):
            _row(report, subject, "removed",
                 tr("what {key} did: it sent a command this remote cannot send", key=slot)
                 if slot not in keys else
                 tr("some steps on {key}: it sent a command this remote cannot send", key=slot),
                 say("left_out.key" if slot not in keys else "left_out.key_steps",
                     slot=slot, holder=holder_name))
        buttons = {ref.where for ref in mine if ref.container == "soft_buttons"}
        if buttons:
            _row(report, subject, "removed",
                 trn("{n} touchscreen button that sent a command this remote cannot send",
                     "{n} touchscreen buttons that sent a command this remote cannot send",
                     len(buttons)),
                 say("left_out.button", holder=holder_name) if len(buttons) == 1 else
                 say("left_out.buttons", count=len(buttons), holder=holder_name))
        prefix = f"{holder_name}, "
        for where in dict.fromkeys(ref.where for ref in mine
                                   if ref.container not in ("hard_macros", "soft_buttons")):
            _row(report, subject, "removed",
                 tr("{place}: it sent a command this remote cannot send",
                    place=where.removeprefix(prefix)),
                 say("left_out.step", where=where))
