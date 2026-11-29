# Harmony 880/885 `TPTP` configuration (work in progress)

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
The softkeys are bound by key codes `0x85`..`0x88`, `0xac`..`0xae` and `0xb0`; which
code is which softkey is not known yet, and is to be settled on a remote, not guessed.

Without touch zones the One's reader cannot tie a label to its command (it does so
through the menu rows' zones), so device menus, command names and the Activities menu
need the softkey map above.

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
Which code is which key is not known yet. The names the One's reader gives these
commands come from the One's scan-code table (`harmony_one/keys.py`) and do not apply.

## Activities

The One's activity records read as they are: enter, leave and refresh hooks; the enter
hook writes the section-0 state variables (`<device>_Power_2`, `<device>_Input_n`,
`CurrentActivityState`). The Activities menu's labels are reached once opcode `0x03` is
read; which label belongs to which activity record follows from the softkey map.

## Other sections

- Section 3: `df ad`, a seven-byte stamp, `bf ef 00 00 00`, as on the One.
- Section 13: the One's timer table (15 timers in both).
- Section 9 opens with a one-atom list calling object 10 in both.
- Sections 1, 2 and 16: identical in both configurations.
- Section 18 runs to the checksum and holds pictures and drawing data - on the 885 also
  the pictures of its slideshow, which is why no donor configuration is published.

## Not known yet

The softkey and hard-key code maps, the meaning of opcode `0x03`'s fields, a few symbol
glyphs, and whether a written image boots.
