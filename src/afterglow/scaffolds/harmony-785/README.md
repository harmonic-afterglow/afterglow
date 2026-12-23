# harmony-785 scaffold

What a Harmony 785 or 720 draws differently from an 880, as PNG files you can edit, and how its
platform is wired. `assets.json` lists every picture and font it uses; those that are not
here are `../harmony-880/`'s, which it names (`rest_from`). The screen is 128x160, as the
880's is, with three rows of keys beside it instead of four, so a cell is 64x42.

    images/frame-*.png             the line under a cell, left, right and across
    images/slide-1..3.png          128x160  the slide show
    platform/wiring.json           keys, timers, variables and lists
    THEME.md                       for whoever makes a theme, copied into the Themes folder

To change a picture that comes from the 880's folder for this remote alone, put a PNG of the
same size here under the same name. `../harmony-720/` names this
folder (`shares`): the two remotes differ only in the 785's colour keys.

Everything else - what `layout` holds, how a
picture and the wiring are written - is as `../harmony-880/README.md` says.

## Regenerating

From configurations of your own:

    python3 tools/harmony_880_extract_assets.py src/afterglow/scaffolds/harmony-785 \
        yours.EZHex [...]

Only the frames and slides are taken, by their checksum.
