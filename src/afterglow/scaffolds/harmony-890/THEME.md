# A Harmony 890 or 895 theme

What these remotes draw that you can change, as files you can edit. A theme is a folder of
them beside `assets.json`; copy `Example`, give the copy a name, change what you like and
pick it under Remote Settings, Theme. A file a theme leaves out is drawn as the default
draws it, so a theme can hold a single picture. The two remotes draw the same things: the
same folder works in each one's Themes folder.

## Pictures

    images/background.png        128x160  behind the menus and pages
    images/help.png              128x160  behind Help's questions
    images/slide-1.png to 3      128x160  the slide show
    images/status-bar.png        128x24   the bar at the top and the title's row under it
    images/footer.png            128x8    the row at the bottom
    images/arrow-left.png, -right 15x8    beside the page number, when there are more
    images/frame-left.png, -right 64x32   over each cell beside a key; mostly transparent,
                                          with the line under the cell
    images/frame-wide.png        128x32   the same, for a row across the screen
    images/help-yes.png, -no.png 64x32    the answers at the bottom of Help
    images/status/                        the battery, the USB mark, and the marks for sending
                                          infrared and by radio
    images/icons/                         a picture for each type of device and activity

Save a picture as a PNG of the size it has: a build refuses another size, and says which
file it is. The screen has 65,536 colours and no half-transparency: a pixel is drawn when
it is at least half covered. The backgrounds, the bars, the slides, the answers, and the
infrared, radio and USB marks have nothing behind them, so they cannot have transparent
pixels.

An owner's own background picture or slide show, chosen in Remote Settings, is shown
instead of the theme's.

## A theme of a Harmony 880

An 880's theme has the same files and works here. Its three pictures and two kinds of text
for the Remote Assistant are not used, since these remotes have none. It has no
`status/radio-idle.png` and `status/radio-sending.png`, which the default then draws.

## Text

In `assets.json`, under `fonts`, each kind of text has a `look`: its `colour`, its
`shadow` (`null` for none), whether it is `bold`, and for some how wide a `space` is.
A colour is red, green and blue, 0 to 255 each. `title` is a screen's title, `clock` the
time, `label` the names beside the keys, `counter` the page number, `notice` a message in
the middle of the screen, `question` and `answer` Help.

Two plain colours are under `layout`: `cell.icon_line.colour`, the start of the line under
an icon at the right, and `message.notice_colour`, behind the firmware's own notices.

## Typeface

`typeface` names four BDF fonts, gzipped or not: `small` for texts of 8 and 11 pixels,
`large` for 15, `regular` and `bold` for those between. A character yours does not have is
drawn in the default's. Letters taller than 15 pixels are refused.

## What a theme cannot change

Where things stand, how large a cell or a text is, and how many cells a page has: the keys
beside the screen are where they are. Sizes and places in a theme's `assets.json` are not
read. A theme's pictures take the same room in the remote as the default's, near enough;
the bar at the bottom of the window counts them.

Read from Remote knows a theme that is in this computer's Themes folder. On a computer
without it, its background comes back as your own background picture, and names in a
typeface of its own as question marks.
