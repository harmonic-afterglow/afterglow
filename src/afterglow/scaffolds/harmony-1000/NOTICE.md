# About this tree

Everything under `jar/` and `templates/` was **taken from a real Harmony 1000 configuration**
that Logitech's server built: the remote's UI toolkit (`jar/com/`, Java classes), the
HarmonyDefault theme's pictures and sounds, the RAM initialiser and an empty RF store, and
the toolkit's serialised screens and Context. Three of the theme's pictures (the DVD
player, the PVR and Watch the PVR) and the screen shown while an activity starts come from
a second one. They are Logitech-authored,
**not covered by this project's GPL-3.0 licence**, and they are here for the same reason
`../harmony-one/`'s pictures are: a Harmony 1000 runs its configuration with the toolkit
the configuration carries, and nothing else looks or behaves right on it.

Only the platform was taken. Every device, activity, command, name and setting of the donor's
owner was removed (tools/harmony_1000_scaffold.py checks that none is left), as were the
Help and Remote Assistant screens built from them. No words were kept: each label of the
fixed screens says which message of `backends/harmony_1000/catalogue.py` it shows, and a
build draws the words in the project's language - this project's own wording and
translations.

**The favourites' pictures are ours.** No configuration we hold has favourite channels, so
`jar/image/themes/HarmonyDefault/Images/activities/favourites/` - the heart in the corner of
the screen and the button a favourite sits on - was drawn by this project
(tools/harmony_1000_favourites.py), in the theme's manner so that it sits beside it.

**The fonts are not here.** The remote draws with PrimaSans BT, which its firmware carries;
`metrics.json` holds only the characters' widths at the sizes it draws, measured from the
firmware's font files, so text can be laid out the way the remote shows it.
