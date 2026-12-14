# The unpacked configuration tree

The [`.ezhex`](ezhex.md) ZIP payload extracts to a filesystem tree that the remote
installs. The parts that matter:

    .preinstall                 shell scripts the remote EXECUTES during install
    .postinstall
    .version
    META-INF/MANIFEST.MF
    userconfig/UserConfiguration.xml
    platformconfig/*.dat
    IrProto.bin                 see irproto.md
    SsIr.bin                    see ssir.md

## Install scripts and line endings

`.preinstall` and `.postinstall` are shell scripts the remote runs. With CRLF endings the
shebang reads `#!/bin/sh\r`, an interpreter that does not exist; the script fails and the
remote rejects the whole configuration *after* reporting the transfer as successful.

The tree deliberately **mixes** line endings, so "normalise everything" is itself a
corruption:

| Endings | Files |
|---|---|
| LF | `.preinstall`, `.postinstall`, every `platformconfig` file |
| CRLF | `.version`, `META-INF/MANIFEST.MF` |

The `platformconfig` `.dat` files are parsed line by line, so a trailing `\r` corrupts
every value in them.

## File modes

Modes are part of the format, not an accident of whatever produced the archive.

| Path | Mode |
|---|---|
| `META-INF/` | `40777` |
| other directories | `40775` |
| `.preinstall`, `.postinstall` | `100775` - executed by the remote |
| `.version`, `META-INF/MANIFEST.MF` | `100666` |
| `userconfig/*` | `100775` |
| `platformconfig/system_*.dat` | `100666` - see below |
| `platformconfig/{tilt,sleep,pmic}cfg.dat`, `batt_lvls.dat` | `100644` |

### Why `system_*.dat` must be world-writable

`data_srv` holds every setting and drives the interface, and it runs as `nobody`. The
remote's update manager extracts a shipped configuration as `root`. At `0600 root:root`
the service can neither read nor write these files: every save fails with `EACCES`, the
remote falls back to compiled-in defaults at boot, and it appears to forget both flashed
settings and ones changed on the device itself.

A configuration read *off* a remote shows `0600`, which is correct there only because
`data_srv` created those files and owns them. **Do not copy the mode from a dump.**

## `UserConfiguration.xml`

Plain XML: the devices, the activities, and how the remote should behave.

### A device's manufacturer and model

Never empty. `HAO.lua` logs every command it sends, `io.write("\tDevice Model: ",
eventdevice.model, ...)`, and an empty `<Model />` reads as nil, which `io.write` refuses:
the Lua handler stops before the command is queued and before the queue reports done. So an
activity's start spins forever and a key does nothing. That is what a configuration
imported from a Harmony One does, because the One stores no manufacturer or model. A device
without them is written with its label as the model and `Unknown` as the manufacturer (seen
on a 900, firmware 7.5, 2026-11-16).

### Device ids

Numbers. The Lua handler passes a command's `DeviceId` to the native `sendCommand` as its
first argument (`HAO.lua`), which takes a number: Lua converts `"40009001"`, but
`"harmony-one-0"` fails with `bad argument #1 to 'sendCommand' (number expected, got
string)`, and activities spin as they do with an empty model. The rest of the Lua treats
device ids as text. A device whose project id is not a number is given one from 40009001
up at build time, and every activity, step and Off list that names it follows (seen on a
900, firmware 7.5, 2026-11-16).

### Activity ids

Positive whole numbers, written without leading zeros. The screen program reads an
activity id with `Number()` and compares it with the activity running, which is 0 when
none is (`Activities.as`, `ButtonListener.as`, `StateTracker.as`). `act0` is NaN: a tap
takes the input lock and asks the engine to start activity `NaN`, which it does not have,
so the start never finishes and no key answers again until a restart. `0` equals "none
running", so the activity is taken to be on already and never starts. The engine keys
activities by the text, so `007` would differ from the 7 the screen sends back. Logitech
writes eight-digit numbers; the PowerOff activity is `-1`. An activity whose project id is
none of these is given one from 10000001 up at build time, and the action lists named
after it follow (900 emulator with firmware 61.7.5, 2026-12-13, and on a 900).

### Device states

A Harmony tracks what everything is set to rather than firing codes blindly. That
tracking is the `<States>` block, and it is why an activity can turn a television on
without turning it off again when it was already on.

    <State><Id>Power</Id><Value>Off</Value><Value>On</Value><Delay>10500</Delay>
      <DiscreteActions>                 pick a value directly
        <SetAction><Name>Off</Name>    ... </SetAction>
        <ChangeAction><Name>On</Name>  ... </ChangeAction>
      </DiscreteActions>
      <RelativeActions>                 step through the values
        <NextAction> ... </NextAction>
        <PrevAction> ... </PrevAction>
      </RelativeActions>
    </State>

`setType` 1 is `SetAction`, 2 is `ChangeAction`.

### Timing properties

Every device carries four timing properties. The press pair governs discrete taps; the
hold pair governs press-and-hold repeats such as volume or channel ramping.

| Property | Meaning | Typical |
|---|---|---|
| `PressPreSilence` | Quiet gap the remote enforces *before* each discrete tap. Sets the minimum time between rapid taps of the same key. | 1000 |
| `PressInterKey` | Gap between different keys | 500 |
| `HoldPreSilence` | As above, for held keys | 50 |
| `HoldInterKey` | Interval between repeats while held | 100 |

The stock `PressPreSilence` of 1000 makes repeated taps feel about a second apart;
lowering it (300 is common) makes them responsive. Every available dump agrees on 50/100
for the hold pair, so those are sound defaults - but they are defaults, not constants, and
a configuration that carries its own values keeps them.

### Power

`<Delay>` on the Power state is how long the remote waits after powering a device on
before running the rest of an activity. Televisions need several seconds before they
accept IR again.

Two shapes, and which one a device uses depends on the codes it has:

**Discrete** - distinct On and Off codes in `DiscreteActions`. Powering a device on is
then idempotent, so starting an activity cannot switch off a television that was already
on.

**Toggle** - one code that cycles, expressed as `RelativeActions/NextAction`.

### Input

Directly selectable inputs go in `DiscreteActions`, one `SetAction` per input. A device
that can only step through its inputs has no code selecting any one of them, and uses
`RelativeActions` with `NextAction`/`PrevAction`.

**The two containers are mutually exclusive.** `State.lua` reads `RelativeActions` and
only falls through to `DiscreteActions` in an `elseif`, so a state carrying both has its
discrete selections ignored entirely - every directly selectable input silently becomes a
stepper, with nothing in the configuration looking wrong.

An input's selection is not always a single press. Many devices need `InputNext`, a
settling wait, then a second press; sending only the first step selects whatever input
happens to be adjacent.

### Element order

Inside a `SetAction`, `<Action>` comes before `<Name>`. Every real configuration does it
this way.

### Number entry


`<Numeric>` is direct channel entry and has **three** digit sets - `FirstDigit`,
`MiddleDigit` and `LastDigit` - because a receiver may need a different code for the
leading digit of a channel than for the rest.

### Commands

`SendCommand` carries a `Duration` independently of its `Modifier`: a device needing a
long press is written as `Modifier=Press` alongside `Duration=2000`.

### A device's page

A device's `<Presentation>` holds two groups. `HardButtons` binds the remote's own keys;
`Misc` is the device's page on the screen: each `<Button>` has a `<Label>`, an optional
`<Icon>` (a firmware glyph's name), a `<Position>` and an `<ActionId>`
(`<device id>_<command>_Hold`). The page is not the command list. Over the donors, 131 of
144 devices show only some of their commands, 134 in an order of their own; 9 leave
positions empty, starting at 2 or skipping one, and 3 show one command twice under two
labels. Afterglow keeps it as the project device's `screen_buttons`
(`project_devices.screen_buttons`): `[command, label(, icon)]` per position, `null` for an
empty one.

An activity's `Misc` group works the same way, and is kept as its `soft_buttons`, with a
`null` for an empty position: 48 of the 104 activity pages in the 900 donors leave one,
and 60 list their buttons out of position order.

The firmware sorts a group by `<Position>` and draws an empty button for every position
nothing takes (`ButtonImporter.as` on the 900, `ScrollingComboButtonBox.as` on the 1100).
Pages fill row by row: on the 900 six to a page, two columns by three rows, for devices
and activities alike (`LayoutManager.as`); on the 1100 a device's page is three by
three and an activity's three columns by two. Each profile gives its grid as
`interface.screen_grid`; the backend says whether a page can have a gap at all
(`SCREEN_GAPS`, which the One's cannot).

### Inter-device delay

Presilence is an inter-device delay. It is applied only inside an activity, and only when
the device being addressed changes.

## Properties

Devices and activities carry properties describing what the hardware *is* (a tuner's
input, a changer's disc count) and how an activity should behave (which page it opens on,
whether unused devices power off). The remote changes its behaviour based on them, so a
property that is present in the configuration but invisible in an editor is impossible to
find when it is the cause of a problem. Preserve everything; describe what is known;
never hide the rest.
