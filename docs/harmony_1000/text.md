# Text on a Harmony 1000

A label (`menu.menuitem.model.FontRenderImp`) carries its whole text (`m_wholeText`), its
lines (`m_Text`), each line's x and baseline y (`m_textLineX/Y`) and font, a box inside the
item (`m_TextOffsets`), colours and a shadow. **The remote draws the stored lines at their
stored places and lays nothing out**: `MenuItem.updateFontRenderer` returns at once for a
label with stored lines, and the toolkit's own layout (`awt.FontRender.wrap`) runs only for
text set while running (the clock, fields). So whoever writes a configuration lays every label
out.

The font is PrimaSans BT, in the firmware (`photon/font_repository/tt2001m_.ttf`, bold
`tt2003m_.ttf`); a configuration only names it. Its widths are what `metrics.json` holds:
the font's `hdmx` device widths at 9-24 px.

## The rules (`text.py`)

Read off the 1,178 labels of a configuration Logitech's server wrote; they give the same
lines at the same heights for 1,124 of them. The rest are the Remote Assistant prompts, whose
first line is in another font, and a few words cut a letter differently.

- Break at spaces and where a lower-case letter meets an upper-case one or a letter meets a
  digit (`InputHdmi1` -> `Input` `Hdmi` `1`); put pieces back on a line while it is no wider
  than the box less 2 px, joined as they were (a space, or nothing: `ModeUp`). A word too
  wide for a line is cut to fit with `..` (`Teletex..`). A line break in the text (`\n`, or
  the stored `\\n`) always breaks.
- A line is the font size high; a box holds `height // size` lines.
- Across: centred, `x = box.x + (box.width - width) // 2`.
- Down, centred: first baseline `box.y + (box.height - lines * size) // 2 + size`.
- Down, at the top (titles): first baseline `box.y + size`. The scaffold marks such labels
  with `m_textAlignY = 0`, which the remote ignores for stored text.
- An icon tile (90x90, box 68x73 at 11,0): the last line on the box's bottom edge, lines
  stacked upwards, **stored last line first** (`["Console", "Game"]`, y `[73, 61]`); two
  lines at most, under the picture.

Logitech's server measured some lines 1-4 px wider than `hdmx`; x positions are 0-4 px off
for about 40 % of labels, which is not visible.
