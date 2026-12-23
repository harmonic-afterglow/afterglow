# About this tree

The pictures in `images/` were **extracted from real Harmony 785 and 720 configurations**.
They are Logitech-authored artwork, **not covered by this project's GPL-3.0 licence**, and
they are here for the same reason `../harmony-one/`'s are: these remotes keep no artwork of
their own, so a configuration without them shows nothing.

Every other picture, the icons of types and the fonts are `../harmony-880/`'s, which these
remotes' configurations hold byte for byte or, for the icons, in a taller cell; `assets.json`
takes them from there (`rest_from`). That tree's `NOTICE.md` says where they come from,
which types got a picture from this project, and what licence the fonts have.

`platform/wiring.json` is the 880's, written for this keypad: each key by its place here,
without the Media and Glow keys and the fourth row of keys, which a 785 does not have, and
with the light that Logitech's own compiles for these remotes switch besides the 880's
(`1F:E930`, `1F:E932`). It holds what Logitech's compiles do, so it is Logitech's as well.
What a build does was compared with every 785 and 720 configuration held.

Only artwork and platform behaviour were taken. Nothing that identifies a remote or its
owner - no device names, activities, favourites, pictures of their own, dates or account
data - was read from a donor, and none of it appears here. The extractor takes only the
pictures it knows by checksum, so an owner's own never gets in.

## Donors

By the start of the SHA-256 of the configuration:

| What | From |
|---|---|
| frames, slides | 785 `3852a6ab` and `8e88e64d`; the same in 720 `034006df` and `e8777d28` |
| sizes, places and wiring | the 785 and 720 configurations above, 785 `041f6597` and `01883be8` |

## Replacing them

Everything in here is a PNG. See `README.md`.
