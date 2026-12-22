# About this tree

The pictures here were **extracted from real Harmony 880, 885, 880 Pro, 720 and 785
configurations**. They are Logitech-authored artwork, **not covered by this project's
GPL-3.0 licence**, and they are here for the same reason `../harmony-one/`'s are: these
remotes keep no artwork of their own, so a configuration without them shows nothing.

`platform/wiring.json` describes what every configuration of these remotes has in common:
the keys, timers, variables and lists the firmware expects, and the behaviour of the status
bar, the slide show, the clock and the menus. It was written from Logitech's own compiles
and holds what they do, so it is Logitech's as well. The words are this project's, in
`backends/harmony_880/catalogue.py`.

Only artwork and platform behaviour were taken. Nothing that identifies a remote or its
owner - no device names, activities, favourites, pictures of their own, dates or account
data - was read from a donor, and none of it appears here. The extractor takes only the
pictures it knows by checksum, so an owner's own never gets in.

**The fonts are not Logitech's.** Every glyph is drawn at build time from Galmuri
(`fonts/galmuri/`), Copyright (c) 2019-2025 Lee Minseo, under the SIL Open Font License
1.1 (`fonts/galmuri/OFL.txt`); only each font's height and colours were read from the
donors.

## Donors

By the start of the SHA-256 of the configuration:

| What | From |
|---|---|
| backgrounds, bars, frames, arrows, status pictures, slides, wiring | 880 `d9e86b13` |
| the same pictures, as far as they hold them; none differs | 885 `667804b7`, 880 Pro `662a1924` |
| the icons of types | several 880, 885 and 880 Pro configurations; those seen only on a 720 or 785 are recut |

## The icons of types

No configuration names the type a picture stands for. A picture's type is read from the
words beside it, and that match is this project's in every case. The icons fall in five
groups.

**1. Logitech's picture, seen with this meaning.**
Activities: VirtualTelevisionN, VirtualDvd, VirtualGameConsole, VirtualCdMulti,
VirtualRadioSimple, VirtualPvr; in one configuration each VirtualCdJukebox, VirtualVcr and
VirtualTape.
Devices: Television, Receiver, Amplifier, DvdCd, Vcr, Pvr, GameConsole, MediaCenterPC,
DvdCdRadio, Satellite, Light; in one configuration each SetTopBox, Projector,
ClimateControl, Cd, Cassette and DvdRecorder.

Of these, VirtualVcr, VirtualTape, Satellite, Light, Cd, Cassette and DvdRecorder were seen
only on a 720 or 785, whose cells are ten rows taller. The drawing is the same; it is
**recut** for the 880's cell.

**2. Logitech's picture, with a meaning this project gave it.** No configuration held shows
the type with it.

| Picture | Types |
|---|---|
| paused television | VirtualReplayTV, VirtualTiVo |
| VHS tape | VirtualVcrRecorder |
| satellite dish | VirtualSatelliteMusic |
| single disc | VirtualLaserdisc, VirtualMinidisc, Laserdisc, Minidisc |
| earphones | VirtualMusicServer, MusicServer |
| projector | VirtualPresentation |
| television guide | VirtualMediaCenterTv, VirtualMediaCenterPictures |
| television with a box | CableBox |
| stack of discs | CdJukebox |
| cassette | Dat |
| radio dial | RadioTuner, CdRadioCassette |
| television | Monitor, TvHdd |
| disc recorder | DvdrVcr |
| receiver | DvdVcrReceiver, AudioVideoSwitch |
| game console | DvdCdGame |

**3. Made by this project out of Logitech's pictures.** These are compositions of ours and
not Logitech's.

| Type | From |
|---|---|
| VirtualMediaCenterVideos | television guide and clapperboard |
| VirtualMediaCenterMusic | television guide and headphones |
| TvVcr | television and VHS tape |
| TvDvd, TvDvdVcr | television and DVD |
| DvdVcr | DVD and VHS tape |
| HomeAppliance | thermostat with the numbers taken off its display |

**4. From another remote.** Computer and Laptop are the Harmony 800's pictures
(`../harmony-800/images/icons/devices/`), scaled, toned like the 880's own and cut at the
foot of the cell by this project.

**5. No picture.** VirtualTeletext was seen without one beside activities that have one.
VirtualGeneric has none by inference: lights, turntable and media player activities stand
without one in such configurations.

An import reads a type only from the first group.

## Replacing them

Everything in here is a PNG. See `README.md`.
