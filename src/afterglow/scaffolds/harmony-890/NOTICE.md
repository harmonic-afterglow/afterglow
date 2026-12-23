# About this tree

The pictures in `images/` were **extracted from real Harmony 890 and 895 configurations**.
They are Logitech-authored artwork, **not covered by this project's GPL-3.0 licence**, and
they are here for the same reason `../harmony-one/`'s are: these remotes keep no artwork of
their own, so a configuration without them shows nothing.

Every other picture, the icons of types and the fonts are `../harmony-880/`'s, and
`assets.json` takes them from there (`rest_from`). These remotes' configurations hold the
backgrounds, bars, frames, slides and marks byte for byte; some hold the icons in another
encoding of the same drawing. That tree's `NOTICE.md` says where they come from, which types
got a picture from this project, and what licence the fonts have.

`platform/wiring.json` is the 880's, changed where these remotes' configurations differ: what
the remote starts with, the radio's events, timers and program, the two marks, and no Remote
Assistant. It holds what Logitech's compiles do, so it is Logitech's as well. What a build
does was compared with the 890 and 895 configurations below.

Only artwork and platform behaviour were taken. Nothing that identifies a remote, its owner
or a wireless extender - no device names, activities, favourites, pictures of their own,
dates, account numbers or network data - was read from a donor, and none of it appears here.
The extractor takes only the pictures it knows by checksum, so an owner's own never gets in.

## Donors

By the start of the SHA-256 of the configuration:

| What | From |
|---|---|
| the two marks | 890 `fb8b9303`; the same in 890 `93c9733e`, 895 `e4eb5cc3` and `717756ab` |
| places, wiring and starting values | the four configurations above |

## Replacing them

Everything in here is a PNG. See `README.md`.
