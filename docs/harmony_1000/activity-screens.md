# Harmony 1000 activity screens

Code: `backends/harmony_1000/activity_screens.py`, planned in `activities.py`; what the
editor offers is the profile's `interface.activity_screens` (`library/remotes/harmony-1000/`).
The format of a screen and its actions is in [configuration.md](configuration.md).

What is here comes from two configurations Logitech's server built, one of 2010 and one of
2019, both for skin 49. Where they have the same place they agree about it. What neither
shows is marked **derived**.

A build with every screen below, a background, favourites with pictures, held and repeated
steps and a slideshow of three pictures at six seconds each was run in an emulator on the
1000's own firmware (2026-12-22): each screen opened and drew, and the buttons tried on each
sent what they should. None of it has been on a remote.

## The menu

An activity is one menu, `<label>_Default`, holding a screen for each kind of control.
`Menu.switchScreen(<name>)` changes between them without leaving the menu.

| Field of the menu | Holds |
|---|---|
| `external[7]` | the items on every screen: the title, the top bar's buttons |
| `external[8]` | a Hashtable, screen name to screen (a page container) |
| `external[9]` | the screen names in order; **the menu opens on the first** |
| `external[10]` | the screen it is on |

A screen is named `<template>_<kind>`:

| Kind | Corner | Group in a project | Holds |
|---|---|---|---|
| `Transport` | top left | `Transport` | play and the keys round it |
| `Numpad` | bottom left | `Numbers` | the digits |
| `Favorites` | top right | `Favorites` | favourite channels (derived) |
| `Pushlist` | bottom right | `Misc` | buttons with words, 3x3 a page |

The template is `WatchTvDigital`, `WatchPvr`, `WatchDvd` or `MediaCenter`; `Generic` for any
other type is derived. Each corner has a button for its screen, the one of the screen shown
drawn selected and doing nothing. A corner whose screen the activity does not have is empty.

**Which screen opens.** Watching television opens on the numbers; the PVR, a disc and Media
Center open on Transport. The numbers for radio and teletext are derived.

## Transport

Play, pause, stop, rewind, forward, skip back and forward, record and slow, each a picture at
its own place on a ring. A place with nothing to send is left out, as in both configurations.
Slow is the group's `FrameAdvance` place.

## Numbers

Ten digits. Beside the 0 are two more places in the theme's pictures that neither
configuration uses: a star or "Clear", and a hash or "Enter". Both places are derived. A
command called `*` or `#` gets the signed picture, any other the plain one with its words.

## The places down the sides

Four at the right and four at the left, on every screen but the favourites'.

- **Right**: Menu, Guide, Info and Exit; for a disc Menu, TopMenu, Exit and Eject. One that
  sends nothing stays, its word dimmed, as in both configurations. What each sends by
  default is a reading of its word: several are assigned nothing there.
- **Left**: empty unless the activity sets one. Logitech's hold the television's own keys, and
  a cable box's A, B and C as pictures. The arrows and "Live TV" its 2019 file draws there do
  nothing in it, so a build draws none.

## Favourite channels (derived)

Neither configuration has a favourite, so **no part of this screen has been seen in a
Logitech file**:

- the layout, two columns of four with a picture beside the name, follows a photo of a
  remote. That photo does not show in what order a page fills: a build goes row by row;
- the heart in the corner and the button's picture are this project's own drawings;
- the picture is 36x32, the size Logitech's support page gives for a favourite's icon.

**What a favourite sends** has better evidence. In both configurations each device that
can change channel has its ten digits twice in `SsIr.bin`, and no screen, key or state sends
the second ten. They differ from the first in two ways: no part that repeats while held, and
a lead-in silence of 500 ms (1000 ms for one television) where the first have 50. That is
the pause between a channel's digits, inside the sequence. A build writes such a second ten
for a device that takes channel numbers (`numeric`, "Takes channel numbers" on its Power &
inputs page; `press_interkey` is the silence), and for any digit a favourite dials. A favourite
is `send` after `send` with no delay between. The number is padded to the device's fixed length,
and its prefix and finishing key are sent, as for the other remotes; an activity's own confirm
key goes before the device's.

The confirm key, where a device has one, is sent the same way, once and after the same
silence. That is derived: no second copy of a confirm key was found.

**How many.** Logitech's support page says 24 is the most its software allowed. It is a rule
of that software. The remote's own limit is not known, so the editor says when an activity
passes 24 and does not stop.

## While it starts

Choosing an activity shows `<label>_ActivityStarting` first: "Starting Activity", the name
and the theme's moving picture. The start then runs, and its end is an
`Infrared.flush` carrying the Remote Assistant's choice of screen, so the screen changes when
the codes have gone out. This is the 2019 configuration's way; the 2010 one opened the
activity's screen at once.

## The owner's own pictures

| Picture | Setting | Where it goes | Basis |
|---|---|---|---|
| background, 320x240 | `background_picture` | `external[6]` of every menu that has the theme's | the 2019 configuration has its owner's there |
| slideshow, 320x240, up to eight | `slideshow_pictures` | `SlideShow_Docked<n>` and `SlideShow_Settings<n>`, a menu a picture | the theme's own three are chained so; more than three, and one or two, are derived |
| a favourite's picture, 36x32 | the favourite's `logo` | the button's `m_IconImage` | derived, above |

A picture is stored as `image/<name> (<width>x<height>).png`, the name being the start of its
SHA-256. Each slide's menu changes to the next after a wait, the last to the first. The wait
is a number in each of those menus (`TimedAction$TimingDelay`), three seconds in both
configurations; `slideshow_seconds` sets another, for the theme's pictures too. Every picture
counts towards what the remote draws at start and stores
([generating.md](generating.md)).

## Read back

An import reads all four screens. A place is known by the picture it is drawn on, a button
on a page by its position. A place that does nothing is left out. The screen the menu opens
on comes back as the activity's `ActivityStartPage`. An imported activity keeps just the
places it had (`properties_complete`): none is filled by default.
A second set of ten digits is recognised by its silence: the device takes channel numbers
(`numeric`), and the silence is its `press_interkey`.
