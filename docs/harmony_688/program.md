# The `BMBM` program: instructions, state and events

Read from the 688's firmware 3.0. Every instruction the interpreter has is below; those
Logitech's configurations use are marked **used**, and are the only ones a generated
configuration needs. The rest were read from the firmware alone and no configuration has
run them yet.

## The interpreter

The instructions still to run wait in a ring of 120 bytes, 40 instructions (`0x013430`).
The main loop takes the first one and runs it (`0x013708`, `0x01382C`), then moves every
instruction that one queued to the front, in order (`0x013750`). So a routine called, or
a state variable's handlers, run at once, before the rest of the routine that called
them: as a call would. An instruction is three bytes, a `u16` operand and an opcode.

- **The ring has room for 40.** Calling a routine queues all its instructions at once,
  and one queued while the ring is full is dropped without a sign (`0x01364C`). The
  queue at its fullest is what is left of every routine still running, plus the one
  running now. Logitech's longest routine is 16 instructions, and no configuration of
  theirs queues more than 17. A generated configuration splits a longer routine into
  ones of 16 that call the next (`generate.LONGEST_ROUTINE`), and `limits.py` refuses one
  that could queue more than 40.
- **An IR instruction the IR engine cannot take yet** is put back and run again on the
  next pass.
- **A key goes to the back of the ring** (`0x013514`, below), after what is already
  queued, and is dropped if the ring is full.
- **Showing a screen, or changing the event stack, drops every key still queued**
  (`0x013532`): a key never acts on a screen it was not pressed on.

## Instructions

A and B are the interpreter's two accumulators: A a byte (`0x315`), B a word (`0x316`).

| Opcode | Operand | Meaning |
| --- | --- | --- |
| `80`-`FF` | value | **Used.** State variable (opcode − `0x80`) := value, and its handlers run |
| `7F` | n | **Used.** Call routine n |
| `7E` | n | **Used.** Show screen n: the screen shown before runs its leaving instruction first |
| `7D` | b, n | **Used.** Send IR signal n of bank b (the operand's high byte) |
| `7C` | b, t | **Used.** End the IR, then wait t tenths of a second, for bank b. Logitech wrote a device's gap between keys and its power-on delay here (a Sharp TV's 500 ms and 1500 ms as 5 and 15, a 670's 5 s for bank 9 as `0x0932`); alone, a pause |
| `7B` | n | Run the instruction with opcode n >> 8 and operand (n & `0xFF`) << 8 + A |
| `7A`, `79` | n | **Used** (`7A`). B := n; B += n |
| `78`, `77` | n | B := B × n; B := B ÷ n |
| `76` | n | Scroll the screen shown so that its item n is on it (`0x011944`) |
| `75` | n | Scroll to the item whose bit-4 field (configuration.md) is n (`0x0119C6`) |
| `74` | t, d | Enter digit d into number entry t (below) |
| `3F` | `F`s, v | **Used.** Setting s := v (below) |
| `3F` | `D`c, v | **Used** (`D1`). c 0-5: skip the next instruction if B is = (0), ≠ (1), > (2), < (3), ≥ (4) or ≤ (5) variable v. c 6: variable v += B; c 7: variable v −= B |
| `3F` | `E`c, v | The same with A |
| `3F` | `C0`, t | Start number entry t (below); `C1` stops it, `C2` clears what was entered, `C3` takes it now |
| `1F` | `FF`, m | **Used.** Mode := m: event 2 to the mode left, then 1 to the mode entered; 5 alone if it is the same mode |
| `1F` | `FE`, x | **Used.** Push x onto the event stack: a mode, `FE` the current mode, `FD` the current screen |
| `1F` | `FD`, x | Take x off the event stack, wherever it is |
| `1F` | `FC`, e | Raise event e |
| `1F` | `FB`, `FA`, `F9`, `F8`, v | A := v; A += v; A × v; A ÷ v |
| `1F` | `F7`, n | Run the instruction with opcode n and operand B |
| `1F` | `F6`, `F4`, t | Switch table t (entry 11) on A; on B |
| `1F` | `F5`, `F3`, t | Send A, or B, as digits through digit table t (below) |
| `1F` | `F2`, `F1`, v | **Used** (`F2`). Variable v += 1; −= 1, both wrapping at its range |
| `1F` | `F0`, `EF`, v | A := variable v; B := variable v |
| `1F` | `EE`, `ED`, v | Variable v := A; := B, and its handlers run unless the set is quiet |
| `1F` | `EC`, t | **Used.** The backlight on for t seconds, 0 for setting 1's. With bit 7: off if it is on, else on for setting 1's |
| `07`-`0E` | `FFFF` | **Used.** The next variable set is quiet: no handler runs |
| `07`-`0E` | `FFFE` | **Used.** Raise event 5, reselect, in the current mode |
| `07`-`0E` | `FFFD` | Remember the screen shown, then the same |
| `07`-`0E` | `FFFC` | Show the screen remembered, if there is one, and forget it; then the same |
| `0F`-`1E` | `FF`xx | The screen, the lights and the rest (below) |

The firmware compares opcodes by range: `08`-`0E` run as `07`, `10`-`1E` as `0F`, `20`-`3E` as
`1F` and `40`-`73` as `3F`. Opcodes `00`-`06` do nothing.

### `0F`: the screen and the lights

| Operand | Meaning |
| --- | --- |
| `FFD0`-`FFD2`, `FFD4`-`FFD6` | **Used.** Select the item beside a screen key: left (`D0`-`D2`) or right (`D4`-`D6`), top to bottom (`0x011C86`) |
| `FFA1`, `FFA0` | **Used** (`A1`). The next page of items; the previous one. Past the last or first, flag bit 7 starts again at the other end |
| `FFF3`, `FFF2` | Backlight on, with no time to go off; off |
| `FFF5`, `FFF4` | The transmit light on; off |
| `FF71`, `FF72` | Toggle the backlight; the transmit light |
| `FF80`, `FF81` | A := B; B := A |
| `FFB1`, `FFB0` | Stop the clock; start it again |
| `FF90`, `FF91` | The screen's type − 1; + 1 (1-10, wrapping): a test of the drawer |
| `FFC0`-`FFC2`, `FFC4`-`FFC6` | A := byte k of the seconds counted since start-up; that byte := A |
| `FFE0`, `FFE1`, `FFE2` | The flash log (entry 3): end a record; write A; write B |

A screen key selects by its place on the screen's layout (`0x011C86`). On a list (type 4)
the keys beside the item rows select those items, and a key beside the text lines selects
none. On a device page (6) the middle and bottom keys select the items in the two bands,
left and right; the top ones none. On a question (9) any left key selects the first item
on the page and any right key the second. On a picture (3) any of them selects the item.
How many items a page holds: 1 on a picture; 2 on a question; 4 on types 5 and 6; 3 less
half the text lines on a list (rounded up) and on type 10 (rounded down); 6 on the others.

## Settings

The boot routine sets them; the firmware's own defaults are in brackets.

| Setting | Meaning |
| --- | --- |
| 0, 2 | Read by nothing in firmware 3.0 |
| 1 | How long the backlight stays on, in seconds (5) |
| 3 | Which keys turn the backlight on: 2 every key; 3 only Off, Help, More, Devices, Next, the six screen keys, the four activity keys, Media, Sound and Picture; anything else none (0) |
| 4 | How long a key is held before it raises its held event, in hundredths of a second (75) |

Logitech's boot routine of 2012 sets 10, 10, 2, 3, then 4 := 100. From 2016 it sets
15, 15, 2, 2, then 4 := 100: the backlight stays on 15 seconds, every key turns it on,
and a key is held after a second. A generated configuration sets 1 and 3 from the remote's
settings (the backlight's seconds, every key or the remote's own keys), the rest as 2016.

## Events

A key's code is `0x80` + its scan code, and a key raises up to two events
(`0x010B26`):

| Event | When |
| --- | --- |
| The code (`0x80`-`0xBF`) | The key goes down |
| The code + `0x40` (`0xC0`-`0xFF`) | The key is still down after setting 4's time; then nothing when it is let go |
| The code − `0x40` (`0x40`-`0x7F`) | The key is let go before that |

Logitech used all three: Glow (`95`) toggles the backlight and holding it (`D5`) turns it
on for 30 seconds; in an activity, Help let go (`7D`, 125) asks its questions and Help
held (`FD`) shows the page's key map; in Off, Help down (`BD`) asks. The firmware itself
raises 1 (enter), 2 (exit) and 5 (reselect).

An event is looked up in the event stack from the top (`0x013692`): the boot routine
pushes mode 0, the current mode and the current screen, so the current screen is
searched first, then the current mode, then mode 0. The first match runs, so a screen's
key table overrides its mode's, and a mode's overrides mode 0's. A screen is searched in
its selected item's own key table first, if its items have one (flag bit 5) and flag
bit 6 is set, then in its key table (`0x011BC6`). An event nothing answers does nothing.

While the IR is being sent, a wait after it included, the main loop runs the IR engine
alone (`0x014C4E`): a key pressed and let go in that time is never seen.

## State variables

A handler is a kind, a from and a to value (`u16` each) and an instruction, with a second
instruction for kind 3 (`0x015AF0`). `FFFE` is any value; as `from`, `FFFD` is any value but
the new one. Kind 0 queues the instruction once; 1 once for each step forward from the
old value to the new, 2 for each step back, 3 the shorter way, its first instruction
forward and its second back; steps wrap at the range. Kind bit 7 ends the matching there.

The values live in 64 bytes of RAM (`0x0159EA`): a byte for each byte variable, then two
for each word variable. A variable is numbered from 0 in the table's order, byte
variables first; a word variable's number has bit 6 set, so opcodes `C0`-`FF` set word
variables. At start-up each variable takes its initial value without handlers, but one
whose initial value is `FEFE`. Variable 0 is the seconds: the firmware adds the seconds
to it itself, and at 60 adds one to variable 1 with `1F F2` (`0x015FDA`), which the clock
handlers carry on up.

Going down (`1F F1`, `3F D7`/`E7`) wraps right only for a range that divides 65280 (1-6,
8, 10, 12, 15, 16, 17, ...): the firmware adds 256 − the step, then the range until the
sum overflows (`0x015D46`). No Logitech configuration goes down.

## Tables few Logitech configurations use

- **Digit tables** (entry 13), for `1F F3`/`F5` (`0x0166C8`): a flag, a `u24` added to
  the number, the least number of digits (zeros in front), an instruction run first,
  one run last, one run before the digits when the number is at least 10 (flag bit 1) or
  100 (bit 2) - a "-/--" key - then an instruction for each digit 0-9. With flag bit 0
  that instruction counts as a digit. Logitech wrote one for each device with digit
  keys, 2 or 3 digits, and sent through one only in the 659's favourite channels.
- **Number entry** (entry 16), for `3F C0`-`C3` and `74` (`0x01712E`, `0x01719C`): a
  flag, the most digits (0: no limit), the seconds to wait for the next (0: no wait), an
  instruction, then a `u24` count and that many pairs of a `u24` number - its digits in
  BCD, as `74` shifts them in - and the instruction it runs. When the digits are all in,
  or the wait runs out with flag bit 1, or on `3F C3`, the number entered runs its
  instruction. With flag bit 0 the firmware reads only the one instruction and no pairs;
  no configuration has it. The 659's one: its Watch TV starts entry 0 and leaves it, each
  digit key on its Media list also enters its digit, and the numbers of its favourite
  channels (4, 24) select them on the list. With no most digits and no wait, the firmware
  never takes the number (`0x017116` stops the timer); a generated configuration builds
  the same for each activity with favourite channels.
- **Switch tables** (entry 11), for `1F F4`/`F6`, read at `0x017A38`: a count, then an
  instruction for each value; not worked out further.

## What the firmware does by itself

- **Timers.** Timer 1 counts seconds from the 32 kHz crystal: the clock and the backlight
  (`0x015EF2`). Timer 3 counts milliseconds: a key's debounce and its held time
  (`0x016DCC`).
- **The lights.** The backlight is port F bit 1 and the transmit light bit 0 (`0x01769E`).
  The IR engine lights the transmit light while it sends.
- **Its own screens.** Without `BMBM`, `JHJH` and `GHGH` it runs no configuration and
  draws its own screen; it draws another, probably the low battery one, when port A bit 5
  stays low (`0x012088`).
- **Nothing is kept** across a battery change: the variables start again from their
  initial values and the clock from the build time.
