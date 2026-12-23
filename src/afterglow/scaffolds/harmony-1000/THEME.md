# A Harmony 1000 theme

What a Harmony 1000 draws that you can change, as files you can edit. A theme is a folder
of them beside `assets.json`; copy `Example`, give the copy a name, change what you like and
pick it under Remote Settings, Theme. A file a theme leaves out is drawn as the default
draws it, so a theme can hold a single picture - in the folders it has in `Example`.

## Pictures

In `jar/image/themes/HarmonyDefault/Images/`:

    DefaultBackground (320x240).png    behind every screen
    DefaultSlideShow1 to 3             the slide show. The default's are GIFs; save your
                                       own as a PNG of the same name: `DefaultSlideShow1
                                       (320x240).png`
    activities/icontile_*              the tile behind an activity's or a device's name
    activities/Virtual*, devices/      the pictures on the tiles
    activities/global/                 the black arcs at the top and bottom, the Help
                                       button, the corners (home, settings, numbers,
                                       commands, play), and the plates at the edges
    activities/transport/, numpad/     the play and number screens
    activities/pushlist/, favourites/  the buttons of the command and favourite screens
    help/, messaging/                  behind Help and notices, and their buttons
    harmony_settings/, remote_settings/, slider_*   the settings screens
    battery/, ir/, rf/, usb/           the marks in the top bar

and `jar/launch.png`, 320x240, the picture while the remote starts, which cannot have
transparent pixels. The firmware draws it 6 pixels to the right and 10 down on white, with
a green bar moving over it 30 to 40 pixels from the bottom: a white edge hides the shift.

Save a picture as a PNG of the size it has: a build refuses another size, and says which
file it is. The remote scales nothing. Colours and half-transparent pixels are kept as
they are. `_default` is a button at rest, `_depressed` one under a finger, `_disabled` one
that does nothing, `_selected` the corner of the screen shown. `Rec`, `Slow` and the
letters on the number keys are in the pictures.

An owner's own background picture or slide show, chosen in Remote Settings, is shown
instead of the theme's.

## Text

In `assets.json`, under `text`, each kind of text says where it is (`about`) and has its
`colour`, its `shadow` (`null` for none), its `size` in pixels, 9 to 24, and whether it is
`bold`. A colour is red, green and blue, 0 to 255 each. A larger size leaves room for fewer
letters: a name that no longer fits is cut with "..".

## What a theme cannot change

The typeface, PrimaSans BT, which is in the remote's firmware; where things stand and what
is on each screen; and the sounds. The picture the pause button is touched through
(`pause_mask`) is not a picture anyone sees, and is left as it is.

The remote unpacks every picture into its storage, and the bar at the bottom of the window
counts a theme's as they are saved: a photograph takes far more than a drawing.
