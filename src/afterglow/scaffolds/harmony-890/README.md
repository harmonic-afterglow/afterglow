# harmony-890 scaffold

What a Harmony 890 or 895 draws differently from an 880, as PNG files you can edit, and how
its platform is wired. `assets.json` lists every picture and font it uses; those that are not
here are `../harmony-880/`'s, which it names (`rest_from`).

    images/status/signal-sending.png   16x10  the mark while infrared is sent
    images/status/radio-sending.png    16x10  the mark while the radio is used
    platform/wiring.json               keys, timers, variables, lists, and what the remote
                                       starts with
    THEME.md                           for whoever makes a theme, copied into the Themes folder

To change a picture that comes from the 880's folder for this remote alone, put a PNG of the
same size here under the same name. `../harmony-895/` names this folder (`shares`): the two
remotes differ only in the 895's colour keys.

Everything else - what `layout` holds, how a picture and the wiring are written - is as
`../harmony-880/README.md` says. There is no Remote Assistant on these remotes, so its
pictures and fonts are not listed. The container is another one: `docs/harmony_880/arch10.md`.

## Regenerating

From configurations of your own:

    python3 tools/harmony_880_extract_assets.py src/afterglow/scaffolds/harmony-890 \
        yours.EZHex [...]

Only the two marks are taken, by their checksum.
