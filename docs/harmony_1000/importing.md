# Reading a Harmony 1000 configuration back

A 1000 keeps its configuration as the bare `Config.EzHex` jar, and libconcord reads it off
the remote so; a build, and a read Afterglow saves, carry it in an `.ezhex` envelope.
`backends/harmony_1000/importing.py` reads one into a portable project; a build is then made
fresh on the scaffold, as every Afterglow import is ([generating.md](generating.md)). The
backend reads the jar from an unpacked tree, a folder that holds it, or the file itself,
wrapped or bare (File > Import takes the bare jar too: `backend.wrap_bare` wraps it for the
remote its manifest's `Skin` names); a wrapped one whose checksum does not hold is read with a warning, one short
of what its header declares is refused.

## What is recovered

- **Devices** - one per `Device_<label>_default` screen, its type read back from its icon in
  the device list (a type drawn with another's picture comes back as that one). Each
  command's waveform is its `SsIr.bin` sequence
  ([ssir-sequences.md](../harmony_pk/ssir-sequences.md)): the press and the part repeated
  while a key is held, as the recording's sections, and the other toggle's where it has two.
  A second sequence of the same code, sent once ([generating.md](generating.md)), is the same
  command; one that goes on with what the command repeats is that command held for a time,
  read to the tenth of a second. A command with no other sequence than the one sent once
  repeats nothing. Power on/off (or a single toggle) and the inputs come
  from the device's `_Power` and `_Input` state variables; the keys it answers come from the
  screen's bindings. An input of several presses (a source key, then the steps of the
  television's own menu) comes back as all of them, in order, with any pause between them;
  the settle time that ends every input is not kept with it. A press that several inputs
  make is named as a command, not after one of them. The wait after a device's power-on
  code becomes its `power_delay`, and the settle time after its inputs (the one most of
  them use) its `input_delay`, as the device's Timing page shows them. The presses of an action are read in
  the order the remote makes them, a repeated press as often as it is made.
- **Activities** - one per tile on the activity list, its type from the tile's icon, the
  devices it switches on and off from the object the tile starts. A device with power it
  switches neither way is one it leaves as it is (`power_leave_devices`); the starts of the
  2010 configuration only switch on. Its start and its leave (`enter`, `leave`) are the
  inputs they set and the presses and pauses they make, in the remote's order; a press of a
  code no command sends is a command of the device, named after the command sending the
  same code where there is one. Its screens are read place by place - Transport, Numbers, the
  sides, favourites, the page of buttons ([activity-screens.md](activity-screens.md)) - and
  a button of several steps is a `macro` with its pauses. An activity with a page of buttons
  and nothing else comes back as a plain `soft_buttons` list. Its main device is listed first. Roles are an **inference**: volume is the
  device the volume keys go to, control the one most of the other keys do (or,
  with none of them bound, most of its screens' places), display the
  first switched on that shows a picture.
- **An activity's keys** - Logitech bound each activity's keys one by one, so they are kept
  as bound: `bound_keys` lists the keys it binds, and `hard_macros` the ones its roles would
  route elsewhere or not at all (a Watch TV's page keys sent to the television, whose own
  page leaves them free). A command only such a key sends is still a command of its device,
  named by its button's words or else by the key. A configuration imported and built again
  binds every activity key Logitech's did, to the same infrared.
- **An activity's start** - the devices it switches on (`power_on_devices`), in the order it
  does; Help may check the devices in another.
  In one Logitech configuration the starts wait until some devices are done before the others
  (`Infrared.flush` carrying the rest of the start); the import says so, and a build starts
  them together.
- **Off** - the devices it switches off (`power_off_all`), from its own list.
- **Order** - devices in the order of the remote's own device list (the account's order,
  not the IR store's). Off's order (`power_off_order`) is the one the remote sends its codes
  in: Off's first device, then the others by their number in `SsIr.bin`, going round
  (generating.md, "Order and waits"). Off's list and its Help may have them in another.
- **Settings** - the skin, from the manifest, and the language: the catalogue
  (`locale/<code>.po`) whose words the configuration's own screens show, the five-language
  tutorial left out. A configuration in a language Afterglow has no catalogue for imports
  with none set, and builds in English. How long each picture of the slideshow shows is
  read where it is not three seconds. The owner's background and slideshow pictures are
  saved with the project's logos, under `Imported/<name>/`.
- **States with no code** - a device Help asks about although the remote cannot switch it
  keeps its place in the activity's and Off's lists, and an input with no code its name; a
  build asks about them again.

## What cannot be

Logitech kept the command **names** on its servers; a configuration shows only what a screen
draws. A command is named by the words on its button, which are its own name. One no page
shows - Logitech's leave out what a key, the power or an input sends - is named by the key
that sends it (`VolumeUp`) or the input it sets (`HDMI 1`, read from the Help step that sets
it); a command that is none of these is `Command <n>`, counted in the order the file stores them,
so importing twice gives the same names. An input no activity sets has no Help
step: it takes the name on its command's button, or is `Input <n>`. A device's maker and
model, the exact **roles** and RF are not recovered. None of this is guessed.

## The round trip

A project built to a configuration and read back describes the same devices and activities
and builds again (`tests/test_harmony_1000_import.py`). The names it recovers are the ones a
build itself would draw, so a built-then-imported project is the same project; a
configuration Logitech's own server wrote imports with its commands numbered where only it
knew their names.
