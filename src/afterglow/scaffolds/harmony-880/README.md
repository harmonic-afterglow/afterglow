# harmony-880 scaffold

Everything a Harmony 880, 885 or 880 Pro draws, as PNG files you can edit, and how the
platform every configuration has is wired. `assets.json` lists the pictures and is the only
place names, sizes, colours and places are declared. The screen is 128x160.

    images/background.png          128x160  behind the menus and pages
    images/note.png, help.png      128x160  behind the Remote Assistant's notes and Help
    images/slide-1..3.png          128x160  the slide show
    images/status-bar.png, status/          the bar at the top and what stands in it
    images/footer.png, arrow-*.png          the page number at the bottom
    images/frame-*.png                      the line under a cell, left, right and across
    images/note-*.png, help-*.png           the answers Yes and No
    images/icons/                           a picture for each type of device and activity
    fonts/galmuri/                          the typeface every font is drawn from
    platform/wiring.json                    keys, timers, variables and lists

`../harmony-885/` and `../harmony-880-pro/` name this folder (`shares`): the three remotes
draw the same pictures. `../harmony-785/` takes those it has none of its own for from here
(`rest_from`).

A picture the manifest does not name is not loaded; one it names but that is missing is an
error rather than a silent omission.

## A look

`layout` in `assets.json` holds the places and colours of everything drawn - the bar, the
cells beside the keys, the rows, the notes and questions - beside the `pictures` and `fonts`
they belong to. The generator has none of its own, so another look is another manifest.

A person's own look is a theme (`THEME.md`, which is copied into the Themes folder with the
files `theme_files` names): it changes the pictures, typefaces and colours, never the places.

## Editing a picture

Replace the PNG, keeping its size. Colour is RGB565 and transparency is one bit. An icon is
only its drawing: the line under it comes from the frame, and the build stands it at the
right of its cell, or at the left of a row in one column.

## The wiring

`platform/wiring.json` is written to be read. An instruction is a short phrase - `screen
home`, `start tick-main`, `set assistant 1` - or, where it has no name, its operation and
operand in hexadecimal (`07:FFF7`). `backends/harmony_880/wiring.py` turns them into the
remote's own, and says what each phrase is.

## Regenerating

From configurations of your own:

    python3 tools/harmony_880_extract_assets.py src/afterglow/scaffolds/harmony-880 \
        yours.EZHex [...]

Only the pictures known by their checksum are taken. It overwrites what is there, so copy
anything of yours out first.
