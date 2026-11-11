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

## Other types

Types 1, 2, 5-10 are drawn by the same routines with other placements: 6 and 9 split the
width at columns 41 and 43, and 10 and 8 alternate items between halves. They are not
written down here yet.
