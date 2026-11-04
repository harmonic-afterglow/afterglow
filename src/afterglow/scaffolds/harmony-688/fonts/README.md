# Fonts

The Harmony 688 draws its own text from fonts carried in the config. Each glyph is one
byte per column, so a font is at most eight pixels tall. There is no Harmony 688 build
yet; this folder holds the face that build will draw from.

## Galmuri Afterglow 7 688

`galmuri/GalmuriAfterglow7-688.bdf.gz` is Galmuri Afterglow 7, the One's small face, fitted
to the 688's eight rows: Galmuri 7's capital height above the baseline and one row below
it. Galmuri 7's capitals are seven pixels, the same as Logitech's own 688 font, so its
letters fit as they are.

What doesn't fit is an accent over a letter, a hook under one, or a raised character such
as a superscript. Those are redrawn in `tools/galmuri/galmuri7-688.txt`:

- the gap under the accent is closed;
- if that isn't enough, the letter is made a row shorter, as Galmuri 7 already does for
  an accented capital;
- a hook is moved up, and a superscript is moved down.

Each redrawn letter was drafted by `tools/galmuri_afterglow.py --draft-688` and is checked
there by eye. The build reads only that file, and it refuses any letter a translation may
use that is still outside the eight rows. It covers Latin with its accents, Greek and
Cyrillic. Kana, Hangul and Han already fit as Galmuri draws them.

Under the SIL Open Font License (`galmuri/OFL.txt`), with Galmuri's copyright, as a
modified version under a name of its own.
