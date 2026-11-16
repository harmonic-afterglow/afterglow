# The `BMBM` program: instructions, state and events

The remote runs the configuration with an interpreter at `0x01382C`, fed by an executor at
`0x013708` from an instruction stack. An instruction is a `u16` operand and an opcode.
Calling a routine pushes its instructions (`0x0103AC`). An IR instruction the IR engine
cannot take yet is run again on the next tick. The interpreter has two accumulators, A8 and
A16.

## Instructions

| Opcode | Operand | Meaning |
| --- | --- | --- |
| `80`-`FF` | value | State variable (opcode − `0x80`) := value, and its handlers run |
| `7F` | n | Call routine n |
| `7E` | n | Show screen n; the screen shown before is left first |
| `7D` | b, n | Queue IR signal n of bank b (the operand's high byte) |
| `7C` | b, t | Queue the IR end, then t tenths of a second before the next, for bank b: Logitech wrote a device's gap between keys and its power-on delay here (a Sharp TV's 500 ms and 1500 ms as 5 and 15, a 670's 5 s for bank 9 as `0x0932`); alone, a pause |
| `7A`, `79` | n | A16 := n, A16 += n |
| `78`, `77` | n | A16 := A16 × n, A16 := A16 ÷ n |
| `7B`, `74`-`76` | | Preserved; not identified |
| `3F` | `Fs`, v | Setting s := v (`0x0137AA`) |
| `3F` | `Dc` or `Ec`, v | c 0-5: skip the next instruction when variable v compares with A16 (`D`) or A8 (`E`); c 6: variable v := it; c 7: variable v := it modulo the range |
| `3F` | `Ck`, n | Indexed action k (entry 16) |
| `1F` | `FF`, m | Mode := m: event 2 to the mode left, 1 to the mode entered, 5 if they are the same |
| `1F` | `FE`, x | Push onto the event stack: mode x, `FE` the current mode, `FD` the current screen |
| `1F` | `FC`, k | Raise event k |
| `1F` | `FB`, `FA`, `F9`, v | A8 := v, += v, × v |
| `1F` | `F2`, `F1`, v | Variable v += 1, −= 1, wrapping at its range |
| `1F` | `F0`, `EF`, v | A8, A16 := variable v |
| `1F` | `F3`-`F6`, t | Switch on A16 or A8 through table t |
| `1F` | `EC`, t | Backlight on for t, bit 7 to toggle, 0 for setting 1 |
| `1F` | `ED`, `EE`, v | Variable v := A16, A8, and no handler runs |
| `07`-`0E` | `FFFF` | The next variable set runs no handler |
| `0F`-`1E` | `FFxx` | Menu navigation: the cursor, the page, selecting |

## State variables

A handler is a kind, a from and a to value (`u16` each) and an instruction, with a second
instruction for kind 3 (`0x015AF0`). `FFFE` is any value; as `from`, `FFFD` is any value but
the new one. Kind 0 runs the instruction once; 1 runs it once for each step forward from the
old value to the new, 2 for each step back, 3 the shorter way, its first instruction forward
and its second back; steps wrap at the range. Kind bit 7 ends the matching there.

## Modes and keys

A key raises an event: its code, `0x80` and up. Events 1, 2 and 5 are a mode's enter, exit
and reselect. An event is looked up through the event stack the boot routine pushes - in
every configuration seen mode 0, the current mode, then the current screen - and the first
event list with that event runs its instruction.
