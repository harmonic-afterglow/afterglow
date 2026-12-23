# harmony-688 scaffold

What a Harmony 688, 676 or 670 build draws, as files you can edit. `assets.json` names
them; a theme is this folder copied and changed (Documents/Afterglow/Themes/harmony-688,
where the app puts an `Example` to start from).

    images/harmony.png    84x32  the Harmony logo, at the top of the Off screen
    fonts/galmuri/GalmuriAfterglow7-688.bdf.gz   the typeface every word is drawn from

The logo can be any PNG, as for the SST-768. A build turns it grey (transparent counts as
white), shrinks it to fit 84x32 if it is bigger, dithers it to black and white and centres
it; a picture drawn black on white at 84x32 comes through pixel for pixel. The Off screen's
words go under it, and the screen its More key turns to is words alone: both are drawn
from the typeface, in the project's language.

The typeface is a BDF font, at most eight rows: seven above the baseline and one below.
To use another, put it in the folder and name it as `typeface`'s `regular` in
`assets.json`. A theme can leave out any file - its manifest naming only the logo, say -
and the scaffold's is used. A letter
it lacks, or draws outside the eight rows, is drawn from Galmuri Afterglow 7 688, so a face
of capitals alone still draws every translation.

Both fonts in a configuration are drawn from the one face: font 1 as it is, and font 0,
the bold, with each stroke a column wider; a letter whose gaps that would close is made
wider instead, as in the remote's own bold.
See `fonts/README.md` for how the face was fitted to the remote's eight rows.

`tools/harmony_688_extract_pictures.py` writes the logo again from a real configuration.
