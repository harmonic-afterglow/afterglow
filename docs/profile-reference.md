# Remote profile reference

A remote is a folder, `src/afterglow/library/remotes/<id>/`. Delete the folder and the remote
is gone. Nothing about a remote belongs anywhere else in the code. The folder holds:

| File | What it is |
|---|---|
| `profile.json` | who the remote is, what it can do, and what the interface offers for it |
| `art.json` | where each key is in the remote's drawing (optional) |
| `art.svg` | the drawing, cut from Logitech's guide; see `NOTICE.md` (optional) |

A profile is checked when it loads (`remotes._check_interface`). A profile that does not say
what its remote has is refused. It never inherits the Harmony 900's answer.

## `profile.json`

| Key | Meaning |
|---|---|
| `id` | the folder's name, `harmony-650` |
| `model` | what the remote is called; shared by all its skins: `Harmony 600 / 650 / 665` |
| `identity` | `arch`, `skin`, `other_skins`, `flash`, `board`, `software_type`: what a configuration's `<INTENDEDVERSION>` must say. Leave out a field the remote does not state. `other_boards`: other board revisions of the same remote. `any_revision_opens`: `true` where a file that names a board or flash chip nobody has seen is still this remote's; it opens, and a write to a remote with one asks first as always. `safe_mode_software_type`: the software type the remote reports in its Safe Mode. |
| `payload` | the container format, `pk` or `blob` (`payloads/`) |
| `backend` | the backend that builds and imports it (`backends/<name>/`) |
| `status` | `read-only`, `experimental` or `verified`. This is a safety gate, not a label. **Anyone** can write an experimental remote from the Flash tab. See AGENTS.md §2b and `docs/first-write.md`. |
| `tried` | `emulator`, on an experimental remote whose builds have run in an emulator and on no real remote: the interface then says so before a write. `nowhere` when no emulator has either. Left out once a real remote has run one |
| `write_off` | a sentence that says why the remote is not written, for one that is built for and exported. No way of writing reaches it: Flash is off, and Flash a Configuration File refuses it with or without Force, as does the first-write tool. Left out when it can be written |
| `not_answering` | how to reach the remote when it does not answer after a write that finished, such as the keys of its safe mode; shown before an experimental write and after a restart nothing saw. Optional |
| `default` | `true` on the one remote a project that names none is for: the Harmony 900, whose projects came before remotes were named. Not a status: several remotes can be verified. |
| `capabilities` | what the remote has: `hard_keys`, `touchscreen`, `keyboard`, `ir_learning`, `rf_blaster`, `first_time_setup`, `device_models` (its configuration keeps each device's maker and model, so an import does not offer to look them up in the IR database) |
| `infrared` | what the backend can send natively. `identify_to_learn`: `true` where libconcord has to know which remote it is before it learns a key from another one, as it learns in another way there (the 1000), or where such a remote may be plugged in instead (the 900 and 1100); Afterglow then identifies the remote first |
| `usb` | how the remote appears on USB, where a platform has to know. `windows_keep_awake`: the USB ids (`["0400:C359"]`) of a HID remote that Windows suspends and that does not answer again until it is plugged in again; Afterglow then offers to switch that suspend off for the one device (Settings > Remote connection). Leave it out unless that was seen on the remote. A remote with no profile yet has the same key in `models.json`. `"safe_mode_reads": false`: in Safe Mode the remote takes a configuration, and what libconcord reads from it there is wrong; Afterglow then takes no backup in that mode, and calls a finished write written but not checked. `"clock_after_restart": true`: the remote starts with the time its configuration was built, so Afterglow sets its clock again after the restart. `"restart_after_write": false`: the remote takes a new configuration without the restart Afterglow otherwise asks for after a write. |
| `looks` | `{skin: scaffold}`: a model with a look of its own, such as `{"71": "harmony-600"}`, the 600's grey pictures and light levels. A theme's changed pictures win over the look's |
| `limits` | what a configuration may hold, for the backend's `limits` (count rows): `devices`, `commands_per_device`, `delay_ms`, `activities`, and `pictures`, whose `safe` is what is known to work. Optional; only a backend that reads it uses it |
| `space` | how much of the remote a configuration may take, for the space bar and the refusals (`space.py`): `measures`, each with an `id`, a `true` limit (past it nothing is built or written) and a `safe` one (past it the app asks first; 97% of the true one if left out). `estimated`, `basis` (`emulator`), `unit` and `reason` (why nothing past the true limit can be written) word it |
| `write_stopped` | what to do after a write that stopped, where the usual advice (leave it plugged in, flash again) would be wrong: `finishing`, stopped at the last step, and `sending`, stopped before it. `{again}` in a text becomes where the configuration to put back is. Optional |
| `vocabulary` | device types, activity types, hard keys, their aliases, layout and labels |
| `properties` | the `<Property>` entries a device or activity can carry (the 900 / 1100) |
| `preferences` | the remote's own settings files, offered on Remote Settings |

### Skins: one profile, several models

Some remotes were sold under several names. The 650's profile covers the Harmony 600 (skins
71 and 73), the 650 (72) and the 665 (75). A project records the model it is for in
`settings.skin`. The skin is what the status bar shows (`remotes.model_name`). It is a
separate entry in the remote chooser, and it is kept through a move to another remote when
the target has it. A model can also look different. The profile's `looks` names the
scaffold whose `look.json` gives it its own pictures and light levels:
`scaffolds/harmony-600/look.json` for the 600's skins 71 and 73.

### `interface`: what the editors offer

| Key | Type | Meaning |
|---|---|---|
| `tabs` | list | which of `devices`, `activities`, `settings` and `flash` are shown. `devices` and `flash` are required. |
| `device_pages` | list | the device editor's pages: `search`, `identity`, `commands`, `screen`, `sound`, `picture`, `inputs`, `timing`, `advanced`. `sound` and `picture` arrange the pages the Sound and Picture keys show on a device's own page (the 688 family, the 550, the 555 and the 880 Pro); they need `activity_layouts`, and a skin in `skins_without_layouts` has neither. |
| `activity_pages` | list | the activity editor's pages: `identity`, `roles`, `favourites`, `screen_buttons`, `hard_buttons`, `startup`, `power`, `advanced`. A move to another remote keeps screen buttons and favourites only where the target lists them (`migrate.py`). |
| `settings` | list | the Remote Settings rows: `output_file`, `owner`, `language`, `rf_blasters`, `theme`, `background`, `slideshow`, `assistant`, `welcome`, `preferences` |
| `pictures` | object | the owner's own pictures, for the `background` and `slideshow` rows: `{"background": {"size": [w, h]}, "slideshow": {"size": [w, h], "most": n}}`. A picture chosen is cropped and brought to `size`; `most` is how many there may be (1). |
| `timing` | list | the Timing page's fields, by the project key each one sets |
| `timing_defaults` | object | what the builder uses for a Timing field a device leaves unset, where it is not the page's usual default; the 650 and 700: `{"press_interkey": 100}`, the gate every send already waits |
| `languages` | list | `[label, LocaleId]` pairs the remote can be set to |
| `type_icons` | object or `false` | `{"folder", "fallback"}` gives the remote's own device and activity icons (the One, the 800). `false` means the remote draws none (the 650, the 700). Left out, the icons are the 900's (`icons/`). |
| `favourite_logos` | bool | whether a favourite can have a logo. The 650 and 700 have none. |
| `favourite_logo_size` | [w, h] | the size Logitech made a favourite's logo, measured from its own configurations: the 900's are 89x55 and fill the button edge to edge, the One's and 800's fill their 73x42 box, so a picture is made to fill it. A logo that size starts with no breathing room, any other picture with 10 %, and the favourite's dialog changes it. Without it a logo is made for a 90x54 cell the same way. |
| `favourites_button` | string | the label of the button an activity's screen opens its favourites with |
| `favourites_button_place` | string | where that button stands among the activity's own: `first` (the default) or `last` (the 785 and 720) |
| `favourites` | object | how the remote shows favourites, all optional: `lead`, the label of a button its build puts first on their screen; `grid`, [columns, rows] of a page of them where it is not the activity screen's `screen_grid`; `seen`, the most favourites one activity has in the real Logitech files we hold (0: none has any); `logitech`, the most favourite channels Logitech's software allowed (its product catalogue's MaxFavoriteChannels). Neither count is a limit: past them the editor says, under the sheet, that the remote was not tested with so many; `limit`, the most the remote's format holds on an activity (a measured fact: Add stops there, and more from an import is said, never cut); `scrolls`, true where the remote shows them as a list it scrolls one place at a time - drawn as one column of rows with no pages, `grid`'s rows said once as "about N in view"; `notes`, a line under the sheet per skin, keyed by the skin number as a string (`{"50": "On this model ..."}`), for a profile that covers models that differ |
| `keys_off_device_page` | bool | whether a device's page, until it is arranged, leaves out the commands its hard keys send, as Logitech's 900 pages do (2,984 of 3,063 hard-keyed commands in 16 of its configurations). Only the 900 sets it; left out, every labelled command is on the page. |
| `screen_icons` | bool | whether a screen button can have an icon. Only the 900 and 1100 draw them. |
| `screen_groups` | bool | whether the build writes an activity's buttons in groups (the 1100's tabs, `screen_groups`), as the 900 and 1100 builder does. Left out, a move to the remote makes the groups one list, each button once, and names a button the 1100 drew by its place (a digit, Play) after its command. |
| `start_order` | string | how an activity's devices switch on: `list` (the default), in the order of its Power page, or `first`, where only the first of them is sure to be first and the others follow the power-off order, from that device on and round (the 1000, whose firmware keeps a queue for each device and goes round them by number). The Power page says which. |
| `activity_layouts` | bool | whether an activity has Sound and Picture layouts (the 550, 555 and 688). The Activities tab lists them under each activity, each edited in its own window. |
| `skins_without_layouts` | list | skin numbers of this profile whose remote has no Sound and Picture keys, so no layouts |
| `screen_grid` | object | `{"device": [columns, rows], "activity": [...]}`: the screen's grid of buttons, so the editor previews pages as the remote lays them out |
| `activity_buttons` | list | `[label, value]` for each key that starts an activity (Watch TV, Watch a Movie, Listen to Music). An activity stores the value in `activity_button`. |
| `activity_screens` | object | the screens of an activity on the 1100 and the 1000; see below |

A key starting with `_` (`_comment`) is a note for the reader and is ignored.

#### `activity_screens`

| Key | Meaning |
|---|---|
| `tabs` | one per screen: `group` (its key in an activity's `screen_groups`), `flag` (the activity property that shows it), `corner` (which corner of the display opens it), `layout` (rows of places, `null` for a gap), `fill` ({place: other names of the command it sends by default}), `labels` and `draws` (what a place shows of its own), `channels` (true for the favourites' screen), `side_bars` (false for a screen without them) |
| `tabs[].required`, `required_note` | the remote needs this screen, and the words the editor says so with |
| `tabs[].unset` | `"left out"`: a place that sends nothing is not drawn at all, so the editor says that instead of "dimmed" |
| `start_property` | the activity property naming the screen it opens on |
| `start_prefers` | the groups to open a new activity on, the first shown winning |
| `start_by_type` | {group: [activity types]} that open on that group instead |
| `side_bars` | the places down the sides, by name; `side_bar_draws` is what they show |
| `side_bar_fill` | rules for what a side place sends by default: `{"types"?, "groups"?, "places": {place: [command names]}}`. The first rule that fits the activity and names the place decides it; an empty list leaves it empty. |
| `corners` | {corner: its name in the editor} |

## `art.json`

Coordinates are the guide page's points, the same as `art.svg`'s.

| Key | Meaning |
|---|---|
| `svg` | the drawing's file name, `art.svg` |
| `view` | `[x, y, width, height]`: the part of the drawing shown: the whole case, or the part with its keys (`cropped`). |
| `keys` | `{key: [x, y, width, height]}`: where each hard key sits, by the profile's key names. Each key is lit in the shape of the outline drawn around it. Keys that share an outline (a rocker, the d-pad) are cut into their parts. |
| `unassignable` | keys the remote keeps for itself (activity keys, Help, the screen's keys), shown dark |
| `cut` | `[top, bottom, widen]`: a band left out of the editors' picture and closed up over, so the keys fit a smaller window. `widen` scales what is above it to meet the case below (the 650's screen). |
| `joins` | `[y, ...]`: where the drawing itself had a band left out and closed up (the 688's screen). The picture fades into the background across each, as it does across `cut`, to show that something is left out there. |
| `cropped` | `["top"]`, `["bottom"]` or both: the ends of the case `view` leaves out (the One's screen, the 800's chin). The picture fades out towards each, over what more of the drawing there is beyond it where it has some. |
| `source` | the recipe `tools/remote_art.py` redraws `art.svg` from: `guide`, `page`, `region`, `drop` (callout colours to leave out), `erase` (rectangles), `recolour`, `screen` (a mock-up screen to empty), and `marks`. Marks are paths printed on the keys, such as the colour keys' colours and labels as letter outlines, so the drawing needs no font. A drawing no guide gave names where it came from and the tool that wrote it. |

Run `python3 tools/remote_art.py --help` for how to redraw one.
