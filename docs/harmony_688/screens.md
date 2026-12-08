# How the firmware draws a screen

Read from the 688's firmware 3.0: the screen drawer at `0x010C36`, the line drawer at
`0x011F2A`, and the string drawer at `0x016C08`. The display is six pages of eight rows,
84 columns each, a byte a column, the least significant bit the top row.

## A line of text

A line is drawn on one page between a left and a right column, in one font. Its glyphs are
drawn one blank column apart, and its width is theirs and the gaps between them. A line is
placed one of three ways, by bits 4-5 of the drawer's mode:

| Bits | Placement |
| --- | --- |
| `10` | From the left column; one column further in when selected |
| `20` | Against the right column |
| `30` | Centred: it starts at right − (width + right − left) / 2, rounded down |

A line too wide to place is drawn from the left. A selected line is drawn inverted.

The mode's low nibble draws half a line: 1 each glyph column shifted four rows down, so
only its top half lands on this page; 2 shifted four rows up, its bottom half. A
two-page item drawn as 1 then 2 sits four rows lower than a one-page line would. Either
half, selected, is inverted across its whole page.

## Fonts

Screen byte 5 gives the fonts of the screen's text lines: its high nibble the top lines',
its low nibble the bottom lines'. Byte 6's low nibble is the font of the items after them.

## Type 3: a picture

The first item's bitmap, from the top-left corner.

## Type 4: a list

Across the whole width, every line centred:

1. Each text line on a page of its own from the top: the top lines, then the bottom
   lines. If they take an odd number of pages, the next one is left blank.
2. The items after them, two pages each, as halves 1 and 2, down to the last page. The
   list scrolls an item at a time, and pages past the last item are left blank.

## Type 10: a list from the left

Logitech's 659 lists its favourite channels this way (`0x010C76` for the text lines,
`0x01155C` for the items); Afterglow lists an activity's favorites so on every remote with
a Media key.

1. Each text line on a page of its own from the top, from the left edge (mode `10`).
2. If the text lines take an odd number of pages, the first item is a line on the next
   page, from the left, selected inverted across the page.
3. Every other item two pages, as halves 1 and 2, from the left. After an odd start their
   mode has bit 7 set, so a selected one is inverted only from the row above its letters
   to the row below them (`F8` on the upper page, `0F` on the lower); else across both
   pages. Pages past the last item are left blank.

A selected line starts a column in. A page holds 3 less half the text lines, rounded down,
and the screen keys (`0x011D36`) pick by row: the item is the key's row (0-2) less half the
text lines, rounded down, the left and right key of a row picking the same one. With one
heading line, the top keys pick the item under it. `75` n selects the item whose value
(field bit 4) is n and scrolls its page in; `76` n the item n.

## Other types

Types 1, 2 and 8 draw their text lines as type 10 does; types 0, 5 and 7 have none. Their
items, and those of types 5-9 not written above, are not written down here yet.
