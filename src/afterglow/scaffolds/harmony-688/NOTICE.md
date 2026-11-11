# About this tree

The two pictures under `images/` were **extracted from real Harmony 688 configurations**.
Logitech's software drew the same pixels into every 688 and 670 configuration measured
(2012, 2016 and 2025). They are Logitech-authored artwork, **not covered by this project's
GPL-3.0 licence**, and they are here because a configuration built from nothing shows them
when the remote is off, as Logitech's own did.

Only those pictures were taken. Nothing that names a device, an activity or the remote's
owner was read from the donor configurations, and none of it appears here.

**The fonts are not Logitech's.** Every glyph is drawn at build time from Galmuri Afterglow
7 688 (`fonts/galmuri/`), a modified version of Galmuri, Copyright (c) 2019-2025 Lee
Minseo, under the SIL Open Font License 1.1 (`fonts/galmuri/OFL.txt`).

## Replacing them

Draw your own `off.png` and `off-more.png` at 84x48 and put them in place of these. The
build reads whatever is there.
