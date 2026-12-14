"""Harmony PK device XML and its ActionLists entries.

Format reference: docs/harmony_pk/configuration.md
"""

from .... import project_devices
from .. import ssir, states as states_mod
from .actions import _a_send, digit_command
from .codes import CODECS, code_pre, esc, necext_code, portable_code


# The state saying a smart TV's online apps are up (`_gen_device`).
APPS_STATE = "OnlineApps"


def _gen_device(spec, keys_off=False):
    """Return (device_xml, actionlists_fragment) for one device spec. ``keys_off``: the
    remote's pages leave out what a hard key sends (`RemoteProfile.keys_off_device_page`)."""
    did = spec["id"]; cmds = spec["commands"]; inputs = spec.get("inputs", [])
    necext = spec.get("necext_addr")
    default_proto = spec.get("_proto_idx", 0)
    command_protocols = spec.get("_command_proto_idx") or {}
    codec = CODECS.get(spec.get("codec", "nec"))
    raw_codes = spec.get("raw_codes", {})
    signals = spec.get("signals", {})

    def proto_for(name):
        """Runtime IrProto index selected by this command's XML and Code."""
        return command_protocols.get(name, default_proto)

    def code_for(name, a, c):
        proto = proto_for(name)
        if name in raw_codes:
            raw = raw_codes[name]
            # A code beginning 0xFFFF is a recorded waveform, not a protocol frame: the
            # byte after the marker is an index into SsIr.bin. Rewriting byte 0 with the
            # protocol index - which is right for every other code - destroys the marker
            # and the command silently stops resolving to anything.
            if ssir.is_raw(raw):
                return raw
            prefix = "0x" if raw.lower().startswith("0x") else ""
            body = raw[len(prefix):]
            if len(body) < 2 or len(body) % 2:
                raise ValueError(f"Invalid raw profile code for {name!r}")
            # Byte 0 selects the IrProto block, so it must match the XML <Protocol>.
            return f"{prefix}{proto:02X}{body[2:]}"
        if name in signals:
            return portable_code(signals[name], proto)
        pre = code_pre(proto)
        return necext_code(necext[0], necext[1], c, pre) if necext else codec(a, c, pre)

    def protocol_of(name):
        """-1 for a recorded waveform: it has no protocol block."""
        return -1 if ssir.is_raw(raw_codes.get(name, "")) else proto_for(name)

    # A remote that plays recorded sequences (the Harmony 1100) names, per command, the
    # press and hold sequences in SsIr.bin instead of a protocol and a code.
    # Format reference: docs/harmony_pk/ssir-sequences.md
    sequence_refs = spec.get("_sequence_refs")
    if sequence_refs is not None:
        cmd_xml = "".join(
            f"<Command><Name>{esc(n)}</Name><Data><ControllerId>0</ControllerId>"
            f"<Press><DeviceIndex>{sequence_refs[n][0][0]}</DeviceIndex>"
            f"<SequenceIndex>{sequence_refs[n][0][1]}</SequenceIndex></Press>"
            f"<Hold><DeviceIndex>{sequence_refs[n][1][0]}</DeviceIndex>"
            f"<SequenceIndex>{sequence_refs[n][1][1]}</SequenceIndex></Hold></Data></Command>"
            for n, *_rest in cmds)
    else:
        cmd_xml = "".join(
            f"<Command><Name>{esc(n)}</Name><Data><Protocol>{protocol_of(n)}</Protocol>"
            f"<Code>{code_for(n,a,c)}</Code></Data></Command>" for n,_l,a,c,_h in cmds)
    # Defaults, not constants: a device that carries its own timing keeps it.
    pre_sil  = spec.get("press_presilence", 1000)
    inter    = spec.get("press_interkey", 500)
    hold_sil = spec.get("hold_presilence", 50)
    hold_int = spec.get("hold_interkey", 100)
    cmd_props = (f'<Properties><Property name="PressPreSilence">{pre_sil}</Property>'
                 f'<Property name="PressInterKey">{inter}</Property>'
                 f'<Property name="HoldPreSilence">{hold_sil}</Property>'
                 f'<Property name="HoldInterKey">{hold_int}</Property></Properties>')

    # The device's own page: the buttons it was given, in their order. A gap is a
    # position left empty, as Logitech's pages leave them. One never arranged is its
    # labelled commands - on a 900 less those on a hard key, as Logitech's pages are:
    # in 16 different Logitech 900 configurations, 2,984 of 3,063 hard-keyed commands
    # are on no page; the rest are mostly a command on another key's place (Subtitle
    # on NumberPlus), which an imported page keeps as read.
    misc = "".join(
        f"<Button><Label>{esc(entry[1])}</Label>"
        + (f"<Icon>{esc(entry[2])}</Icon>" if len(entry) > 2 and entry[2] else "")
        + f"<Position>{i}</Position>"
        f"<ActionId>{did}_{esc(entry[0])}_Hold</ActionId></Button>"
        for i, entry in enumerate(project_devices.screen_buttons(spec, keys_off)) if entry)
    hard = ""
    for n,_l,_a,_c,h in cmds:
        if not h: continue
        for slot in (h if isinstance(h,(list,tuple)) else [h]):   # a command may sit on >1 hard key
            hard += f'<Button name="{slot}"><Label /><ActionId>{did}_{esc(n)}_Hold</ActionId></Button>'
    presentation = (f"<Presentation><Label>{esc(spec['label'])}</Label>"
                    f'<ControlGroup name="Misc">{misc}</ControlGroup>'
                    f'<ControlGroup name="HardButtons">{hard}</ControlGroup></Presentation>')

    states_content = ""
    delay = spec.get("power_delay", 1500)
    def _pwr_send(cmd):
        return (f'<Action><Target>Device</Target><Operation><Name>SendCommand</Name>'
                f'<Parameter name="DeviceId">{did}</Parameter>'
                f'<Parameter name="Command">{esc(cmd)}</Parameter>'
                f'<Parameter name="Modifier">Press</Parameter></Operation></Action>')
    # A smart TV's online inputs - its apps, Netflix nearly always - answer only
    # `app_power_delay` after power-on. Logitech's One configurations wait for them; its
    # 900 ones do not, so this is ours, done the One's way. A state of their own says
    # whether they are up: power-on's `Reset` (`State.lua` runs it only on a real Off to
    # On) clears it, and choosing an online input sets it, whose `ChangeAction` - run
    # only on a change - waits what is left of the delay after power-on's own. So only
    # the first app after power-on waits.
    #
    # Help asks after every `SetValue` in an activity's start, and power-on's actions are
    # in it, so the clearing is a `ForceValue`: HAO.lua sets the state without running
    # anything, and Help does not list it. The setting is a `SetValue` inside the input's
    # own actions, which Help never sees. Not for a device carrying its real states,
    # whose power this does not write.
    online = set(spec.get("online_inputs") or ()) & {
        pair[0] for pair in spec.get("inputs") or () if len(pair) == 2 and pair[1]}
    apps_wait = int(spec.get("app_power_delay") or 0) - int(delay or 0)
    gated = (online and apps_wait > 0 and not spec.get("states")
             and (spec.get("power_on_cmd") and spec.get("power_off_cmd")
                  or spec.get("power_cmd") and not spec.get("always_on")))

    def _apps(value, operation="SetValue"):
        # ForceValue names its state `StateName`, SetValue `State` (HAO.lua)
        name = "StateName" if operation == "ForceValue" else "State"
        return (f'<Action><Target>Device</Target><Operation><Name>{operation}</Name>'
                f'<Parameter name="DeviceId">{did}</Parameter>'
                f'<Parameter name="{name}">{APPS_STATE}</Parameter>'
                f'<Parameter name="Value">{value}</Parameter></Operation></Action>')
    if spec.get("power_on_cmd") and spec.get("power_off_cmd"):
        # Discrete power: On is idempotent.
        states_content += (f"<State><Id>Power</Id><Value>Off</Value><Value>On</Value><Delay>{delay}</Delay>"
                   f"<DiscreteActions>"
                   # <Action> before <Name>, as every real configuration writes it.
                   f"<SetAction>{_pwr_send(spec['power_on_cmd'])}<Name>On</Name></SetAction>"
                   f"<SetAction>{_pwr_send(spec['power_off_cmd'])}<Name>Off</Name></SetAction>"
                   + (f"<SetAction>{_apps('Off', 'ForceValue')}<Name>Reset</Name></SetAction>"
                      if gated else "")
                   + "</DiscreteActions></State>")
    elif spec.get("power_cmd") and not spec.get("always_on"):
        # Toggle power: one code cycles On<->Off.
        states_content += (f"<State><Id>Power</Id><Value>Off</Value><Value>On</Value><Delay>{delay}</Delay>"
                   f"<RelativeActions><NextAction>{_pwr_send(spec['power_cmd'])}"
                   f"</NextAction>"
                   + (f"<ResetAction>{_apps('Off', 'ForceValue')}</ResetAction>" if gated else "")
                   + "</RelativeActions></State>")
    def _op(name, params):
        """One <Action> for this device."""
        body = "".join(f'<Parameter name="{n}">{esc(str(v))}</Parameter>'
                       for n, v in params)
        return (f"<Action><Target>Device</Target><Operation><Name>{name}</Name>"
                f'<Parameter name="DeviceId">{did}</Parameter>{body}'
                f"</Operation></Action>")

    def _input_steps(selection):
        """Render one input's selection, which may be a whole sequence.

        A bare command name is the common case and stays a single press. A list is a
        device-local step sequence - a real input on many devices needs `InputNext`, a
        settling wait, then a second press, and sending only the first step selects
        whatever input happens to be adjacent.

        `hold_ms` becomes a real `Duration` parameter: configurations write
        `Modifier=Press` alongside `Duration=2000` for a device that needs a long press,
        so the length is expressible and is kept.
        """
        if isinstance(selection, str):
            return _op("SendCommand", [("Command", selection), ("Modifier", "Press")])
        out = []
        for step in selection:
            if isinstance(step, str):
                out.append(_op("SendCommand",
                               [("Command", step), ("Modifier", "Press")]))
            elif "delay_ms" in step:
                out.append(_op("SendDelay", [("Delay", int(step["delay_ms"]))]))
            elif "command" in step:
                params = [("Command", step["command"]), ("Modifier", "Press")]
                if step.get("hold_ms"):
                    params.append(("Duration", int(step["hold_ms"])))
                out.append(_op("SendCommand", params))
            elif "set" in step:
                out.append(_op("SetValue", [("State", step["set"]),
                                            ("Value", step["to"])]))
        return "".join(out)

    # An input whose selection is indirect (it sets another state rather than sending
    # a code) has no command to synthesise from; those devices carry their real block.
    inputs = [pair for pair in inputs if len(pair) == 2 and pair[1]]
    cycle = spec.get("input_cycle") or {}
    # A cycle is position tracking over its values, and `State.lua` throws on a state
    # with neither values nor a range - while the remote loads its configuration, so the
    # whole behaviour layer goes with it. A cycle that lost its values is left out
    # rather than written; `cycle_without_values` lets the caller say so.
    if not inputs and not cycle.get("values"):
        cycle = {}
    input_state = ""
    if inputs or cycle:
        sv = "".join(f"<Value>{esc(v)}</Value>" for v, _ in inputs) or "".join(
            f"<Value>{esc(v)}</Value>" for v in cycle.get("values", []))
        if not inputs and cycle.get("delay_ms"):
            sv += f"<Delay>{int(cycle['delay_ms'])}</Delay>"
        elif inputs and spec.get("input_delay"):
            # how long the device needs after switching before it takes the next
            # command, where Logitech's configurations put it (the archive's inputDelay)
            sv += f"<Delay>{int(spec['input_delay'])}</Delay>"
        body = sv
        # Never both: `State.lua` reads `RelativeActions` and only falls through to
        # `DiscreteActions` in an `elseif`, so a state carrying both loses its discrete
        # selections silently. Discrete wins where it exists; stepping is the fallback.
        # No catalogue device publishes both, but an authored one can.
        if inputs:
            sa = "".join(
                f"<SetAction>{_apps('On') if gated and v in online else ''}"
                f"{_input_steps(cn)}<Name>{esc(v)}</Name></SetAction>"
                for v, cn in inputs)
            body += f"<DiscreteActions>{sa}</DiscreteActions>"
        elif cycle:
            # a menu's way in and out - a Soniq's Source, then OK - as Logitech writes a
            # stepping state's: bare, before its RelativeActions (states.build_control_states)
            for key, kind in (("start", "StartAction"), ("finish", "FinishAction")):
                if cycle.get(key):
                    body += f"<{kind}>{_input_steps(cycle[key])}</{kind}>"
            rel = ""
            if cycle.get("next"):
                rel += f"<NextAction>{_input_steps(cycle['next'])}</NextAction>"
            if cycle.get("previous"):
                rel += f"<PrevAction>{_input_steps(cycle['previous'])}</PrevAction>"
            if rel:
                body += f"<RelativeActions>{rel}</RelativeActions>"
        input_state = f"<State><Id>Input</Id>{body}</State>"
        states_content += input_state
        if gated:
            states_content += (
                f"<State><Id>{APPS_STATE}</Id><Value>Off</Value><Value>On</Value>"
                f"<DiscreteActions><ChangeAction>"
                f"{_op('SendDelay', [('Delay', apps_wait)])}<Name>On</Name>"
                f"</ChangeAction></DiscreteActions></State>")
    
    # A device imported from a real config carries its whole state machine; emit that
    # rather than the four-field approximation above, which cannot express indirect
    # inputs, Next/Prev cycling, or a discrete power whose On is a ChangeAction. The
    # synthesised version is for devices authored from scratch, which have no block.
    carried = spec.get("states")
    if carried:
        carried = carried_power(spec, carried)
    if carried and spec.get("inputs_edited"):
        # Inputs changed in the interface on a device that carries its real states: the
        # Input state is regenerated from what was edited and every other state is
        # written back as it was, in its place. No Input state before goes after Power.
        def one(state):
            return states_mod.build_states([state])[len("<States>"):-len("</States>")]
        pieces, placed = [], False
        for state in carried:
            if state.get("id") == "Input":
                pieces.append(input_state)
                placed = True
            else:
                pieces.append(one(state))
                if state.get("id") == "Power" and not placed and not any(
                        s.get("id") == "Input" for s in carried):
                    pieces.append(input_state)
                    placed = True
        if not placed:
            pieces.append(input_state)
        states = f"<States>{''.join(pieces)}</States>" if any(pieces) else ""
    elif carried:
        states = states_mod.build_states(carried)
    else:
        # States Logitech declares for this device - `InputType`, `TVInput` and friends -
        # rebuilt beside the Power/Input/Numeric ones synthesised above. They are what a
        # `{"set": …, "to": …}` step refers to; without them such a step names a state the
        # configuration never declares.
        declared = states_mod.build_control_states(
            spec.get("control_states") or [], did)
        if declared:
            states_content += states_mod.build_states(declared)[len("<States>"):-len("</States>")]
        states = f"<States>{states_content}</States>" if states_content else ""

    # Direct channel dialling: `numeric` is True, or {"finish": cmd, "fixed": N}.
    numeric_xml = ""
    nspec = spec.get("numeric")
    if isinstance(nspec, dict) and nspec.get("digits"):
        # Carried from a real config: three digit sets, each digit's own action.
        numeric_xml = states_mod.build_numeric(nspec)
    elif nspec:
        # Synthesised for a device authored here. Digit commands are whatever the device
        # calls them - real configurations name them "0".."9", so matching only
        # "Number0".."Number9" emits an empty block and loses the number pad.
        ncfg = nspec if isinstance(nspec, dict) else {}
        digs = ""
        found = 0
        for digit in range(10):
            name = digit_command(spec, digit)
            if name:
                found += 1
                # <Digit value="N"> - an attribute, as every real config writes it.
                digs += (f'<Digit value="{digit}">'
                         + _a_send(did, name, "Press") + "</Digit>")
        finish = ncfg.get("finish")
        fin_xml = f"<Finish>{_a_send(did, finish, 'Press')}</Finish>" if finish else ""
        # `Start`, and the `-/--` prefixes. `Numeric.lua` emits these as: start actions,
        # zero-padding to FixedDigits, then GreaterTen for a two-digit number or
        # GreaterHundred for three to six, then the digits, then Finish. It indexes the
        # block by tag name, so the order written here is for a human reading the XML.
        extra_xml = ""
        for key, tag in (("start", "Start"), ("greater_ten", "GreaterTen"),
                         ("greater_hundred", "GreaterHundred")):
            steps = ncfg.get(key)
            if steps:
                extra_xml += f"<{tag}>{_input_steps(steps)}</{tag}>"
        # All ten digits, or no number pad. `Numeric.lua` walks every `<FirstDigit>`'s
        # digits without checking there are any, so an empty one stopped an 1100 loading
        # its configuration (a Roku, marked numeric, has no digit buttons); and it looks
        # each digit of a channel up without checking it is there, so an amplifier with
        # buttons 1-4 threw on channel 7.
        if found == 10:
            numeric_xml = (f"<Numeric><FixedDigits>{ncfg.get('fixed', 0)}</FixedDigits>"
                           f"{extra_xml}<FirstDigit>{digs}</FirstDigit>{fin_xml}</Numeric>")

    # AlwaysOn has three states on the remote: true (never powered by an activity), false
    # (powered by them) and absent (never touched, which `Activity.lua` treats unlike
    # false). `always_on: None` is the imported third state and writes nothing.
    always = None if "always_on" in spec and spec["always_on"] is None else (
        "true" if spec.get("always_on") else "false")
    # Properties the builder owns, then everything else the config carried. Devices use
    # these to describe what they are, and the remote changes behaviour based on them, so
    # dropping unmodelled ones would quietly alter the device.
    #
    # Three layers, in order: values every device must carry, then the device's own
    # properties, then AlwaysOn - which wins because it is derived from `always_on`,
    # which the importer sets from that same property, so the two cannot drift.
    #
    # ManualPower is on every device in every donor configuration, so it is always
    # written. IsNewDevice is not: 32 of 35 donor devices lack it, and it means "just
    # added, the remote will clear it" - writing it everywhere tells the remote every
    # device is new on every flash.
    always_written = {"ManualPower": "false"}
    carried = {k: v for k, v in (spec.get("properties") or {}).items()}
    # IsNewDevice is true or absent, never false - that is the only shape any real
    # configuration has, and it keeps "is it flagged" and "is it true" the same
    # question. NewDeviceFound in the User block is derived from exactly that.
    if str(carried.get("IsNewDevice", "")).lower() != "true":
        carried.pop("IsNewDevice", None)
    carried.pop("AlwaysOn", None)          # derived from `always_on` below, never carried
    dev_props = ("<Properties>"
                 + "".join(f'<Property name="{esc(k)}">{esc(str(v))}</Property>'
                           for k, v in {**always_written, **carried,
                                        **({"AlwaysOn": always} if always else {})
                                        }.items())
                 + "</Properties>")
    # Never empty: the firmware logs the model of every command it sends, and an empty one
    # stops it there - an activity spins forever (configuration.md, "A device's
    # manufacturer and model"). A Harmony One's devices come with neither.
    identity = (f"<Device><Id>{did}</Id><Type>{spec['type']}</Type>"
                f"<Manufacturer>{esc(spec.get('mfr') or 'Unknown')}</Manufacturer>"
                f"<Model>{esc(spec.get('model') or spec['label'])}</Model>")
    commands = f"<Commands>{cmd_props}{cmd_xml}</Commands></Device>"
    if sequence_refs is not None:
        # Logitech's 1100 order: the controller, then Properties before Presentation.
        device = (f"{identity}<ControllerId>0</ControllerId>{dev_props}{presentation}"
                  f"{states}{numeric_xml}{commands}")
    else:
        device = f"{identity}{presentation}{dev_props}{states}{numeric_xml}{commands}"

    al = "".join(
        f'<ActionList name="{did}_{esc(n)}_Hold"><Action><Target>Device</Target>'
        f'<Operation><Name>SendCommand</Name><Parameter name="DeviceId">{did}</Parameter>'
        f'<Parameter name="Command">{esc(n)}</Parameter>'
        f'<Parameter name="Modifier">Hold</Parameter></Operation></Action></ActionList>'
        for n,_l,_a,_c,_h in cmds)
    return device, al


def cycle_without_values(spec: dict) -> bool:
    """A device whose only input control is a cycle that has lost its input names.

    Projects built before the names were kept carry `input_cycle` with `next` alone. The
    builder leaves such a cycle out; this is how the build reports which devices those are.
    """
    cycle = spec.get("input_cycle") or {}
    discrete = [pair for pair in spec.get("inputs") or [] if len(pair) == 2 and pair[1]]
    return bool(cycle) and not cycle.get("values") and not discrete


def carried_power(spec: dict, carried: list[dict]) -> list[dict]:
    """The carried states with the device's Power as its fields now say.

    A device read from a configuration keeps its whole state machine, written back as
    it was; its power fields are only a view of the Power state. Edits to them in the
    device editor - the on, off or toggle command, the power-on delay - were never
    written, so the build kept sending what the configuration had. When they say what
    the carried Power says, the states are handed back untouched, so an imported device
    nobody changed builds byte for byte as before. A power-on delay is taken only where
    the configuration had one: the editor shows a default when it had none.
    """
    view = states_mod.power_commands(carried)
    now = (spec.get("power_on_cmd") or None, spec.get("power_off_cmd") or None,
           spec.get("power_cmd") or None)
    delay = spec.get("power_delay")
    if now != (view.get("on"), view.get("off"), view.get("toggle")):
        return states_mod.set_power(carried, spec["id"], *now,
                                    delay if "delay" in view else None)
    if "delay" in view and delay is not None and int(delay) != int(view["delay"]):
        return [dict(state, delay=int(delay)) if state.get("id") == "Power" else state
                for state in carried]
    return carried

