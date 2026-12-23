# Reading a configuration back as a project

A configuration holds no project, only the program Logitech's software made of one
([program.md](program.md)). Afterglow's builds lay that program out as Logitech's did
([platform.md](platform.md)), so one reader recognises a project in both
(`backends/harmony_688/importing.py`, on top of `reading.py`, which reads every structure
into plain values). A configuration Afterglow built reads back to a project that builds
the same bytes again; Logitech's read as the devices and activities they show.

## Following the program

A routine is followed through its calls into what it does: IR sends (a bank and a signal,
and the wait the `7C` after it gives), waits on their own, state variables set (quietly or
not), screens shown and modes chosen. The welcome's tests (`7A` v, then `3F D1` v), which
skip their caller's next instruction, are left out together with what they skip.

## Devices

- **Which.** The rows of the Devices list, which the Off mode's Devices key (`AC`) shows.
  A row's page sends from one IR bank: that bank is the device's signals. A bank no row
  reaches is a device of its own, named by its number.
- **Commands on keys.** A page's key table names the key (`keys.py`); the command's name
  is what the key map picture for that key says it sends ("Action: IR: Mute"), read with
  the configuration's own fonts: bold for "Button:" and "Action:", regular for the rest.
  Some shapes are several characters: Logitech's font draws I and l alike, and ours O
  and 0 too, and each Latin letter its Cyrillic twin. Such a shape is a letter, not a
  digit, beside a letter ("OK", not "0K"); lower case after a letter when a lower-case
  letter is beside it ("Play"), else upper case ("IR", "PIP"); a Latin letter before its
  twin. Without a picture, the command is named after its key.
- **Commands on the page.** Each of the page's rows after the title, by its label. The
  rows in order, under their texts, are the device's Screen page (`screen_buttons`), so a
  command a key sends that the page shows too stays on it.
- **Copies.** Logitech stored a key's signal a second time for a sequence (a digit table's
  or an input's): the press alone, without the repeat. A copy is the command it copies.
  A signal nothing reaches is its own command, `Signal n`, numbered in turn among them.
- **Power.** The variable `Device::Power_2`: what its handler for 1 → 0 sends is the
  power-on command, and the wait after it the power-on delay; for 0 → 1 the power-off
  command (one command both ways is a toggle, `power_cmd`), and the wait after it the gap between keys. Without one, the device is always
  on. With neither a power-off nor inputs, the gap between keys is the wait after its
  other commands (more than a tenth of a second), and a device whose keys send with no
  wait has a gap of at least 1 s: 1 s, the shortest Logitech sent keys so with.
- **Inputs.** The variable `Device::Input_n`: for each value, the one command its handler
  from any other value sends. An input is named as an activity's Help asks after it ("Is
  the TV set to Hdmi 2?", Logitech's "... set to the EXT 1 input?"), else from its command
  (`InputHdmi1` reads "HDMI 1"). Logitech's inputs switched in steps, through other
  variables, are not one command each; they are left out, with a note.
- **Sound and Picture.** The mode pages the page's Sound and Picture keys show; a device
  with other than both keeps the list (`layouts`). Their rows, in order and under their
  labels, are the device's own Sound and Picture buttons (`layout_buttons`); a command
  only a row sends is named by it (the 659's receiver: Straight, Hall, Jazz...), after
  the page's, power's and inputs' names and before `Signal n`. Where such a page's OK or
  arrow keys send another signal than the page's ([platform.md](platform.md), A device),
  that signal is a command, the key is read as the page's, and a note says which.

## Signals

A signal's words are read back to microseconds, the silence before the press dropped. With
a hold set, the hold's leading silence is the gap that ends the press and its trailing
silence the rest of the repeat's period: the recording's `intro` and `repeat` sections, as
`infrared.lower` writes them. The command is the protocol one when a protocol of the
library renders it back to the same signal, or one of the recording's own frame shape
(`ir_recognise.infer`); else it stays the recording. A protocol that only resembles it is
not taken: Logitech's timings (568 µs for NEC's 562) would change what the remote sends.

## Activities

- **Which.** The rows of the Choose Activity list, each choosing a mode; the key on mode 0
  that chooses the same mode gives its type (`keys.activity_keys`), and an activity on no
  key is `VirtualGeneric`.
- **Starting.** The mode's enter routine: the power variables it sets to 0 are the devices
  it turns on, the input variables it sets its inputs, and what else it sends or waits its
  steps. A device with power whose variable it sets neither way is one it leaves as it is
  (`power_leave_devices`); the rest are switched off, which a project need not say.
- **Leaving.** What the mode's exit event sends: its steps on leaving (`leave`), as
  Logitech's 620 and 659 have one command there. A number entry stopped there is not a
  step.
- **Off.** The power variables the Off mode's enter routine sets to 1 are its list
  (`power_off_all`), written only when it is not every device with power.
- **Keys.** The page the mode's reselect shows, its key table over the mode's own keys
  (Logitech put Sound and Picture on the mode). The volume device is the one the volume
  keys send to, the control device the one most other keys send to (the volume device
  when no other key is routed); a key either sends
  what that routing would (`bound_keys`) or is a macro of its own (`hard_macros`).
- **Rows.** The page's rows: a single command as a screen button, and from the first
  sequence on, favourites. In Afterglow's own configurations every row is a screen
  button, except on the 670 and 620: there the last rows that only dial a channel on the
  control device are channel favourites, as the build put them after the buttons.
- **Sound and Picture.** The pages the Sound and Picture keys show: the keys that differ
  from the activity's, and the rows, kept only where they differ from what the layout
  would be by default (`activity_layouts`), for the device that leaves least to keep.

## Settings

The boot routine's settings: 1 the backlight's seconds, 3 which keys light it. The welcome
is on when the configuration has Logitech's `TrainingWheel` variable.

The language (`locale`) is the translation most of whose words are drawn, of the seven texts
every configuration with a device has: the Activities list's title and the line under it, Yes
and No, and the three questions the Off key's Help asks. English is the default and is not
named. Words that are neither English nor a translation Afterglow has are said in the import's
notes, and the project is left in English. Every Logitech configuration we hold is in English,
so another language has only been read from builds of ours.
