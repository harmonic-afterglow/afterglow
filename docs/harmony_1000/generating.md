# Generating a Harmony 1000 configuration

Code: `backends/harmony_1000/generate.py`, with `devices.py`, `activities.py`, `text.py`,
`catalogue.py`; the scaffold `scaffolds/harmony-1000/` from `tools/harmony_1000_scaffold.py`.
The file format is in [configuration.md](configuration.md).

A build writes what Logitech's server wrote - the user's setup as objects of the toolkit the
configuration carries - onto Logitech's platform, so the remote looks and behaves as with a
configuration from Logitech. Nothing is carried from the user's previous configuration.

## The scaffold

Made once from a real configuration and the firmware's fonts. It holds:

| Part | What |
|---|---|
| `jar/` | the toolkit's classes, the HarmonyDefault theme (no tutorial), `data/RamInitialise.bin`, an empty `data/SsRf.bin`, the manifest |
| `templates/userconfiguration.bin` | the Context: the ten system state variables, the global keys, Off as an activity that switches nothing; no device states |
| `templates/menu/*.bin` | the fixed screens (Options, Remote Settings and its three screens, the slideshow, USB and battery notices, the power-off notice); `SelectActivity`, `SelectDevice`, `Device` (the activity list, a device list and a page of commands, each with one blank button); `Activity` (one of each thing an activity's screens are made of) and `ActivityStarting`; and `HelpQuestion`, `HelpInstruction`, `AssistantInfo`, `AssistantQuestion` (a Help or Assistant screen of each shape, blank) |
| `metrics.json` | PrimaSans BT's widths, regular and bold, 9 to 24 px |

The tool takes out every device state, every activity, the owner's Help (Synchronize) and
Remote Assistant screens and the Assistant's checks (keeping what each does with the
Assistant off), cuts every lookup of the running activity down to Off's entry as entry 0,
and replaces every label's words with `@<message>` (catalogue.py). It keeps one blank
template of each Help and Assistant screen shape for a build to clone ([help.md](help.md)).
It stops if any of the donor's activity or device names, or a screen the build makes itself,
is still referred to.

## Devices

The devices of `SsIr.bin` are the project's, in Off's order ("Order and waits"). A device's
sequences are its commands, in the order of its command list, each in the Harmony 1100's
*hold* form: the lead-in silence and the frame, then the part the protocol repeats while the
key is held (`ssir_sequence.for_signal`). `Infrared.send(d, s)` plays one; every press is
followed by `Infrared.delay(d, 1)` (a tenth of a second).

Three more kinds of sequence follow, each added the first time something needs it:

- **Sent once** (`Device.once`): the frame after a silence of 500 ms (the device's
  `press_interkey`), with nothing to repeat. The remote goes on with a sequence that can
  repeat until it is told to stop, so a start that used a key's own sequence sent its first
  code twice, a power toggle among them. In both configurations Logitech wrote, every
  sequence a state's transition, a start, a leave or a Help step sends is of this kind, and
  every one a key or a button sends is of the other. A build does the same, for a sequence
  of several steps and a favourite too, which neither configuration has.
- **Digits** (the same kind): a device that takes channel numbers has all ten, dialled or
  not ([activity-screens.md](activity-screens.md)).
- **Held for a time** (`Device.held`): a macro step with a hold is the press and then what it
  repeats, as often as the time takes, in one sequence that ends by itself. Logitech's
  configurations have none.

They count towards the 256 sequences a device can have ("Limits").

A recording that does not say what it repeats (a learned key, a command imported before
the import kept it) repeats its last frame: after a code and NEC's "still held", that frame
and not the code again. It is what Logitech repeats for every command of the two
configurations. A recording of a code with a toggle is sent as its protocol, which turns
the toggle over from press to press (`devices.playable`).

Each device with power commands gets `<Label>_Power` (values 0-1, `m_maxVal` 2), each device
with inputs `<Label>_Input` (`m_maxVal` = the number of inputs), labels with `_` for spaces:

| Transition | Runs |
|---|---|
| `X_Power::0::1` | `{send(on); delay(d,1); delay(d, power delay)}` |
| `X_Power::1::0` | `{send(off); delay(d,1)}` (or every step of `power_off_steps`) |
| `X_Input::65534::v` | input *v*'s steps, then the input delay - from any value, so choosing the running activity again re-sends it |
| `X_Input::a::b` | for an input cycle: start, *next* (or *previous* where shorter) as many times as it takes, finish |

The 12-byte `m_uid` (the key the remote saves the state under) is the Java hash of the
device's label in its first eight bytes and of the variable's name in its last four, so a
rebuild keeps a device's remembered state.

## Activities

`CurrentActivityState_0` numbers the activities from 0, Off last (`m_maxVal` = activities
+ 1, starting at Off). Each activity tile runs
`{Processor.setMode(<Activity>); State.setValue($CurrentDisplayObject, 0)}`, the `Activity`:

- start: `{ changeMenu('<label>_ActivityStarting'), {Power = 1 for its devices}, {its enter
  steps in their order: Input = v, presses, waits}, {Power = 0 for the others}, CurrentActivityState_0 = i,
  flush{ the Remote Assistant's choice of screen, BatteryNagActive = 3 } }`
  (a device in `power_leave_devices` is set to neither);
- re-enter: the enter steps, the screen, the battery state again;
- leave: its leave steps;
- keys: the volume keys from its volume device, the rest from its control device, as
  `ButtonClick_<key>` for the 13 hard keys and `Virtual_ButtonClick_{Menu,Guide,Info,Exit}`
  for the keys beside the screen; `Virtual_ButtonClick_Device` opens `SelectDevice_<label>`.

### Order and waits

The firmware keeps a queue of infrared for each device, and a wait holds back only its own
device's queue. When several devices have something to send it takes the first one asked
for, then goes round the others by their number in `SsIr.bin`, whatever order the action
lists them in. Seen in an emulator running the 1000's own firmware, with Logitech's
configurations and with Afterglow's. So:

- the devices are numbered in Off's order (`power_off_order`, else the project's), and Off
  sends in that order. A start sends the first of its devices first and the rest in that
  same round: its own order past the first is not kept, as on Logitech's;
- in what a key, a button or a favourite does, a pause is written for its device and for
  every device a later step sends to. A start or an end keeps the one wait, as Logitech's.

Setting a state runs a transition only when the value changes (or from *any*), so a device
already on gets no code. Off fills the scaffold Off's list with `Power = 0` for every
device it switches off (`power_off_all`, else all).

Every `Lookup.fromState(table, $CurrentActivityState_0)` in every stream - the Activities key,
the cradle, the slideshow, a device page's Current Activity button, the device list's
Devices key - gets an entry per activity (`changeMenu('<label>_Default')`) and Off's.

## Screens

| Screen | From | Holds |
|---|---|---|
| `SelectActivity_DummyDefaultLocation` | `SelectActivity` | a 90x90 tile per activity, 3x2 a page; past six, the device list's pager and frame, the grid moved beside it |
| `<label>_Default` | `Activity` | the activity's screens: Transport, Numbers, favourites and a page of buttons ([activity-screens.md](activity-screens.md)) |
| `<label>_ActivityStarting` | `ActivityStarting` | "Starting Activity" and the name, while the start runs |
| `SelectDevice_<label>`, `_PowerOff`, `_DummyDefaultLocation` | `SelectDevice` | a tile per device (the activity's own first), 3x2 a page |
| `Device_<label>_default` | `Device` | the device's page (`screen_buttons`, or every command with a label); its keys bound to its commands, every other hard key to `Processor.noop` so none reaches the activity |

Icons: a device's by its type (Television, Receiver, DvdCd, Pvr, MediaCenterPC, Light,
ClimateControl; Satellite for any other), an activity's TV, DVD, PVR or generic. The DVD
player's and the two PVR pictures come from a configuration built in 2019: a configuration
carries only the pictures its own screens use, and the scaffold's had no need of them. Pages get page IDs in
build order. The jar has **no folder entries**: the remote counts every entry under
`data/menu/` as a screen (`MenuContext.getMenuNameFromIndex`), a folder too, and stops.

## Help and the Remote Assistant

Each activity, and Off, gets a Help flow (the Synchronize steps) and the Remote Assistant's
prompts, built from the activity's own start; [help.md](help.md) describes them. The scaffold
carries a blank template of each screen shape (a Help question, a Help instruction, an
Assistant notice, an Assistant question), and a build clones and fills them.

## Words

The project's `settings.locale` picks `locale/<code>.po` (`pt_PT` and Logitech's `ptg` find
`pt.po`), English otherwise, which the build's log says. Each `@<message>` label is laid out in its own box (text.py, [text.md](text.md)),
as are names: titles at the top, buttons centred, tiles from the bottom up, two lines at
most. The page counter's format (`%# of %$`) is a message too. A Help or Assistant prompt is
a message with the device's and input's names put in (`%$`, `%#`), laid out the same way.

## Themes

A theme is a folder in `Documents/Afterglow/Themes/harmony-1000/` with the scaffold's
pictures and an `assets.json`;
[`THEME.md`](../../src/afterglow/scaffolds/harmony-1000/THEME.md) there tells its maker
what is in it. The toolkit has no colours or pictures of its own: every colour, size and
place is in a serialised screen, and a picture is found by its file name in the table
`m_imageStrings` and drawn at its own size. So `theming.look` puts a theme's picture in the
jar under the name of the one it replaces, and refuses another size.

- **A slide** is a GIF in the scaffold and a PNG in a theme: its name in the table changes
  with it. The toolkit draws either.
- **Texts** have ten kinds, told apart by their look in the scaffold and what they stand on
  (`theming.role_of`). `text` in `assets.json` gives a kind another colour, shadow, size or
  weight, before the texts are laid out, so lines break at the new size.
- **`launch.png`** is drawn by the firmware, not the toolkit: 6 pixels to the right and 10
  down on white, with a green bar over it (seen in the emulator with firmware 5.0.0).
- **Not a theme's**: the typeface (PrimaSans BT, in the firmware), places, the sounds, the
  shape of the pause button's touch area, and the firmware's own white Logitech screen
  before `launch.png`.

The owner's own background and slides go over the theme's. An import
(`theming.recognised`) knows a theme that is in the folder by its pictures and text looks.

## Checked

In the emulator (`afterglow-research/1000-emu`), a two-device, two-activity build in
Portuguese and an eight-activity build in English: boot to the activity list; an activity
sends its devices' power and input codes in order; the hard keys and buttons send what is
routed; the Devices key opens the activity's device list and a device page binds that
device's keys; switching activity switches the unused device off; Off switches everything
off and returns to the list; Options, Remote Settings and Backlight show the words laid out.
An activity start shows the Remote Assistant, which steps through its prompts to the
activity; the Help key opens the Synchronize flow, whose Yes/OK buttons walk it. The emulator answers `Infrared.flush` once the codes are out, so
the "Starting Activity" screen gives way to the activity's. Transport, Numbers, favourites on
two pages with pictures, the page of buttons, a favourite's digits and confirm key in the IR
log, the owner's background and a slideshow of three were looked at there too.

**On a remote:** one build, of 27 November 2026, written with `concordance -C` from the
command line to a skin 49 (firmware 5.0, board 1.10.0). It read back byte for byte and the
remote started on it. Some keys worked; `<`, `>` and Left did nothing. `<` and `>`, most
likely page up and down, were lost by the import, which is fixed but not tried on a remote;
Left is unexplained. No later build, no write from
the Flash tab, and no write to skin 52 or 53 has been tried.

## Limits

Nothing on the remote checks a configuration before the old one is erased, so a build
judges these (`capacity.py`; the research is `afterglow-research/1000-limits-2026-12-14.md`).
Nothing is checked while a project is edited. The numbers are the profile's `limits`.

The backend's `limits(project, profile)` reads the project alone: one
`afterglow.limits.Limit` row per place - the project's devices and activities
(`devices`, `activities`), each device's commands (`commands_per_device`, one sequence
per signal) and each delay (`delay_ms`). The remote sends device, command and delay (in
tenths) as one byte each; the builder holds 60 activities. A build refuses a project over
any of them with `limits.TooMuch`, naming every place, before it generates anything
(`LIMITS_IN_BUILD`, so the build service does not count twice).

The sizes are the profile's `space`, and `space_used(payload)` reads them from the built jar
for the space bar, the build and every write (`space.py`):

| Measure | What | Why |
|---|---|---|
| `memory` | bytes of the 50 largest `data/menu/*.bin` + `data/userconfiguration.bin` | the 10 MB Java heap keeps the setup and up to 50 screens |
| `unpacked` | the jar + SsIr, SsRf, sounds and pictures, in whole 1 KiB clusters | the remote unpacks these beside the jar in `/fs/etfs` (inferred, estimated) |

Up to the safe size nothing is said; between it and the true limit the app asks before it
writes or saves; past the true limit nothing is built or written. The safe memory is what
Logitech's toolkit held on a desktop with the remote's heap. The true one is close to the
most the remote's own firmware opened in an emulator; well past it that remote froze. No
real 1000 has run a configuration over the safe size, so it stays the safe size.

`pictures(payload, profile)` counts the pixels of every picture, since all are decoded into
RAM at start. What Logitech's own file holds is known to work and no end is known, so past
it the build log says so and nothing is refused.

## The file a build writes

`Update.EzHex`: the jar in the short header of Logitech's Update.EZHex (`ezhex.wrap`) -
`<INTENDEDVERSION>` with the profile's `<PROTOCOL>`, `<SKIN>` (the project's skin when it is
another of the profile's) and `<FLASH>`, then `<BINARYDATASIZE>` (the jar's length) and
`<CHECKSUM>` (every jar byte XORed into 0x69), CRLF line ends, then the jar untouched. No
board or software type: a 1000's board differs remote to remote. `concordance -C` reads the
header and writes the jar to region 4; a bare jar crashed libconcord's reader, which took it
for a zip of Data.xml. A 1000 took a build so wrapped and read it back byte for byte
(`afterglow-research/harmony-1000.md` has the run).

## Not yet

RF devices and the five-language tutorial. The 1000 has no transport or
number keys, so the profile offers none: they are on the activity's screens.
