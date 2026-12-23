# Harmony 880, 885, 880 Pro, 785 and 720 `TPTP` configuration

The Harmony 880, 885, 880 Pro, 785 and 720 are architecture 8. Their configuration is an
indexed image of the Harmony One's family
([../harmony_one/README.md](../harmony_one/README.md)): the master section index, the
two-lane checksum, the command index, contexts, action lists, state variables, timers and
fonts read by the One's rules. This document records where arch 8 differs, and what each
part means on these remotes.

**Status: experimental, and run only in an emulator.** Afterglow opens these configurations
as projects, builds one from a project (`backends/harmony_880/generate.py`) and writes it.
Builds have run in an emulator with the 880's, the 880 Pro's, the 785's and the 720's own
firmware, and libconcord has written them to it. **No build has been written to a real
remote.** The 885 was emulated with the 880's firmware under its own skin number, because no
copy of the 885's is held. (harmony-explorations reports one configuration of Logitech's,
with a change of its own, written to a real 885 by the same steps.) What is marked
[emulator] below was seen there and nowhere else. A rebuild was also compared with
Logitech's file structure by structure, code by code and key by key.

Every configuration of architecture 8 we have reads to its last byte and writes back
unchanged (`backends/harmony_880/container.py`, `read` and `rewrite`): the 880, the 885, an
880 Pro, a 785, a 720, and of their relatives the Monster AV-100, which Afterglow does not
open. A byte no structure owns would be kept and counted, and a structure that does not
decode named.

Much here was first worked out by Danny Bloe in
[harmony-explorations](https://github.com/dannybloe/harmony-explorations) (MIT licence):
the pages, the devices' own screens, the number senders, what `7C` beside a send means, and
the firmware's rules. Each was checked against our own configurations.

## Identity and address space

| Field | Value |
| --- | --- |
| architecture (`PROTOCOL`) | 8 (arch 10, the 890 and 895, has the same cookie: [arch10.md](arch10.md)) |
| skin | 15 (880), 17 (885), 39 (880 Pro); 37 (Monster AV-100), 44 (720), 45 (785), 47 (882) |
| flash | `0x01:0x49`, 2 MiB |
| board | 1.8.0 (880), 2.1.0 (885), 2.2.0 (880 Pro), 0.8.0 (785, 720) in every file seen |
| configuration base | `0x020000` |

Pointers inside the payload are absolute 24-bit addresses from `0x020000`. The profiles name
the board and the flash chip seen. A file that names another still opens
(`any_revision_opens`); a write to a remote with another asks first.

## The container

| Offset | One (`GSPM`) | 880 family (`TPTP`) |
| ---: | --- | --- |
| `0x00` | `GSPM` | `TPTP` |
| `0x04` | address of the final `PTYY` | address of the final `DKDK` |
| `0x08` | `0x1600` | `0x1500` |
| `0x0c` | 20 x `u32` master index, section 8 absent | the same, sections 8 **and 19** absent |
| `0x5c` | | three zero bytes |
| `0x5f` | `LWJL` at `0x63` | `WLWL`, then the key table every context shares |
| end - 6 | two-lane XOR checksum, seed `0x21 0x43` | the same rule |
| end - 4 | `PTYY` | `DKDK` |

Section 19, the One's touch zones, is absent: there is no touch screen. The keys beside the
display take their place.

| Section | Holds |
| ---: | --- |
| 0 | names of the state variables, as on the One |
| 1 | `08 08`, the skin, a `u32` version |
| 2 | the log area: `u16` records, `u24` start, `u24` end - outside the configuration |
| 3 | the build date (below) |
| 4 | the event map: `u24`, then an event and a screen for each of 30 events |
| 5 | devices, and each device's commands |
| 6 | screens (`u24` count) |
| 7 | fonts |
| 9 | the opening action list, then a copy of every page's key list |
| 10 | contexts: one an activity, and the remote's own |
| 11 | action lists |
| 12 | drawing programs called by number |
| 13 | timers: `u8` kind, `u24` seconds, an instruction |
| 14 | state variables |
| 15 | value maps (`u8` case count) |
| 16 | nine groups of the platform's parameters |
| 17 | number senders |
| 18 | an empty digit entry table (`00 00`), then the pictures |

**Build date:** `df ad`, second, minute, hour, day, weekday, month, year, `bf ef 00 00 00`.
The day and the month count from 0, the year from 2000, and the weekday from Sunday. The
clock's own variables count the same way.

**Copied key lists.** Logitech keeps a second copy of every page's key list after the opening
list. Nothing points at them. Their calls go to action lists of their own that do the same.

## Commands

A device's commands are records of their own shape. The table points seven bytes into one:

| Bytes | Field |
| ---: | --- |
| 1 | 0 |
| 3 | carrier period, ns |
| 3 | half of it |
| 1 | class: 1 |
| 3 | the record's own address |
| 1 | groups: 1, or 2 for a code with a toggle |
| 9 each | addresses of the blocks sent at a press, while held, and after; 0 for none |

A block is little-endian words, a zero last: bit 15 set is a mark, clear a space, in
microseconds. The blocks play straight after one another. A press or held block ends in a
short space, where the remote looks at the key again; it is no part of the signal. A command
whose blocks hold no mark sends nothing.

**One command, two records.** A key held down has to repeat; a step of a sequence must not.
Logitech keeps a record for each:

| | From a key | In a sequence, and for power and inputs |
| --- | --- | --- |
| held block | the code's repeat | none: it is sent once however long the key is held |
| silence in front | the device's own for a held key, often 50 ms | the device's delay between devices |
| wait after it (`7C`) | the wait between repeats | the delay between keys |

So a power toggle bound to a key is sent once too. An import joins the two records into one
command, and a build makes each where it is needed.

## Screens

A screen is `u8` kind, `u24` its own key list, `u16` pages, and a `u24` for each page. **A page
is 6 bytes** - `u24` key list, `u24` drawing program - with no leading template byte; the One's
is 7. A key works on every page when it is in the screen's own list, or in the context's.

A page is a title over cells in two columns, each beside its key. On the 880, the 885 and the
880 Pro there are four rows:

| Row | Left | Right |
| ---: | --- | --- |
| 1 | `0x85` | `0xad` |
| 2 | `0x86` | `0xae` |
| 3 | `0x87` | `0xb0` |
| 4 | `0x88` | `0xac` |

The title is at (3, 10). Rows are 32 pixels apart from y 24, and the right column starts at x
64. A label is one line, or two with the first 13 or 14 pixels above; a third word is
dropped, so a device's or an activity's title or variable names it better than its button. A
name cut short to fit ends in "..". Where both keys of a row do the same, the label is
one button across the page, as older configurations draw their menus.

**A 785 and a 720 have three rows**, 42 pixels apart from y 24, so a cell is 64 x 42. Labels, menu
pictures and logos keep the 880's sizes; a picture stands on the cell's lower line and a logo
in the cell's middle.

| Row | Left | Right |
| ---: | --- | --- |
| 1 | `0xb9` | `0xb3` |
| 2 | `0xba` | `0xb1` |
| 3 | `0xbb` | `0xb4` |

A place may be left empty: its key is in no list and nothing is drawn but the line. A page's
number and arrows are at the bottom when there are several.

**The menus have one column or two.** The Activities menu and the lists of devices are drawn
as cells, or as rows across with the picture at the left and the name at the
right, each row on both its keys. One configuration uses one form for all of them, and pages
of commands always have two columns. It does not follow from how many entries there are, so
it was the owner's choice.

## Drawing

The One's instructions, but for these:

- **`03` copies part of a picture to the screen**: `u8` x, y, source x, source y, width,
  height, `u24` picture. Pages open with one that puts back the background below the status
  bar. (An earlier version of this document took it for a gradient fill. The length was
  right, the meaning was not.)
- **`15` inverts a rectangle**: `u8` x, y, width, height.
- `16` and `17` do not exist.

A colour is RGB565 with its high byte first, in a rectangle and in a glyph as in a picture
[seen in the application running in an emulator].

Text is one byte a character: there are no two-byte codes.

## Text

Section 7 holds the fonts in the One's records. A code is one character in every font of the
image, numbered as the image's texts first use it, so code 40 is another letter in the next
configuration. Logitech's faces do not change, so a code is read by its glyph's shape
(`glyph_shapes.py`). Two pairs look alike:

- No face tells `I` from `l`. The lower of the two codes is `l`: the firmware's own screens
  come first, and say "level" before "IR".
- Some faces draw `O` and `0` alike. Another font of the image settles them.

A name beside a key has 58 pixels a line, 59 when it is cut short with "..": from x 3 on the
left, up to x 125 on the right. So two lines that would fit in one of them had a space between
them; a wider pair may be one word, broken where its parts meet. The first line holds as much
as fits. A space is 3 pixels wide in the fonts of these names and of the titles, 3 or 4 in the
others. A build uses 3 for the names, and breaks a name where Logitech's wider typeface did.

A code nothing reads is shown as "?" and counted. `tools/harmony_880_glyph_shapes.py` lists
the shapes of a configuration the table does not know.

## Keys

A key's code is `0x80` or its scan code. The three remotes share a keyboard matrix but not
what is printed on the keys:

| Scan code | 880 | 885 | 880 Pro |
| --- | --- | --- | --- |
| `0x0b` | Mute | Mute | Sound |
| `0x13` | - | Green | Down arrow |
| `0x14` | Up arrow | Red | Mute |
| `0x28` | Prev | Prev | Picture |
| `0x34` | Down arrow | Blue | Prev |
| `0x3c` | - | Yellow | Up arrow |

The others are the same on all three (`keys.py`). `0x92` is Exit, `0x98` Replay, `0xb5` Skip,
`0x9f` Clear and `0xbf` Enter. The remote's own flow uses Activities `0x81`, Off `0x82`, Help
`0x83`, Device `0x8a`, Media `0xa6`, Glow `0xa9` and the two keys below the screen, `0x8c` and
`0xab`. What a key sends does not name it: a Channel key may send "Up".

The 785 and the 720 share another matrix, and have no Media or Glow key:

| Keys | Codes |
| --- | --- |
| Activities, Device, Help, Off | `0xb5`, `0xb7`, `0xb6`, `0xb8` |
| the two below the screen | `0xbd`, `0xa1` |
| Up arrow, Down arrow | `0xa4`, `0x81` |
| Red, Green, Yellow, Blue (785 alone) | `0x9a`, `0xbf`, `0x9c`, `0x8c` |
| Menu, Guide, Info, Exit | `0xa2`, `0xbe`, `0xa3`, `0x82` |

The rest is in `keys.py`. No key was pressed to find these: each was worked out from
configurations of both, by the infrared behind it, the pages it turns and the codes the application
names.

## Devices

The Device key opens a list whose rows each open a device's own screen. Everything that
screen's keys and buttons send goes to that one device, which ties a screen to a device of
section 5. There is a list for each activity, one for none, and one nothing opens; the one
with the most rows gives the order.

A command's name is stored nowhere. It is named by the button that sends it, else by its key,
else by the part it plays in the device's power or inputs. A label broken over two lines
where a word ended loses the break: "Power" over "Toggle" is PowerToggle. One that nothing
names keeps a number ("Command 5B").

## State variables

Section 14 is the One's activity engine. Variables 0 to 17 are the firmware's; the first of a
household's own follow, and section 0 names them:

| Name | Holds |
| --- | --- |
| `<Device>_Power_2` | whether it is on; `0 -> 1` turns it on, `1 -> 0` off |
| `<Device>_Input_<n>` | its input: reached from any other directly, or from each other by steps |
| `<Device>_<State>_<n>` | another state, a TV's screen menu for one |
| `CurrentActivityState_<n>` | the activity that runs |
| `<Activity>_Channel_<n>` | a favourite: writing it dials the channel |

A variable is its first value, its highest, and transitions: from, to, and the instruction
the change runs. A `from` of `0xfffe` is any value, the new one too, so choosing an input
again sends its code again. `0xfffd` is any **other** value: choosing it again sends nothing.

An activity's start may write one of a device's other states besides its input. A project
keeps that as a `state` step. Help then asks about that state and what the input itself sets,
not about the list the input opens.
`07 ffff` in front of a write makes it silent: the value is noted and nothing is sent, as when
switching a device on is known to choose an input (`input_after_power_on` in a project).

All variables share 64 bytes of memory, one each and two for a value past 255. The platform
takes 29 of them.

**`7C` beside a send is a wait after it**, in tenths of a second on that device's queue: no
hold and no repeat count. In a power transition it is the device's delay between keys; in an
input's, its input delay. One at the top level of the `0 -> 1` list is the time the device
takes to come on.

## Activities

A context that writes `CurrentActivityState` as it is entered (key code `0x01`) starts an
activity. Its entry shows a "Starting" page, writes each device's power and input, and settles
on the activity's own screen; key code `0x02` is what it does as it is left. Buttons in the
Activities menu select a context with `1F`, band `0xff`.

**With the Remote Assistant on** the entry ends in a test: `71` with bit 15 set runs the first
of the next two instructions or the second. It leads to a note ("If any devices are not set up
correctly, press Help"), whose one button leads to the activity's screen.

Key code `0x05` is the activity chosen while it runs: inputs and the start's steps are sent
again, but not a Play that ends them.

**Off** is the context after the platform's own that starts no activity. Its Devices list has
the devices in the order they are switched off. An activity's list has the device it
controls, then the others it uses, then the rest in Off's order.

**Help** asks about each device an activity uses, in that order: whether it is on, then
whether its input is right. No sends the code again and asks once more. A code that may undo
itself, such as a toggle, is sent only after a No.

On an 880 Pro the Sound and Picture keys open an activity's or a device's screen of that
name.

## Favourites

Media opens a screen of them in the activity's context. On a 785 or a 720, which have no
such key, the last of the activity's buttons opens it, "Favorite Channels", and "Exit" leads
back. A button writes the activity's channel variable, and the value's transition dials the
number. One with a logo draws the picture at its cell's corner, and no text.

## Number senders

Section 17 holds a record for each device that takes a number. An action list loads the
number (`7A`) and runs the record (`1F`, band `0xf3` or `0xf5`):

| Bytes | Field |
| ---: | --- |
| 1 | flags: with 4 the prefix is sent from 100 on, with 2 from 10 on, else from 10000 on |
| 3 | base, added to the number |
| 1 | the least digits, zeros put in front |
| 3 x 3 | instructions run first, last, and as the prefix |
| 3 x 3 | addresses of three tables of ten instructions: for the first digit, those between, and the last |

## Pictures

The One's records: mode 0 is raw RGB565, mode 1 runs. The screen is 128 x 160.

## The light

The platform's lists switch the light with `1F e910` and turn it off by a timer. A 785's and
a 720's switch one more in the same places, `1F e930`, and `1F e932` where the Glow key's
timer ends. What that one lights is not known.

## Type icons

The menus draw a picture behind each name: 64 x 32 at the right of a cell, 128 x 32 across a
row. Activities and devices have pictures of their own. Whole configurations have none, on
remotes of the same model and software, so it is taken for a setting and kept as one. A few
types have none where every other entry of the menu has: Teletext was seen so, and lights,
turntable and media player activities, which are taken for Custom / Other.

No configuration says which type a picture stands for. It is read from the words beside it
(`type_icons.py`), and only where they are clear. The pictures a build draws are in
`scaffolds/harmony-880/`, whose `NOTICE.md` lists every type in one of five groups:

1. Logitech's picture, seen with this meaning. Only these give a type on an import.
2. Logitech's picture, with a meaning Afterglow gave it.
3. Made by Afterglow out of Logitech's pictures.
4. The Harmony 800's picture, scaled, toned and cut to the cell by Afterglow.
5. No picture.

Several types share a picture. An import takes the one Logitech's configurations show for it,
and says which names to check when the file is one of Afterglow's builds. The list of types is
the 900's. That the 880's software had the same list is an assumption: the names its
activities have by default agree with it, and nothing seen contradicts it.

## Remote settings

| Setting | Where |
| --- | --- |
| backlight timeout | the seconds of the first timer whose list opens with `1F e910` |
| wake when picked up | `3F f101`, which arms the sensor, in any list |
| 12 or 24 hours | whether the clock's program draws AM and PM |
| Remote Assistant | off when the opening list goes straight to the menu, after `1F fefe` |
| pictures in the menus, columns | what the menus draw |
| background | the picture behind the first screen |
| slide show | the screens that each start a timer showing the next; up to eight were seen |

The background and the slides are the remote's own or the owner's. An owner's are saved with
the project's logos on an import, and a build draws them.

The texts of the remote itself are part of the configuration. A build writes them in the
project's language when `locale/` has a catalogue of it
([`README.md`](../../src/afterglow/backends/harmony_880/locale/README.md) there is for its
translator), else in English, and says so. An import knows the language by the words the
menus and the clock show. The weekdays of a German, Italian or Dutch configuration stay as
they are even without a catalogue.

Letters are numbered as a build first uses them, and a Cyrillic or Greek letter may be drawn
exactly as a Latin one. A build then gives the Latin letter the number just before it, with
no glyph when nothing says it, so an import can tell the two apart.

## Themes

A theme is a folder in `Documents/Afterglow/Themes/<remote>/`, laid out like the scaffold's
folder; [`THEME.md`](../../src/afterglow/scaffolds/harmony-880/THEME.md) there tells its
maker what is in it, and [the 785's and 720's](../../src/afterglow/scaffolds/harmony-785/THEME.md)
has their taller cells. `artwork.look` lays it over the scaffold: a picture, a typeface, a
kind of text's `look` and the two colours under `layout` are the theme's where it has them,
and nothing else in its `assets.json` is read, so a cell, a row or a font's height stays
the remote's. A picture of another size, one with transparent pixels where nothing is
behind it, a file that is not a picture or a font, or a colour that is none stops the build
and is named. The owner's own background and slides go over the theme's.

The configuration holds no theme's name. An import (`theming.recognised`) holds the file
against the themes in the folder: the text colours have to be the theme's, the status bar
too, and at least one thing in it the theme's alone. Then the theme's typeface reads the
names, and its background is not taken for the owner's picture.

## What a build must keep to

The firmware checks the cookie, the markers and the checksum, then runs what it finds.
`rules.py` therefore refuses a build that breaks one of these. All of Logitech's
configurations held pass them.

- The first 18 variables, 34 screens, 7 contexts and 4 programs are the firmware's, in order.
- Every number an instruction holds is a place that exists.
- The variables fit their 64 bytes.
- The action queue has 40 places. Running a list puts all of it at the queue's head, so a
  list that runs lists adds up; none may run itself.
- Event `0x2d` holds the transmitter until `07 fffa` answers it. The context whose keys work
  on every screen answers it, and so does every screen that binds it.
- A command's press block ends on a silence. Its third block, the ending, is sent only after
  the second, the repeat [seen in the application running in an emulator]: a code sent once
  stops after the press. Some of Logitech's own commands have an ending and no repeat, so
  theirs never goes out, and one read from such a file is built as it was. Any other code
  sent once has its ending in the press block.
- The opening list is one instruction. The parameter groups have their fixed lengths.
- One wait is at most 100 tenths of a second.
- Every letter written is in its font, and nothing is drawn past the edge.
- The image ends before `0x1d0000`, where a write stops.
- The opening list does not come to `07 fff6`, which powers the remote down.
- The runs of a letter or a picture cover exactly the size it says.
- A variable's count of changes is one byte; the byte after it is 0 in every file held.

What the firmware does with each was read in it by harmony-explorations, on the 880; the
numbers were compared with every configuration held, the 785's and the 720's too.

`rules.py` holds a build and every file about to be written against this list, the skin and
the structure of the whole file, and nothing is written when one fails - forced or not. The
last three rules come from files that hung the application [emulator]: a configuration that
was sealed again after damage, 69 with one thing wrong each and some thousands with bytes
changed at random. Every damaged file that hung is refused now, on the 785's firmware as on
the 880's.

**Passing is not proof.** The check does not catch:

- a file that is well formed and does the wrong thing: an opening list that does nothing, a
  timer set to nothing, another device's codes;
- a wrong version, date or log area;
- a fault met on a screen nobody opened. Of the damaged files that pass, each ran in the
  emulator with only a few of its keys pressed.

## When a write goes wrong

A write erases the old configuration, sends the new one, reads it back, sets the clock and
restarts the remote. All of this section is [emulator]: libconcord's own code, with its USB
layer joined to the emulated remote's USB chip, on the 880's firmware and again on the 785's
and the 720's. None of it was tried on a real one.

- **Interrupted while sending.** The remote starts on a small configuration of its own,
  shows "Go to Website to update settings" and answers over USB. A second write works. The
  half-written configuration still says how long it is, so it is read and saved like a whole
  one; Afterglow says such a backup cannot be put back.
- **A configuration that hangs the application.** The remote may not answer over USB at all.
  The boot block still does: take the battery out, hold Off, put the battery in while
  holding, and keep holding until "Safe Mode Requested!". The key has to be down before the
  battery goes in, or within about a second and a half after. It never looks at the
  configuration, and a write from there brought back every hung one tried.
- **Reading in the boot block is wrong.** libconcord identifies the remote there (skin,
  board and flash as usual, software type 3, firmware 4.0, or 4.2 on a 785 and a 720). The
  boot block gives its protocol as 0, for which libconcord expects another packet layout, so
  what it reads is wrong from the tenth byte on. A backup would be saved without an error,
  and the check after a good write fails. So Afterglow takes no backup there, treats that
  failure as "written, not checked", and restarts the remote (`usb.safe_mode_reads` in the
  profile).
- **The clock.** The application starts it from the configuration's own date. libconcord
  sets it before the restart, which loses it, so Afterglow sets it again afterwards
  (`usb.clock_after_restart`).

A write stays inside the configuration area: libconcord erases whole 64 KiB blocks from
`0x020000`, as many as the file needs, refuses a file that ends past `0x1d0000`, and changed
nothing below `0x020000`, where the firmware is.

## Where a build differs from Logitech's

A configuration imported and built again does what it did, with these differences:

- Texts are in English, where their language has no catalogue, and in another typeface, so a
  long name may be cut a letter earlier.
- The clock's settings offer eight years from the build's own, and name hours with AM and PM.
- Lists, records, maps and copied key lists that nothing uses are not written.
- A favourite is dialled with the digits' own codes, not through a number sender.
- An activity is noted as running after its devices are switched, in every build; software of
  2008 noted it before.
- Help asks in the devices' order.

## What an import leaves out

- **Buttons that only note a state**, On and Off on a device's own screen as software of 2008
  has them, and a key there that sends two commands. The notes name them.
- **Names the file cuts short** with "..", when nothing in it holds the whole name.
- **A picture that stands for no type**. The notes name the entry.
- **The language** of the remote's own texts where `locale/` has none of it, but for the
  clock's weekdays.

A build leaves one thing of a project out: it does not wait for a television's apps to start
before it chooses one of them (`app_power_delay`), and says so.

## Not known yet

- Whether a configuration Afterglow builds runs on a real remote. In the emulator builds
  start, open their pages and send what the originals send.
- What a real 885, 785 or 720 reports from its boot block.
- Whether every key of a 785 or a 720 is where its configurations say, on a real one.
- Which other flash chips these remotes were made with. The application reports one it does
  not know as `FF:FF`, the boot block by its own number; libconcord cannot erase a chip
  missing from its table.
- What the values of section 16 mean, beyond their lengths.
- The boards of remotes nobody has shown.
