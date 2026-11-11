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

Font 0 is bold and font 1 regular. Each bold glyph is the regular one drawn again one
column to the right, a column wider; a blank glyph such as the space is the same in both.
A label's bytes are Latin-1 characters.

## The clock

State variables 0-5 (README.md). Minutes, hours, days and months each have one handler:
kind 0, from `FFFE` to 0, `1F F2` the next variable. Seconds and years have none.

## The boot routine

Settings 0-3 := 15, 15, 2, 2 (10, 10, 2, 3 in 2012); push mode 0, the current mode and the
current screen onto the event stack; mode := 3; setting 4 := 100. Their meaning is not
known.

## Mode 0: the keys every mode has

| Key | Instruction |
| --- | --- |
| `B7`, `AB`, `B1`, `8D`, `93`, `94` | Navigation `FFD0`, `FFD1`, `FFD2`, `FFD4`, `FFD5`, `FFD6` |
| `BE` (Off) | Mode := 3 |
| `99` (More) | Navigation `FFA1` |
| `95` | Backlight: toggle |
| `D5` | Backlight on for 30 |
| `8E` (Activities) | Show the Activities list |

A 670 has the backlight on `AD` and `ED`. With an activity, its key (`87`) sets its mode.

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

A 688 of 2012 also has a variable `TrainingWheel::TrainingWheelVisibility_3`: Off-mode
help pages shown until hidden. The later configurations have no such variable.

## Bitmaps as Logitech encoded them

Every page ends with `40`, the last one too, so a bitmap ends `40 00`. Logitech encoded the
drawing as it was composed, not the pixels: a string of text is one literal run, blank
columns inside it included. The same pixels can be encoded other ways, and the remote
draws any of them the same.
