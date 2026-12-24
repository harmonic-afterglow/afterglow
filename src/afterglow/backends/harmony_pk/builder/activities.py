"""Harmony PK activity XML: roles, power, macros and on-screen buttons.

An activity names the devices that play each role (display, volume, control), the
actions to run when it starts and stops, and any per-activity button overrides.
"""
from .actions import (_a_send, _a_setvalue, _action,
                      digit_command)
from .codes import esc
from ....i18n import tr

VOLUME_SLOTS = ("VolumeUp", "VolumeDown", "VolumeMute")
# Modest property set for a TV-watching activity (matches the factory VirtualTelevisionN).
# The properties a new activity gets. A real config carries many more (which help pages
# to hide, how the guide button behaves, whether unused devices power off); an imported
# activity keeps its own via `act["properties"]`.
_ACT_DEFAULTS = {
    "PowerOffUnusedDevices": "True",
    "ActivityStartPage": "Numbers",
    "ChannelButtonBehaviour": "BasicChannels",
    "ControlGroup_Hard Buttons": "True",
}


def _defaults_for(remote=None) -> dict:
    """The new-activity defaults this remote has, under the name it spells them with.

    Models spell some properties differently - the Harmony 1100 writes
    ControlGroup_HardButtons where the 900 writes ControlGroup_Hard Buttons - and a
    default the remote does not declare at all is not one of its settings.
    """
    declared = set(vocabulary_profile(remote).properties.get("activity") or {})
    if not declared:
        return dict(_ACT_DEFAULTS)
    by_squashed = {name.replace(" ", ""): name for name in declared}
    return {by_squashed[name.replace(" ", "")]: value
            for name, value in _ACT_DEFAULTS.items()
            if name.replace(" ", "") in by_squashed}


def _screen_tabs(act, remote=None) -> dict:
    """The tabs a new activity's screen has (`RemoteProfile.activity_tabs`), and the one
    it opens on (`RemoteProfile.start_screen`)."""
    profile = vocabulary_profile(remote)
    tabs = getattr(profile, "activity_tabs", None)
    flags = tabs(act) if tabs else {}
    screens = getattr(profile, "activity_screens", None) or {}
    shown = [tab["group"] for tab in screens.get("tabs") or [] if tab["flag"] in flags]
    start = profile.start_screen(shown) if shown else None
    if start and screens.get("start_property"):
        flags[screens["start_property"]] = start
    return flags


def _act_props(act, remote=None):
    # An imported activity's properties are complete as they are: adding a default the
    # configuration did not have changes what the remote does with it.
    defaults = {} if act.get("properties_complete") else {
        **_defaults_for(remote), **_screen_tabs(act, remote)}
    props = {**defaults, **(act.get("properties") or {})}
    # A tab the remote cannot do without (the 1100's Numbers) is on, whatever the
    # activity says - also for one imported from an older build that switched it off,
    # which left a tester's activities a blank blue screen.
    required = getattr(vocabulary_profile(remote), "required_tabs", None)
    if required:
        props.update(required(props))
    return ("<Properties>"
            + "".join(f'<Property name="{esc(k)}">{esc(str(v))}</Property>'
                      for k, v in props.items())
            + "</Properties>")

def _slot_map(spec):
    """{ hard-button slot -> command Name } for a device, from its commands' hardslots."""
    m = {}
    for name, _l, _a, _c, hard in spec["commands"]:
        if not hard:
            continue
        for slot in (hard if isinstance(hard, (list, tuple)) else [hard]):
            m.setdefault(slot, name)
    return m


def _default_hard_buttons(act, by_id):
    """Hard-key assignments implied by an activity's portable roles and devices.

    These do not need to be serialized as activity macros. Keeping this calculation in
    one place lets import distinguish an actual override from the ordinary key routing
    that the builder will reconstruct itself.
    """
    disp, ctrl = act.get("display"), act.get("control")
    vol = act.get("volume", disp)
    vmap = _slot_map(by_id[vol]) if vol in by_id else {}
    cmap = _slot_map(by_id[ctrl]) if ctrl in by_id else {}
    buttons = {}
    for slot in VOLUME_SLOTS:
        if slot in vmap:
            buttons[slot] = (vol, vmap[slot])
    for slot, command in cmap.items():
        buttons.setdefault(slot, (ctrl, command))
    return buttons

# Action builders. The firmware's Action vocabulary is SendCommand, SetValue, SendDelay
# and SendNumber, confirmed in HAO.lua. Used by EnterActions, LeaveActions and macros.


def _known_activity_types(remote=None):
    """The activity types this model's firmware has. PowerOff is not one of them - it
    is the everything-off scene, which the format writes as an activity.

    Asked of the remote being built for, not of a list kept here: the types come out of
    each model's own firmware, so what is valid depends on which remote this is.
    """
    from .... import vocabulary
    return {value for _label, value in vocabulary.activity_types(remote)} | {"PowerOff"}


def _did_you_mean(names) -> str:
    return tr("Did you mean {names}?", names=", ".join(names))


def _check_activity_type(value, label, remote=None):
    known = _known_activity_types(remote)
    if not known or value in known:
        return
    close = sorted(n for n in known if value[:10].lower() in n.lower())[:4]
    model = getattr(vocabulary_profile(remote), "model", tr("this remote"))
    raise ValueError(
        tr("Activity {activity} is of type {type}, which {remote} does not have.",
           activity=repr(label), type=repr(value), remote=model) + " "
        + (_did_you_mean(close) if close else
           tr("The types it does have are listed in its profile.")))


def vocabulary_profile(remote=None):
    """The profile whose vocabulary applies, or None if it cannot be resolved.

    The caller wants a model name for a message, so an unknown or unreadable profile is
    worth falling back on rather than raising. Named exceptions only: this used to catch
    everything, which would have swallowed a genuine fault in profile loading and
    reported it as "this remote".
    """
    from .... import vocabulary
    try:
        return vocabulary.for_remote(remote)
    except (LookupError, OSError, ValueError):
        return None


def _known_icons():
    """The glyph names the remote actually has, from the extracted artwork."""
    from .... import paths
    folder = paths.icons("buttons")
    return {path.stem for path in folder.glob("*.png")} if folder.is_dir() else set()


def _check_icon(name, label):
    """An <Icon> names a glyph in the remote's firmware. A name it does not have draws
    nothing at all, and the button looks broken rather than plain."""
    known = _known_icons()
    # Case is not part of the name: Logitech's own configurations ask for `subtitle`
    # where the artwork is `Subtitle`, and 8 of 11 from one owner could not be rebuilt
    # because of it. The configuration's spelling is kept; only the check is lenient.
    if not known or name.lower() in {item.lower() for item in known}:
        return
    close = sorted(n for n in known if name.lower() in n.lower()
                   or n.lower() in name.lower())[:4]
    raise ValueError(
        tr("Button {button} asks for the icon {icon}, which the remote does not have.",
           button=repr(label), icon=repr(name)) + " "
        + (_did_you_mean(close) if close else
           tr("See {folder} for the names it does have.", folder="icons/buttons/")))


def _held_command(macro) -> bool:
    """A macro that is only one held command: a key bound straight to it."""
    return (len(macro) == 1 and len(macro[0]) == 4 and macro[0][0] == "command"
            and macro[0][3] == "Hold")


def _screen_groups(act, by_id, remote=None) -> list:
    """The activity's touchscreen pages as they are written: its own `screen_groups`,
    and on the tabs it shows, each fixed place it leaves unset filled from its main
    device (`RemoteProfile.place_defaults`) - Play with the device's Play, 7 with its 7.
    Not stored in the project, so a place follows the device when the activity's main
    device changes; an imported activity is left exactly as it is."""
    groups = [[name, list(buttons)] for name, buttons in act.get("screen_groups") or []]
    profile = vocabulary_profile(remote)
    fill = getattr(profile, "place_defaults", None)
    for group, places in (fill(act, by_id) if fill else {}).items():
        existing = next((entry for entry in groups if entry[0] == group), None)
        if existing is None:
            existing = [group, []]
            groups.append(existing)
        taken = {button.get("slot") for button in existing[1]}
        existing[1].extend(dict(button, slot=place) for place, button in places.items()
                           if place not in taken)
    return groups


def _screen_groups_xml(act, screen_groups):
    """An activity's touchscreen pages, page by page (the Harmony 1100's layout).

    Returns (the ControlGroups' XML, the ActionLists their macro buttons need). A place
    set to `blank` is one the owner emptied: nothing is written, so the remote dims it,
    and no default fills it.
    """
    groups, action_lists = [], []
    for g, (name, buttons) in enumerate(screen_groups):
        out = []
        for b, button in enumerate(buttons):
            if button.get("blank"):
                continue
            if button.get("macro"):
                aid = f'{act["id"]}_screen{g}_{b}'
                action_lists.append(f'<ActionList name="{aid}">'
                                    + "".join(_action(s) for s in button["macro"])
                                    + '</ActionList>')
            else:
                aid = f'{button["device"]}_{esc(button["command"])}_Hold'
            label = button.get("label") or ""
            if button.get("icon"):
                _check_icon(button["icon"], label)
            slot = f' name="{esc(button["slot"])}"' if button.get("slot") else ""
            out.append(f'<Button{slot}>'
                       + (f'<Label>{esc(label)}</Label>' if label else '<Label />')
                       + (f'<Icon>{esc(button["icon"])}</Icon>' if button.get("icon") else '')
                       + (f'<Position>{button["position"]}</Position>'
                          if button.get("position") is not None else '')
                       + f'<ActionId>{aid}</ActionId></Button>')
        groups.append(f'<ControlGroup name="{esc(name)}">{"".join(out)}</ControlGroup>')
    return "".join(groups), action_lists


def _favourite_numbers(favourites) -> list[str]:
    """Each favourite's <Number>, shared only by channels dialling the same digits.

    A tap sends the remote only the number (SendChannel), and the remote keeps an
    activity's favourites in a table by number (Activity.lua), so two alike are one
    favourite: both run whichever came last. Logitech repeats a station on several
    pages with different pictures. Those slots share the same activity-wide dial
    settings and can safely share a number. A channel is its own number; a command or
    a macro has none, so it goes by its label - " 2", " 3" added where that is taken,
    by another favourite or by a channel of that number. The remote shows the logo or
    the label, never this.
    """
    # All channel slots in this activity share the same dial settings, even
    # when their labels differ. Reserve their digits before naming other actions.
    taken = {str(payload) for _label, kind, payload, _image in favourites
             if kind == "channel"}
    out = []
    for label, kind, payload, _image in favourites:
        if kind == "channel":
            out.append(str(payload))
            continue
        number, n = str(label), 2
        while number in taken:
            number, n = f"{label} {n}", n + 1
        taken.add(number)
        out.append(number)
    return out


def _numeric_dials(numeric, number: str) -> list | None:
    """What the remote sends to dial `number` through a device's <Numeric> block, as
    `[(DeviceId, Command, Modifier, Duration)]`, by the firmware's own rules
    (`Numeric.lua` generateActions: Start, zeros up to FixedDigits, GreaterTen or
    GreaterHundred, each digit's First/Middle/Last action, Finish) - or None where it
    would send something other than plain commands, or nothing."""
    if numeric is None or not number.isascii() or not number.isdigit() or len(number) > 6:
        return None

    def actions(tag):
        found = numeric.find(tag)
        return [] if found is None else found.findall("Action")

    digits = {}
    for place in ("FirstDigit", "MiddleDigit", "LastDigit"):
        for digit in numeric.findall(f"{place}/Digit"):
            chosen = digit.findall("Action")
            if chosen:                       # the last action of a digit is the one kept
                digits.setdefault(digit.get("value"), {})[place] = chosen[-1]

    def digit(value, order):
        held = digits.get(value, {})
        return next((held[place] for place in order if place in held), None)

    first = ("FirstDigit", "MiddleDigit", "LastDigit")
    middle = ("MiddleDigit", "LastDigit", "FirstDigit")
    last = ("LastDigit", "MiddleDigit", "FirstDigit")
    out = list(actions("Start"))
    value = int(number)
    out += [digit("0", first)] * max(0, int(numeric.findtext("FixedDigits") or 0)
                                       - len(str(value)))
    if value < 10:
        out.append(digit(number[0], first))
    else:
        out += actions("GreaterTen") if value < 100 else actions("GreaterHundred")
        width = len(str(value))
        out.append(digit(number[0], first))
        out += [digit(number[at], middle) for at in range(1, width - 1)]
        out.append(digit(number[width - 1], last))
    out += actions("Finish")
    sends = []
    for action in out:
        if action is None or action.findtext("Operation/Name") != "SendCommand":
            return None
        params = {p.get("name"): p.text for p in action.findall("Operation/Parameter")}
        sends.append((params.get("DeviceId"), params.get("Command"),
                      params.get("Modifier"), params.get("Duration")))
    return sends or None


def _dialled_steps(by_id, ctrl, number: str, confirm) -> list | None:
    """The `(DeviceId, Command)` sends a channel favourite's own steps make: the control
    device's digit keys, then the key after the number."""
    names = [digit_command(by_id[ctrl], d) for d in number]
    if any(name is None for name in names):
        return None
    sends = [(str(ctrl), name) for name in names]
    if isinstance(confirm, (list, tuple)) and len(confirm) >= 2:
        sends.append((str(confirm[0]), confirm[1]))
    elif confirm:
        sends.append((str(ctrl), confirm))
    return sends


def _gen_activity(act, by_id, remote=None, numerics=None):
    """An activity = a scene. `act` keys:
        id, label, type?,
        display  device id -> DISPLAY role (the screen),
        control  device id -> DEFAULT role + all non-volume hard keys,
        volume?  device id -> VOLUME role + volume/mute hard keys (defaults to display),
        input?   (deviceId, InputStateValue) to jump on enter (e.g. TV -> HDMI2, AVR -> MD),
        leave?   [action-step, ...] actions to run when the activity is left (LeaveActions),
        soft_buttons? [ (Label, deviceId, command[, icon])                      single-cmd button
                        | {label, device, command, icon?}                        single-cmd button
                        | {label, icon?, macro:[action-step,...]}                macro button
                        | None ]                                     a place left empty
        screen_groups? [ [group name, [ {slot?, label, icon?, position?,
                                         device, command | macro}, ...]], ...]
                       touchscreen pages as the Harmony 1100 keeps them; replaces
                       soft_buttons when present,
        channels?, channel_confirm?, channels_via_numeric?  (favorite channels).
    Returns (activity_xml, [extra ActionList xml]) -- macros need their own named ActionLists.
    Every distinct non-AlwaysOn device among {display, volume, control} powers on."""
    disp, ctrl = act.get("display"), act.get("control")
    vol = act.get("volume", disp)                  # volume can ride a 3rd device (e.g. an AVR)
    buttons = _default_hard_buttons(act, by_id)
    # An imported activity binds exactly the keys it bound; routing the rest from its
    # devices would make keys Logitech left alone start sending commands.
    if act.get("bound_keys") is not None:
        bound = set(act["bound_keys"])
        buttons = {slot: target for slot, target in buttons.items() if slot in bound}
    macro_als = []                                  # extra ActionLists this activity needs
    
    hard_macros = act.get("hard_macros", {})
    # A macro may claim a hard key the control device does not otherwise use - putting
    # "dim the lights" on an unused colour button is the whole point. Iterating only
    # over the keys a device already occupies dropped those macros without a word.
    for slot in hard_macros:
        buttons.setdefault(slot, (ctrl, None))
    btn_xml = ""
    for slot, (dev, cmd) in buttons.items():
        if slot in hard_macros and _held_command(hard_macros[slot]):
            # One held command is that command's own ActionList, as Logitech binds it.
            _kind, target, command, *_hold = hard_macros[slot][0]
            btn_xml += (f'<Button name="{slot}"><Label /><ActionId>{target}_{esc(command)}'
                        f'_Hold</ActionId></Button>')
        elif slot in hard_macros:
            macro = hard_macros[slot]
            aid = f'{act["id"]}_hardmacro_{slot}'
            macro_als.append(f'<ActionList name="{aid}">' + "".join(_action(s) for s in macro) + '</ActionList>')
            btn_xml += f'<Button name="{slot}"><Label /><ActionId>{aid}</ActionId></Button>'
        elif cmd:
            btn_xml += f'<Button name="{slot}"><Label /><ActionId>{dev}_{esc(cmd)}_Hold</ActionId></Button>'
            
    roles = [("DISPLAY", disp), ("VOLUME", vol), ("DEFAULT", ctrl)]
    extra_roles = act.get("roles", {})
    for r_name, r_dev in extra_roles.items():
        roles.append((r_name, r_dev))
        
    role_xml = "".join(f'<Role><Name>{r}</Name><DeviceId>{d}</DeviceId>'
                       f'<Presentation /></Role>' for r, d in roles if d)
    # touchscreen soft buttons (activity UI). An <Icon>NAME</Icon> renders the CUSTOM_NAME glyph;
    # a macro button gets its own multi-Action ActionList that the button's ActionId points at.
    soft = list(act.get("soft_buttons") or [])
    while soft and soft[-1] is None:                 # nothing after the last button
        soft.pop()
    soft_xml = ""
    if soft:
        btns = []
        for i, sb in enumerate(soft):
            if sb is None:                           # a gap: no button takes position i
                continue
            icon = macro = dev = cmd = label = None
            if isinstance(sb, dict):
                label = sb["label"]; icon = sb.get("icon")
                macro = sb.get("macro"); dev = sb.get("device"); cmd = sb.get("command")
            else:                                    # tuple: (label, dev, cmd[, icon])
                label, dev, cmd = sb[0], sb[1], sb[2]
                icon = sb[3] if len(sb) > 3 else None
            if macro:                                # multi-step -> dedicated ActionList
                aid = f'{act["id"]}_macro{i}'
                macro_als.append(f'<ActionList name="{aid}">'
                                 + "".join(_action(s) for s in macro) + '</ActionList>')
            else:
                aid = f'{dev}_{esc(cmd)}_Hold'       # existing per-command device ActionList
            if icon:
                _check_icon(icon, label)
            icon_xml = f'<Icon>{esc(icon)}</Icon>' if icon else ''
            btns.append(f'<Button><Label>{esc(label)}</Label>{icon_xml}'
                        f'<Position>{i}</Position><ActionId>{aid}</ActionId></Button>')
        soft_xml = '<ControlGroup name="Misc">' + "".join(btns) + '</ControlGroup>'
    screen_groups = _screen_groups(act, by_id, remote)
    if act.get("screen_groups"):
        soft_xml, screen_als = _screen_groups_xml(act, screen_groups)
        macro_als.extend(screen_als)
    elif screen_groups:                              # the fixed places' defaults only
        fixed_xml, screen_als = _screen_groups_xml(act, screen_groups)
        soft_xml += fixed_xml
        macro_als.extend(screen_als)
        
    enter_actions = "".join(_action(s) for s in act.get("enter", []))
    if act.get("input"):
        enter_actions += _a_setvalue(act["input"][0], "Input", act["input"][1])
    enter = enter_actions
    
    # LeaveActions: run when the activity is left (e.g. put the AVR back to its TV input).
    leave = "".join(_action(s) for s in act.get("leave", []))
    # favorite channels: [(Station, Number, ImageFile), ...] shown as tappable logos. The Flash
    # UI reads Station/Number/Slot/Image per <Channel> (logo from userconfig/image/<Image>).
    # Tuning: Logitech's form - Station, Number, Slot and Image only - so the firmware
    # dials through the tuning device's <Numeric> block, where that sends what the
    # digit keys would (or always, with channels_via_numeric=True); otherwise
    # SendAsCharacters with the digits as steps to the control device. Each step list
    # costs the screen program about 40 nodes a favourite.
    # Favourites may be given either as full image buttons (what the GUI writes) or as
    # the shorthand `channels` list of (Station, Number, ImageFile). Accepting only the
    # first silently dropped every favourite while still shipping its logo, which is how
    # a config ends up with eight orphaned images and an empty <ChannelList/>.
    image_buttons = list(act.get("image_buttons", []))
    for station, number, image in act.get("channels", []):
        image_buttons.append((station, "channel", number, image))
    confirm = act.get("channel_confirm")           # e.g. "Select" -> press OK after the digits
    via_numeric = act.get("channels_via_numeric")
    chan_xml = "<ChannelList />"
    if image_buttons and not via_numeric and ctrl in by_id:
        # Logitech's own form, a channel favourite with no steps of its own, which the
        # remote dials through the tuning device's <Numeric> (HAO.lua expandChannel) -
        # wherever that sends the same commands as the steps would, for every channel
        # of the activity, so a rebuild of its import (channels_via_numeric) is the same.
        tuner = (act.get("roles") or {}).get("TUNING") or ctrl
        numeric = (numerics or {}).get(tuner)

        # Commands and order, not the modifier: the steps send each digit as Hold, a
        # <Numeric> as its own actions say (Press, as Logitech writes them).
        def alike(number):
            sends = _numeric_dials(numeric, number)
            return (sends is not None and not any(send[3] for send in sends)
                    and [send[:2] for send in sends]
                    == _dialled_steps(by_id, ctrl, number, confirm))
        via_numeric = all(alike(str(payload)) for _label, kind, payload, _image
                          in image_buttons if kind == "channel")
    if image_buttons:
        entries = []
        numbers = _favourite_numbers(image_buttons)
        for slot, (label, atype, payload, image) in enumerate(image_buttons):
            # Slot is 1-BASED + contiguous: convertChannelList gap-fills missing slots with blank
            # channels seeding "previous"=0, so slot+1 avoids 7 ghost favorites being prepended.
            number_txt = numbers[slot]
            # One with no picture has no <Image> at all, as Logitech's own files write it -
            # not an empty one, which names no file
            picture = f'<Image>{esc(image)}</Image>' if image else ""
            head = (f'<Channel><Station>{esc(label)}</Station><Number>{esc(number_txt)}</Number>'
                    f'<Slot>{slot + 1}</Slot>{picture}')
            
            if atype == "channel":
                if ctrl not in by_id:
                    raise ValueError(
                        tr("Favourite {favourite} in {activity} dials a channel, but the "
                           "activity has no control device to dial it on. Choose one on the "
                           "activity's Devices page.", favourite=repr(label),
                           activity=repr(act.get("label", act["id"]))))
                if via_numeric:
                    entries.append(head + '</Channel>')          # -> dialed via control's Numeric
                else:
                    # The control device's own digit keys, by whatever it calls them.
                    names = [digit_command(by_id[ctrl], d) for d in str(payload)]
                    if any(name is None for name in names):
                        raise ValueError(
                            tr("Favourite {favourite} dials {channel} on {device}, which "
                               "has no number keys. Give that device its digit commands, or "
                               "set {setting} to dial through its {block} block.",
                               favourite=repr(label), channel=payload,
                               device=repr(by_id[ctrl].get("label", ctrl)),
                               setting="channels_via_numeric", block="<Numeric>"))
                    digits = "".join(_a_send(ctrl, name, "Hold") for name in names)
                    # the key after the number: the control device's, or [device,
                    # command] for another one's (#36)
                    if isinstance(confirm, (list, tuple)) and len(confirm) >= 2:
                        digits += _a_send(confirm[0], confirm[1], "Hold")
                    elif confirm:
                        digits += _a_send(ctrl, confirm, "Hold")
                    entries.append(head + '<Option>SendAsCharacters</Option>'
                                   f'<Actions>{digits}</Actions></Channel>')
            elif atype == "command":
                target_dev, cmd_name = payload
                action = _a_send(target_dev, cmd_name, "Hold")
                entries.append(head + '<Option>SendAsCharacters</Option>'
                               f'<Actions>{action}</Actions></Channel>')
            elif atype == "macro":
                action = "".join(_action(s) for s in payload)
                entries.append(head + '<Option>SendAsCharacters</Option>'
                               f'<Actions>{action}</Actions></Channel>')
                
        chan_xml = "<ChannelList>" + "".join(entries) + "</ChannelList>"
    # power on every distinct device the activity uses (display, volume, control).
    # dict.fromkeys keeps order and de-dupes.
    # An activity says what to turn ON *and* what to turn OFF. Without the <Off> list
    # the devices from the previous activity stay powered - switching from Watch DVD to
    # Watch TV left the DVD player running, because only <On> was ever written.
    # An explicit plan wins even when it switches nothing on; only an activity with no
    # plan at all follows its roles.
    power_devs = (act["power_on_devices"] if act.get("power_on_devices") is not None
                  else [disp, vol, ctrl] + list(extra_roles.values()))
    power_devs = [d for d in dict.fromkeys(power_devs) if d and d in by_id]
    off_devs = [d for d in dict.fromkeys(act.get("power_off_devices") or [])
                if d in by_id and d not in power_devs]
    # Every device the configuration knows is either switched on or switched off.
    # That is not a guess: all six donor configurations partition completely, in
    # all thirty of their activities, without exception. A device in neither list
    # is one the activity never touches - which is how a device added to a project
    # after it was imported silently stopped being powered down by anything.
    #
    # AlwaysOn devices are listed too. Eighteen Logitech configurations that have them
    # list them in every activity - 96 times on, 132 off, never in neither - and the
    # remote's own `Activity.lua` is what declines to switch a device whose AlwaysOn is
    # true. Leaving them out made a rebuilt activity forget them entirely.
    #
    # The one exception is a device the activity leaves as it is (`power_leave_devices`):
    # in neither list. No Logitech configuration has one; the remote is then left to
    # leave it alone.
    left = {d for d in act.get("power_leave_devices") or [] if d in by_id}
    power_devs = [d for d in power_devs if d not in left]
    off_devs = [d for d in off_devs if d not in left]
    listed = set(power_devs) | set(off_devs) | left
    off_devs += [d for d in by_id if d not in listed]
    power = ("".join(f'<On>{d}</On>' for d in power_devs)
             + "".join(f'<Off>{d}</Off>' for d in off_devs))
    
    # a type of None is what the One, 650 and 5xx imports give (their files keep none):
    # the same default as an activity with no type at all (#36)
    activity_type = act.get("type") or "VirtualTelevisionN"
    _check_activity_type(activity_type, act.get("label", act["id"]), remote)
    xml = (f'<Activity><Id>{act["id"]}</Id><Type>{activity_type}</Type>'
           f'{_act_props(act, remote)}<Presentation><Label>{esc(act["label"])}</Label>{chan_xml}'
           f'<ControlGroup name="HardButtons">{btn_xml}</ControlGroup>{soft_xml}</Presentation>'
           f'{role_xml}<EnterActions>{enter}</EnterActions>'
           f'<LeaveActions>{leave}</LeaveActions><Power>{power}</Power></Activity>')
    return xml, macro_als
