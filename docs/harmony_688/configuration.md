# The `BMBM` configuration: its structures and pointers

A configuration is cut into blocks, each one structure, end to end with nothing between
them: every byte belongs to exactly one block, and the blocks refer to one another only
through pointer fields. A pointer is the target's flash address, `0x020000` + its offset,
three bytes little-endian; zero is no pointer. Laid out in any other order with every
pointer filled in again, a configuration is the same configuration - the header and `JHJH`
first, `GHGH` last, which the firmware looks for there.

An instruction is three bytes: a `u16` operand and an opcode ([program.md](program.md)).

## Boot check

At start-up (`0x0102D6`) the firmware trusts the configuration only with `BMBM` at offset 0,
`JHJH` at `0x58`, and `GHGH` where header entry 0 points. It then runs the boot instruction.

## The header

`BMBM`, then twenty entries of a flag byte (always 0) and a pointer, from offset 4. The
firmware numbers its tables from entry 1: its table *k* is entry *k* + 1, read at 4*k* + 8.
Offsets `0x54`-`0x57` are zero, and `JHJH` follows at `0x58`.

| Entry | Firmware table | Points at |
| --- | --- | --- |
| 0 | - | `GHGH`, the last four bytes |
| 1 | 0 | The state variables' name tree |
| 3 | 2 | The state journal |
| 4 | 3 | The build timestamp |
| 5 | 4 | The screen table |
| 6 | 5 | The font table |
| 7 | 6 | The IR bank table |
| 9 | 8 | The state variable table |
| 11 | 10 | Switch tables: a count, 0 in every configuration seen |
| 12 | 11 | The routine table |
| 13 | 12 | Digit tables, for sending a number as digits ([program.md](program.md)) |
| 14 | 13 | The mode table |
| 15 | 14 | The boot instruction |
| 16 | 15 | Number-entry tables ([program.md](program.md)); empty but in the 659's |
| 2, 8, 10, 17-19 | | Zero |

A table of pointers is a count and then the pointers. The count is a `u8`, but for the
routine table (`u16`), the state variable table (`u16`, then three more `u16`s: the byte
variables, the word variables, and `0x40`) and the screen table (`u24` start screen, then a
`u24` count).

## Strings

After `JHJH`: NUL-terminated strings, the labels screen items point at. A label may point
into another one's last byte - an empty label. Strings no label reaches are kept as they are.

## Screens (entry 5)

Read by `0x011746`, drawn by `0x010C36`.

| Offset | Size | Field |
| --- | --- | --- |
| 0 | `u16` | Items |
| 2 | 1 | Type: 9 a question, 6 a device page, 3 a picture page; 1, 2, 4, 8, 10 also drawn |
| 3 | 1 | Item size |
| 4 | 1 | Flags |
| 5 | 1 | Fonts: high nibble the top lines', low nibble the bottom lines' |
| 6 | 1 | Low nibble: the items' font ([screens.md](screens.md)) |
| 7 | 1 | Top lines |
| 8 | 1 | Bottom lines |
| 9 | 3 | Pointer: the screen's key table, an event list |
| 12 | 3 | Instruction run when the screen is shown |
| 15 | 3 | Instruction run when the screen is left for another (`0x011746`); zero in every configuration seen |
| 18 | | Items |

An item is an instruction, then a field for each of flag bits 1-5 that is set, in that
order. Bit 1 is a pointer to its label (a string), bit 3 to its bitmap, bit 5 to its own
key table (an event list); bit 4 is a two-byte value that instruction `75` looks items up
by, and bit 2 a field not worked out, taken to be a pointer. Bit 2 is set in no
configuration seen; bit 4 only in the 659's one type-10 screen (flags `D3`, 8-byte items),
the list Media shows on Watch TV: a heading (value `FFFF`), then a favourite channel per
item, each item setting a variable to its value, whose handler sets the channel, whose
handler dials it through a digit table and scrolls the list to it (`75`). A screen with bit 3 is drawn as a picture whatever its type.
Bit 6 has a key reach the selected item's own key table before the screen's, and bit 7
has paging past the last item start again at the first ([program.md](program.md)); bit 0
is a drawing attribute. The first
top-lines + bottom-lines items are the screen's text lines; the rest can be selected.

### Bitmaps

A bitmap is drawn column byte by column byte, eight rows a byte, the least significant bit
the top, on the 84 × 48 display's six rows of eight (`0x011AD2`):

| Code | Meaning |
| --- | --- |
| `00` | The end |
| `01`-`3F` | That many bytes follow, drawn as they are |
| `40` | The next row |
| `41`-`7F` | The next byte, drawn (code − `0x40`) times |
| `80`-`BF` | (code − `0x80`) blank columns |
| `C0`-`FF` | (code − `0xC0`) black columns |

## Fonts (entry 6)

A font is `FD`, its height (8), and 254 pointers, one for each character code; zero for a
code it does not draw. A glyph is its width and then that many column bytes, the least
significant bit the top row. The firmware draws a string a byte a character, glyphs one
column apart (`0x016C08`).

## IR signals (entry 7)

The IR table points at banks; a bank is a count and pointers to signals. A signal is 23
bytes: a flag, the carrier period and on time (`u16` each), then two sets of three pointers
to frame sets - the press, the hold and the release - the second set a copy of the first in
every configuration seen. The release is empty (`00 00`) in every configuration seen.

| Flag bit | Meaning (`0x016F2C`) |
| --- | --- |
| 0 | Pulse mode: a space word is a count, not a time |
| 1 | The hold set repeats while the key is held |
| 3 | No carrier |
| 4 | Set on every signal of Logitech's 688 configuration of 2016. Without it, the IR engine stops a signal with a hold set when it repeats (`0x014908`), and a key let go during the press cuts it short; on a 688, a quick tap then sends no whole frame | The carrier is set up at `0x016F2C`.

A frame set is 16-bit words, each a stretch of time, ending at the first `00 00`. Bit 15
set is a mark (the carrier on), clear a space; the low fifteen bits *v* give the length,
0x8000 − *v* microseconds. Timer 0 counts the 1 MHz instruction clock up from the word
to overflow (`0x014DA2`), so `01 00` is the longest space, 32.767 ms, and a longer gap is
several spaces in a row: Logitech's frames each begin with `01 00` and the rest of the
gap. That is how its configurations up to 2012 wrote a silence. Its 688
configuration of 2016, every signal with flag bit 4, writes each silence as 641 µs words
instead: the press begins with 77 of them (49.4 ms), the hold with 149 (95.5 ms), and a
signal without a hold with 781 (0.5 s, the device's gap between keys, which its routines
then no longer wait). Signals are stored as recorded, every repeat written out.

A signal is fixed: nothing in it changes from one press to the next. A protocol with a
toggle bit (RC6, Microsoft's MCE, RECS80) is built with the toggle of its first press on
every press, and its hold repeats that press. Sending a toggle that turns over would take
two signals and a state variable per command; nothing generated does it yet.

The carrier period and on time are in units of 10 ns; the firmware divides them by 100
for the PWM's period and duty in microseconds (PR2 = period − 1, timer 2 unscaled).

## State variables (entries 1 and 9)

Entry 1 is the names: `ED FE`, a `u16` size, `00`, then records `A7`, a length, `00`, the
parent and the id (`u16` each) and the name, the whole ending `EF BE` at the offset the size
gives. A variable's name is `Device::Name_N`, N the number of values it has.

Entry 9's variables are records of an initial value and a range (`u16` each), a `u24`
count, then that many handlers ([program.md](program.md)): 8 bytes each, 11 for kind 3.

## Routines (entry 12), digit tables (entry 13), modes (entry 14)

A routine is a count and that many instructions; the interpreter queues them all at
once, and holds 40 ([program.md](program.md)). A digit table is 44 bytes: a flag, a `u24`
added to the number, the least number of digits, the instructions run first, last, and
before a number of two or three digits, and an instruction for each digit 0-9
(`0x0166C8`). A
mode, like a key table, is an event list: a count and that many (event, instruction) pairs.

## The rest

- Entry 3, the state journal: a `u16` record count and the first and end flash address
  (`u24` each) of the eight-byte records above the configuration. They are not pointers
  into it.
- Entry 4: `DE AD`, the build time as the clock's six bytes, `BE EF`, and a `u24` the
  firmware reads at reset (`0x015EAC`), zero in every configuration seen.
- Entry 15: one instruction, the boot routine's call.
