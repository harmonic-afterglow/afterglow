# The platform layer: what every configuration holds

Logitech's software wrote the same layer into every 688 and 670 configuration, whatever
was set up on top of it. It is the clock, the keys every mode has, the Off mode and its two
pictures, and the Activities list. Measured across three configurations - a 688 of 2012, a
688 of 2016, and a 670 of 2025 made with no activities - it is the configuration with
nothing set up. Screen, routine and mode numbers below are those of a configuration that
holds only this layer; with devices and activities, Logitech numbered theirs first.

## Layout

The blocks follow one another in this order in every configuration seen:

1. The header, `JHJH`, then every label.
2. The screens, each after its key table, its items' labels and bitmaps, and one empty
   string no item points at; then the screen table.
3. Each font's glyphs then the font, font 0 first; then the font table.
4. The state variables, their table, the switch tables, the modes, their table.
5. The name tree, the boot instruction, the journal, the timestamp, the indexed-action
   tables.
6. The routines, the digit tables, the IR signals and their banks, the routine table,
   `GHGH`.

## Fonts

Font 0 is bold and font 1 regular. Each bold glyph is made from the regular one
(`afterglow/bold.py`): every stroke is drawn a column wider, to the right, or to the left
where that would close the gap after it, so most glyphs are a column wider. One with no
room for that (`N`, `M`, `W`, `m`, `K`) is made two or three columns wider, as Logitech's
are; a blank glyph such as the space is the same in both. A few letters the rule would draw
alike (`U` and `Ü`) are drawn by hand there. Builds before 24 December 2026 drew every
column again one to the right, which closed those gaps: "No Menu" read "Mo Menu". An import
tells which of the two a configuration has by its own fonts, to read its pictures.
A label's bytes are Latin-1 characters. The firmware draws a byte as its font's glyph for
that code, whatever the code is, so a letter beyond Latin-1 is given a code no Latin-1
label uses: `80`-`9F`, then `01`-`1F` and `7F`, in the order the build first meets such a
letter (`generate.CodePage`). The fonts draw each of those codes as its letter. An import
reads such a code by its glyph: the letter of our face drawn the same, Latin Extended-A
first, then Cyrillic, then Greek, since Cyrillic е draws as Latin e does. No Logitech
configuration uses those codes. Their drawing on a 688 has not been tested yet.

## Words

The words a build draws are a catalogue's (`catalogue.py`, `locale/<language>.po`): the
project's language, else English. The Off screen is drawn as the SST-768's are: its first
picture is the Harmony logo (the scaffold's `images/harmony.png`, or a theme's) in its top
four rows, with the words against the right of its last two; the second is the paragraphs
from the left. A translation too long for its place is drawn in English instead.

## Themes

A theme is a folder in `Documents/Afterglow/Themes/harmony-688/`, laid out like the
scaffold (`src/afterglow/scaffolds/harmony-688/README.md`): its Harmony logo, any PNG, and
the typeface every word is drawn in, a BDF font. A letter the theme's typeface lacks, or
draws taller than the remote's eight rows, is drawn from the scaffold's. A build of ours
is told from Logitech's by Logitech's glyphs (`logitech_glyphs.py`), so a themed build is
still ours to the welcome; an import reads its letters beyond Latin-1 with whichever
installed theme's typeface drew them.

## The clock

State variables 0-5 (README.md). Minutes, hours, days and months each have one handler:
kind 0, from `FFFE` to 0, `1F F2` the next variable. Seconds and years have none.

## The boot routine

Settings 0-3 := 15, 15, 2, 2 (10, 10, 2, 3 in 2012); push mode 0, the current mode and the
current screen onto the event stack; mode := 3; setting 4 := 100. The backlight stays on
15 seconds, every key turns it on, and a key held a second raises its held event
([program.md](program.md)); settings 0 and 2 are read by nothing in firmware 3.0.

## Mode 0: the keys every mode has

| Key | Instruction |
| --- | --- |
| `B7`, `AB`, `B1`, `8D`, `93`, `94` | Navigation `FFD0`, `FFD1`, `FFD2`, `FFD4`, `FFD5`, `FFD6` |
| `BE` (Off) | Mode := 3 |
| `99` (More) | Navigation `FFA1` |
| `95` | Backlight: toggle |
| `D5` (Glow held) | Backlight on for 30 seconds |
| `8E` (Activities) | Show the Activities list |

A 670 or 676 has the backlight on `AD`, and `ED` is it held. With an activity, its key
sets its mode (below).

## Modes 1-3

Modes 1 and 2 are empty. Mode 3 is Off: enter calls a routine that shows the Off picture
(routine 0) and sets each device's power state to off; reselect calls routine 0. With a
device, Help (`BD`) and Devices (`AC`) show its screens.

A 670 of 2025 numbers its Off mode 12, after nine empty modes.

## Screens

| Screen | Type | Header | Keys |
| --- | --- | --- | --- |
| The Off picture | 3 | `01 00 03 06 89 00 00 00 00` | The navigation keys and More: show the second picture |
| The second picture | 3 | `01 00 03 06 89 00 00 00 00` | More: show the Off picture |
| Activities | 4 | `n 00 04 06 83 01 01 01 01` | Activities: `07` with `FFFE` |

Its fonts byte `01` puts the title in font 0 and the hint in font 1, and byte 6 the
activities in font 1 ([screens.md](screens.md)).

Each picture screen is one item: no instruction and its bitmap. The two pictures are the
same pixels in every configuration seen. The Activities list's first two items are its
lines: "Choose Activity:" in font 0 and '("Next" for more)' in font 1. Then each
activity follows, setting its mode. The screen table's first `u24` is 1.

A 688 of 2012 also has a variable `TrainingWheel::TrainingWheelVisibility_3`: help pages
shown until hidden (The welcome, below). The later configurations have no such variable.

## The welcome

Logitech's 688 of 2012 shows help as the remote turns off and as an activity starts, until
it is hidden. A generated configuration shows it when the welcome is on. The variable
`TrainingWheel::TrainingWheelVisibility_3` starts at 0, an activity's first picture sets
it to 1, and Yes to "Do you want to hide this help?" sets it to 2. Entering Off and
starting an activity each choose by it, with `7A` v and `3F D1` (skip the caller's next
instruction unless the variable is v) before each of three:

| Value | Off | An activity |
| --- | --- | --- |
| 0 | "Welcome to your Harmony Remote.", Next: "The Harmony thinks ... press Help now.", Next: the Off picture | "The Harmony has now set up your system ...", Next: "If any devices are not set up correctly, press Help now.", Next: its page |
| 1 | "The Harmony thinks ...", Next: the question | "If any devices ...", Next: the question |
| 2 | The Off picture | Its page |

The question's No goes on as the last picture's Next would, and Yes to "To hide this help
for good ...", whose Next does too. Each picture screen is type 3 with flags `A9`: each
picture an item with a key table of its own (bit 5), where Next goes on from the last; an
activity's carry its page's keys, so its keys work while its help shows. Logitech's last
picture sent the owner to the member website; a generated one names Afterglow's setting.

## Bitmaps as Logitech encoded them

Every page ends with `40`, the last one too, so a bitmap ends `40 00`. Logitech encoded the
drawing as it was composed, not the pixels: a string of text is one literal run, blank
columns inside it included. The same pixels can be encoded other ways, and the remote
draws any of them the same.

## A device

A device brings, in Logitech's configurations and in a generated one:

- **Signals**, a bank of them: first those its keys send, in the key order below, then
  those on its page, in the page's order. Each is sent by a routine of its own: the
  signal, then `7C` with the device's gap between keys, as every Logitech configuration
  read does it (a Sharp TV's half second, a Vizio's tenth). Logitech never had a key wait
  more than half a second: a device with a longer gap (1 s, 10 s) sends its keys with
  nothing after them, and its gap is waited only in sequences. A device with no gap set
  waits a tenth. The remote drops a key pressed while the wait runs, so with half a
  second at most two presses a second land.
- **Power and inputs**: a variable `<Device>::Power_2`, 1 (off) to start with, whose
  handlers send its power-on command, then wait its power-on delay, going from 1 to 0,
  and its power-off command going from 0 to 1; and `<Device>::Input_N`, sending the input
  command for each value. Entering Off sets each power variable to 1 (those of the
  project's `power_off_all`, where it has one), and an activity starting those of the
  devices it does not use, but one it leaves as it is (`power_leave_devices`): Logitech's
  in the devices' order, ours in the project's `power_off_order` first.
- **Leaving an activity** raises its mode's exit event (2), however it is left: another
  activity's key, Off, or a pick from the Activities list (tried on a 688, 2026-12-15).
  Logitech's 620 and 659 send one command there - Stop, on leaving DVD, VCR and CD - by a
  call to its send routine (`7F` r) or a bare IR instruction (`7D`). A build does the
  same with an activity's steps on leaving: the first IR command goes on the exit event
  as a call to its send routine, and with a number entry to stop as well (below), both
  go in a routine of its own (`3F C1` t, then the call). A delay, an input or a second
  command there was never seen in Logitech's files nor tried, so it is left out with a
  note.
- **Help**, from the Off mode's Help key (`BD`): "Is the <device> off?". No sends the
  power-off command, sets the power variable to 1 without its handlers, and asks again
  ("Now is the <device> off?", "Is the <device> off?") until "Did that Fix the Problem?".
  A question's words break a word at a time, each line after the first starting with a
  space, the device's name kept whole.
- **A device page**, type 6: the device's name, then the buttons its Screen page arranges
  (`screen_buttons`), in their order, under their texts, a gap closed up - else each
  command no key sends. Its key
  table sends the bound commands, in this order, then `FD`, Help held, shows the key map.
- **Sound and Picture Mode pages**, type 6, from Sound and Picture (`8A` `A5` on the
  688): the device's name, then "(Sound Mode)" or "(Picture Mode)" as a second title
  line, then its sound or picture commands. Each keeps the page's key table, with its
  own key going back to the page and the other key to the other mode page; `FD` shows a
  key map of the same pictures. Of the 82 mode pages in ten Logitech configurations
  (620, 659, 670, 676 and 688), 78 have the page's keys sending the same signals. The
  other four bind the same keys and send another signal from some: OK on the Sound and
  Picture pages of one 676 device and the Picture page of another, and Up and Down on a
  659 receiver's Sound page (its OK, Left and Right are second copies of the page's
  codes). A build does not make that difference: a mode page's keys are the page's. Logitech gave a TV, player or recorder both, an AV receiver and
  the Harmony adapter Sound alone, a satellite or set-top box Picture alone, and listed
  Audio and SubTitle in Sound, SubTitle, Fav and the PIP commands in Picture (none in
  2012). A generated configuration gives them as every remote with the two keys does
  (`activity_layouts.device_kinds`, by the device's type), lists the rows the device
  keeps (`layout_buttons`, as an import reads them or its Sound and Picture pages in the
  device editor arrange them), else its sound or picture settings by name
  (`activity_layouts.device_buttons`), and shows the page's key map from both.
- **A key map**, type 3: a picture for each bound key - "Button:", the key, "Action:",
  "IR: " and the command, "-Exit" - in the order of the second table.
- **The devices list**, type 4, its items in font 0, shown by Devices (`AC`) in the Off
  mode; Devices again goes back to Off.
- **A digit table**: fourteen zero bytes, then a call of the command each of 0-9 sends.

### The 688's keys

Read from the key-map pictures of two 688 configurations, which name each key and the
command it sends, and Logitech's database of Sharp codes, which names the command each of
those keys sent.

| Code | Key | Code | Key |
| --- | --- | --- | --- |
| `83` `96` `B9` `BC` | Up, Down, Left, Right | `BA` `90` | Volume Up, Down |
| `8F` | OK | `84` | Mute |
| `AE` | Exit | `86` `8C` | Channel Up, Down |
| `92` | Info | `9F` | Prev |
| `B4` | Menu | `A9` `A2` `A1` `B0` | 0, 1, 2, 3 |
| `98` | Guide | `A8` `A7` `9E` `A0` `9A` `A4` | 4 - 9 |

The rest no Logitech configuration seen binds; they were read from a 688 itself, with a
configuration binding every code to a screen naming it (`tools/harmony_688_key_probe.py`):

| Code | Key | Code | Key |
| --- | --- | --- | --- |
| `9B` `AD` `AF` `9C` | Play, Pause, Stop, Record | `B8` `B2` | Page Up, Down |
| `B3` `B6` | Rewind, Fast Forward | `A6` | + * |
| `BB` `BF` | Skip Back, Forward | `AA` | Enter |
| `81` `82` `87` `88` | Play Video, Play Music, Watch TV, Play DVD | `89` | Media |
| `8E` | More (the Activities list) | `99` | Next |
| `AC` | Device | `8A` `A5` | Sound, Picture |
| `95` | Glow | `B7` `AB` `B1`, `8D` `93` `94` | the keys left of the screen, then right, top to bottom |

### The 676's and the 670's keys

The 676 (skin 12) and the 670 (skin 50) have keypads of their own: the same keys, wired
to other codes. Read from Logitech's 676 configuration of 2026 and 670 of 2025: each
key-map picture names a key and the command it sends, a page's keys and its pictures are
in the same order but for the few Logitech moved to the front, and keys sending the same
signal name the same command. The digits, the screen keys, Off, Help, Devices, Next and
More are the 688's codes on both.

| Key | 676 | 670 | Key | 676 | 670 |
| --- | --- | --- | --- | --- | --- |
| Up, Down | `8F` `95` | `8F` `95` | Play, Pause | `B8` `89` | `92` `BC` |
| Left, Right | `90` `8C` | `90` `8C` | Stop, Record | `A5` `8A` | `B9` `BA` |
| OK | `96` | `96` | Rewind, Fast Forward | `83` `86` | `B4` `98` |
| Exit | `B9` | `89` | Skip Back, Forward | `84` `9F` | `BB` `BF` |
| Info, Menu, Guide | `92` `B4` `98` | `A5` `8A` `B8` | Page Up, Down | `BB` `BF` (A, B) | `86` `83` (the arrows) |
| Volume Up, Down | `AE` `9C` | `AE` `9C` | +, E (Enter) | `A6` `AA` | `A6` `AA` |
| Mute, Prev | `B3` `9B` | `B3` `9B` | Sound, Picture | `BA` `BC` | `84` `9F` |
| Channel Up, Down | `AF` `B6` | `AF` `B6` | Glow (held) | `AD` (`ED`) | `AD` (`ED`) |

The activity keys are numbered by their place: on the 688 Play Video `81`, Play Music
`82`, Watch TV `87`, Play DVD `88`. The 676's are round, each with a picture: Blue, a
disc, `81`; Green, a television, `82` (Logitech's 676 bound its Watch TV there); Red, a
note, `88`; Purple, a star, More (`8E`), all read from a 676 with the key probe
(tools/harmony_688_key_probe.py), as were its +, A and B (Page) and Media. The 670's are
the 676's too: a tester's key probe of a 670 read Watch a Movie `81`, Watch TV `82` and
Listen to Music `88`, and every other key as the table has it, + `A6` and E `AA` among
them. Its Rewind and Fast Forward scan (`B4` `98`) and its Skip keys skip (`BB` `BF`), as
Logitech's key-map pictures name them; the arrows beside Sound and Picture are Page.

### The 659's keys

The 659 (skin 9), read from a tester's configuration: its key-map pictures name each key
and its command, and its global key table the rest. Help is `A8` (held `E8`, let go
before it is held `68`), Devices `8B`, Off `9E`, More Activities `A2` (the Activities
list), Next `8A`, Glow `8E`, Media `8C`, Sound `85`, Picture `84`, and the screen keys
`9D` `97` `91` down the left and `9C` `96` `90` down the right. Its activity keys, left to
right, are Watch a Movie `A3`, Watch TV `98` and Listen to Music `92`; Logitech's put
Watch PVR on the Movie key, so a recorder's activity goes there. It has no Skip or Page
keys.

| Key | 659 | Key | 659 |
| --- | --- | --- | --- |
| Up, Down, Left, Right | `86` `88` `83` `81` | OK | `82` |
| Exit, Info, Menu, Guide | `89` `87` `8F` `8D` | Prev | `94` |
| Volume Up, Down, Mute | `95` `9B` `9A` | Channel Up, Down | `93` `99` |
| 0-9 | `B2` `A1` `A0` `9F` `A7` `A6` `A5` `AD` `AC` `AB` | + *, Enter | `B3` `B1` |
| Rewind, Play, Fast Forward | `B9` `B8` `B7` | Record, Pause, Stop | `BF` `BE` `BD` |

Its Media key shows Logitech's favourite channels (screen type 10, configuration.md);
Afterglow reads them as the activity's channel favourites, and on every remote with Media
builds an activity's favorites as such a list. The activity editor's Favourites page shows
one column of three names per page. On a 688 running firmware 3.0, ten favourites
occupy four pages, with one on the last page. The format holds up to 254 favourites
(the most rows a list holds, less its heading). On the 670 and 620 the page says they follow the screen
buttons; read back from Afterglow's own configuration, the page's last items that only
dial a channel on the control device are its channel favourites again (one dialled with
a confirm key or a prefix comes back as a screen button, building the same).

### The 620's keys

The 620 (skin 58), read from a tester's remote with the key probe
(`tools/harmony_688_key_probe.py`): every key has the 670's code, its + printed Clear
(`A6`). Logitech's 620 configuration of 2009 names E on its key-map pictures and never
binds Clear; Clear is bound as + is, as the 650 and 700 bind theirs. Help, Devices, Off,
More Activities, Next, Glow, Sound, Picture, the screen keys and the activity keys (Watch a
Movie `81`, Watch TV `82`, Listen to Music `88`) are the 688's and 670's. It has no Media
key.

A key table is in the order of the first table, then Play, Pause, Rewind, Fast Forward,
Stop, Record, Skip Back, Skip Forward, Page Up, Page Down, + *, Enter, Red, Green, Yellow,
Blue. The key map's pictures are in another: Mute, 0-9, Up, Down,
Left, Right, OK, Exit, Info, Menu, Guide, Volume Up, Volume Down, Channel Up, Channel Down,
Prev, then the second table's in that order.

## An activity

Read from the "Watch TV" of Logitech's 688 configurations of 2012 and 2016. Each activity
is a mode of its own, from 4, and the Activities list holds each, setting its mode,
after its two lines, in font 1. Logitech bound Watch TV (`87`) to its Watch TV; a
generated configuration binds each activity key to the first activity of its kind:
Watch TV to a television, PVR or TiVo activity, Play Music to a music one, Play DVD to
a DVD or LaserDisc one, Play Video to a VCR, Media Center video or game one.

| Event | Instruction |
| --- | --- |
| 1, enter | Its start routine |
| 5, reselect | Show its page |
| 2, exit | None |
| 125 (`7D`, Help let go) | Its Help: the first of its "Is the ...?" questions |
| `AC` (Devices) | Its own devices list, whose Devices key shows its page again |
| Media (`89` on the 688, `B2` on the 676, `8C` on the 659) | Its favorites list, in a generated one with favorites; the 670 has no Media key |

- **Starting it** shows its page, then sets each device it needs to on (power variable
  0), each input it uses, and every other device with power commands to off - the
  handlers send what changes, a device's power-on waiting its delay - then runs its own
  steps. A device always on is never switched.
- **Its page**, type 6: its name, then its on-screen commands, then - on the 670 and
  620, which have no Media key - each favourite by its name, a channel sending the control device's
  digits as its numeric block says, and the key that finishes them. Its key table sends, for
  each key, the volume device's command for Volume Up, Down and Mute, and the control
  device's for every other key it has a command on, or the key's own steps where the
  activity gives them; then `FD`, Help held, shows its key map. Steps, and commands an input or
  power change sends, wait the device's gap between keys.
- **Its favorites list**, type 10, built as Logitech's 659 builds its favourite channels
  on its Media key: "Fav. Channels:" ("Favorites:" when some favorite is no channel),
  then the favorites, all from the left ([screens.md](screens.md)), each item's value its
  number. Two variables, as the 659's `<activity>::Channel_n` and
  `<activity>::SurfFavoriteChannels_Channel_n`, start at n, none picked. An item sets the
  second to its number; its handler sets the first, whose handler sends the favorite and
  selects it (`75`). Shown, the list selects the one picked last (`1F EF` v, `1F F7 75`).
  Up and Down both turn its pages (`FFA1`), Left and Right do nothing, Exit, Info, Menu and
  Guide send and show the page again, Help held shows no key map, and Media shows the page
  again; its other keys are the page's. Where favorites are channels, the activity starts
  a number entry when it starts (`3F C0` t) and stops it on its exit event (`3F C1` t); a
  digit on the list also enters its digit (`74`), and each channel's number quietly sets
  the channel picked and selects it. As the 659's, it waits for no digit count and no
  time; by `0x017116` it then never takes a number, but it is built as Logitech built it.
  The 659's own dials a channel through a digit table; a generated one runs the
  favorite's steps. On a remote with Media the favorites are only here; on the 670,
  which has none, they stay at the end of the activity's page. Import reads them back
  from whichever it finds, a channel by the number its number entry selects it by. A
  sub-channel, "9.1" or "9-1", is dialled with the device's command named "." or "-"
  (skipped, with a note, on a device that has none), is not padded, and has no number
  entry, since 91 is another channel; import reads one device's digits around such a
  command as that channel.
- **Its Sound and Picture pages**, type 6, from Sound and Picture (mode keys in
  Logitech's, page keys in a generated one): "Sound" or "Picture", then "(<activity>)",
  then the layout's buttons. Each has the page's key table; its own key shows the page
  again, the other key the other page, and `FD` a key map of the same pictures.
  Logitech's rebound at most OK there and listed the volume device's Sound Mode or the
  display's Picture Mode commands. A generated one builds them from the project's Sound
  and Picture layouts (`activity_layouts.resolve`): the keys a layout binds over the
  activity's - by default volume and mute to the sound device, the direction pad, OK,
  Exit, Info and Guide to the screen - and its buttons. An activity with no screen has no
  Picture page, and its Picture key does nothing.
- **Its key map**, type 3, a picture for each key, in the order 0-9, Mute, Channel Up,
  Channel Down, Prev, Up, Down, Left, Right, OK, Exit, Info, Menu, Guide, Volume Up,
  Volume Down.
- **Its Help** asks of each device it needs whether it is on, and of each input whether
  it is set: "Is the <device> on?", "Is the <device> set to <input>?". No sends what
  would have set it, sets the variable without its handlers, and asks again until "Did
  that Fix the Problem?"; No to that goes on to the next question.

An input variable's handlers go from `FFFD`, any other value, from 2016: an input is sent
only when it changes. Those of 2012 went from `FFFE`, any value.

## What a configuration holds

A build refuses a project over any of these, saying what, where and what to do
(`backend.limits`, rows an editor can also show as used / most; nothing is checked while
editing). Each is a byte in the format; those marked were run on a 688 (2026-12-14).

| Count | Most |
| --- | --- |
| Devices | 255 (run) |
| Activities | 251: four modes are the remote's own (251 run) |
| Commands with IR on one device | 255 |
| Commands on a device's page | 254 (run) |
| Screen buttons on an activity's page; favorites on its Media list | 254 each |
| Memory for power and inputs | 64 bytes: the clock 6, a byte for each device switched on and off, one for each with inputs, one for the welcome |
| Wait between keys | 25.5 s |
| The configuration | 1,835,008 bytes (1,746,215 run) |

The configuration's size is the space bar's (profile `space`, measure `image`): safe up
to 1,746,215 bytes, the largest build seen running; between that and 1,835,008 a Flash
or an Export asks first; past it the build is refused (`space.TooBig`). A sequence
that could overflow the interpreter's 40-instruction ring, or state past its 64 bytes,
is refused as the project's limit (`problems`, `build.sequence_too_long`,
`build.too_much_state`).

A longer wait - a power-on delay or a macro's delay - is several waits in a row, and reads
back as one. A macro has no length limit (200 steps run). A macro's channel step is
dialled the way a channel favorite is, and reads back as the commands it sent; a step
setting a state is left out with a note. A screen button left with nothing to send is
left off its page, with a note. A favorite channel of more than
six digits is listed but cannot be typed; a carrier below 1,526 Hz cannot be sent.
