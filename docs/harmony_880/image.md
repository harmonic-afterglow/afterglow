# Harmony 880/885 `TPTP` configuration

The Harmony 880 and 885 are architecture 8. Their configuration payload is the same
indexed image family as the Harmony One's ([../harmony_one/README.md](../harmony_one/README.md)):
the master section index, the two-lane checksum, section 5's command index and its
25-byte records, the object table, the timer table, section 10's contexts, the activity
records, the screen index and key registers, and the font records all read with the
One's rules. This document records only where arch 8 differs, and what is not known yet.

**Status: reading only.** Nothing here has been written to a remote. Measured on two user
configurations of a Harmony 885 (skin 17, flash `0x01:0x49`, board 2.1.0, firmware 4.4),
read with libconcord (`usbnet-link`) on Windows, and one firmware and safe-mode dump of
the same remote. Statements are marked *confirmed* (both configurations agree) or
*hypothesis*; where a field's meaning is unknown it is preserved verbatim.

**Cross-check on a second remote:** the configuration attached to issue #20 (another
owner's 885, skin 17, Dutch labels, 852 992 bytes) reads with the same changes and
nothing more: checksum and `DKDK` end, header word `0x1500`, `WLWL` at `0x5f` with count
`0x3a`, 18 sections (8 and 19 absent), the One's reader with 6-byte screen slots and
10-byte opcode `0x03` reads its 6 devices and 10 activities, and the glyph shapes solved
from the first remote read 64 of its 69 codes and 363 of its 397 label strings.

## Identity and address space

| Field | Value |
| --- | --- |
| architecture (`PROTOCOL`) | 8 (880, 885; arch 10, the 890, uses the same cookie) |
| skin | 17 (885) |
| configuration base | `0x020000` (libconcord's arch-8 config base) |

Pointers inside the payload are absolute addresses based at `0x020000`. *Confirmed.*

## Where the outer structure differs

| Offset | One (`GSPM`) | 880/885 (`TPTP`) |
| ---: | --- | --- |
| `0x00` | `GSPM` | `TPTP` |
| `0x04` | address of the final `PTYY` | address of the final `DKDK` |
| `0x08` | `0x1600` | `0x1500` |
| `0x0c` | 20 × `u32` master index, section 8 absent | the same, sections 8 **and 19** absent |
| button map | `LWJL` at `0x63`, then the count | `WLWL` at `0x5f`, then the count `0x3a` (58) |
| end − 6 | two-lane XOR checksum | the same rule (seed `0x21`, `0x43`) - *confirmed* |
| end − 4 | `PTYY` | `DKDK` |

The byte after `WLWL` is the count of the key register at `0x63` - the first screen
trailer's header points there - as on the One.

Section 19, the One's touch zones, is absent: the 880/885 has no touch screen. Its eight
softkeys beside the display take their place (below).

## Screens

Section 6 is the One's screen index (175 screens in one configuration). **A screen slot is
6 bytes** - `u24` key register, `u24` drawing program - with no leading template byte;
the One's slot is 7. *Confirmed.*

Labels are drawn in two columns (left x = 3, right x = 68..110) and four rows
(y = 42, 74, 106, 138; a two-line label's first line 13 px higher): one per softkey.
The softkey key codes, *confirmed* on an 885 by IR: each softkey of a device page was
pressed alone, its IR learned by a Harmony 665 (libconcord's learning through Afterglow's `concord.py`, nothing written) and
matched to that screen's bindings (eight distinct NEC commands):

| Row | Left | Right |
| ---: | --- | --- |
| 1 | `0x85` | `0xad` |
| 2 | `0x86` | `0xae` |
| 3 | `0x87` | `0xb0` |
| 4 | `0x88` | `0xac` |

Without touch zones the One's reader cannot tie a label to its command (it does so
through the menu rows' zones); on the 880/885 a label's position names its softkey by
this table, and the slot's key register binds that key code.

## Drawing opcode `0x03`

The One's drawing VM has no opcode `0x03`; the 880/885 uses it on most screens, and the
One's reader stops there. It is **10 bytes**, `03 x y w h c1:u16 c2:u16 n`: with that
length every drawing program in both configurations reads to its end, no unknown opcode
is left, and the walk reaches about twice as many blocks and three times as many labels.
*Length confirmed.* Seen as `03 00 00 00 00 800c a009 0a` and the same with y = 12 (below
the status bar). *Hypothesis:* a fill of the area from (x, y) to the edge (width and
height 0) in two RGB565 colours - a gradient in `n` steps.

## Text

Section 7 holds the fonts in the One's records. Labels are glyph-code strings in the
drawing programs (`text`, `inline_text`). The fonts declare a 75-glyph repertoire
(codes `0x01`..`0x4b`), which none of the One's proved tables covers, and the One's
glyph shapes read 3 of its codes: the 880/885 fonts draw their own shapes.

Codes are image-local, as on the One. One configuration's table was solved from known
words - digits, month names, and the firmware's German system messages ("Batterie
schwach", "Abgesicherter Modus", "Gehen Sie zur Website, um die Einstellungen zu
aktualisieren.") - and turned into shape fingerprints (243 shapes, 71 characters; `l`
and `I` share a shape in three faces). Those shapes read the second configuration,
whose codes differ, by shape alone: 71 of its 77 codes and 374 of 385 strings.
*Confirmed.* A few symbol glyphs are unknown.

## Hard keys

Section 10's contexts bind hard-key codes (`0x8b`..`0xa8`, `0xb2`..`0xbe`) to objects.
The names the One's reader gives these commands come from the One's scan-code table
(`harmony_one/keys.py`) and do not apply. Measured on an 885 by IR (one key per
capture, the learner told which key to expect; a key counts when its capture is
recognised exactly as a command the context binds to exactly one key code; digits and
Volume/Mute were also checked by what they must send or by two agreeing captures):

| Key | Code |
| --- | --- |
| 0 1 2 3 4 | `0xa0` `0x99` `0xb9` `0xba` `0x9a` |
| 5 6 7 8 9 | `0xbd` `0xbb` `0x9d` `0x9b` `0xbe` |
| Volume + / - | `0x8d` / `0x8f` |
| Mute | `0x8b` |
| Channel + / - | `0xa5` / `0xa4` |
| Up / Down / Left / Right / OK | `0x90` / `0xa2` / `0x8e` / `0xa3` / `0xa1` |
| Menu | `0x91` |
| Red / Green / Yellow / Blue | `0x94` / `0x93` / `0xbc` / `0xb4` |
| Stop / Play / Pause / Rec | `0x95` / `0xb8` / `0xb7` / `0x96` |
| Rewind / Forward | `0x97` / `0xb6` |
| Prev | `0x92` or `0xa8` (both bound to the same command, not separable by IR) |

Info, Guide, Exit, Clear, Enter, Skip and Replay sent nothing in the measured activity;
Off, Activities, Help, the page keys, Glow, Device and Media were not measured (they
drive the remote itself or would switch devices). Codes left without a key: `0x81`
`0x82` `0x83` `0x8a` `0x8c` `0x92`/`0xa8` `0x98` `0x9f` `0xa6` `0xa9` `0xab` `0xb2` `0xb3`
`0xb5` `0xbf`, and `0x06` `0x07` `0x2d` from the key register. The key register's row
order is not the physical layout (the measured keys fall scattered). What a key sends
does not name it either: in the measured configuration Channel + sends RC6-MCE "Up".

## Activities

The One's activity records read as they are: enter, leave and refresh hooks; the enter
hook writes the section-0 state variables (`<device>_Power_2`, `<device>_Input_n`,
`CurrentActivityState`). The Activities menu's labels are reached once opcode `0x03` is
read. A menu key's object is one atom `0xFFnn / 0x1F` (and `0x0000 / 0x99`), where `nn`
is the activity's ordinal (= its section-10 context): band `FF` of opcode `0x1F` starts
activity `nn` (the One documents band `FE` as pushing a context). *Confirmed* through the
softkey map: every menu label leads to the activity whose state writes fit its name.

## Other sections

- Section 3: `df ad`, a seven-byte stamp, `bf ef 00 00 00`, as on the One.
- Section 13: the One's timer table (15 timers in both).
- Section 9 opens with a one-atom list calling object 10 in both.
- Sections 1, 2 and 16: identical in both configurations.
- Section 18 runs to the checksum and holds pictures and drawing data.

## Pictures

The One's picture records (mode 0 raw RGB565, mode 1 runs). Every picture is reached by a
`bitmap` instruction; none lies loose in section 18. Full-screen pictures are 128x160
(the display's size), mode 0. In the measured configurations two of them are the remote's
own (the Help screen, a plain background) and the others the owner's slideshow photos -
ordinary full-screen pictures, stored once per screen that shows them. No configuration
is published for that reason. Afterglow has no way yet to hand such pictures to their
owner on import or to take the owner's pictures into a build.

## Not known yet

The hard keys that send no IR in the measured activity, the meaning of opcode `0x03`'s fields, a few symbol glyphs, and
whether a written image boots.
