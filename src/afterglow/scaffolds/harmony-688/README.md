# harmony-688 scaffold

What a Harmony 688 build draws, as files you can edit:

    images/off.png        84x48  the Off screen
    images/off-more.png   84x48  the screen the More key turns the Off screen to
    fonts/galmuri/GalmuriAfterglow7-688.bdf.gz   the typeface every label is drawn from

A picture is black on white: a dark, opaque pixel is drawn, anything else is not. Keep it
84 pixels wide and a whole number of eight-pixel rows tall.

Both fonts in a configuration are drawn from the one face: font 1 as it is, and font 0,
the bold, by drawing each glyph again one column to the right, as the remote's own bold is.
See `fonts/README.md` for how the face was fitted to the remote's eight rows.

`tools/harmony_688_extract_pictures.py` writes the pictures again from a real
configuration.
