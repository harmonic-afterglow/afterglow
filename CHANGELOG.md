# Changelog

All notable changes to Afterglow will be documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- **New, experimental: the Harmony 1000.** Afterglow builds a whole configuration for it
  from a project, on Logitech's own platform, and reads one back into a project.
  - Tried on remotes so far: one build of 27 November, written with concordance from the
    command line, and one of 24 December, made from a 900's devices and written from the
    Flash tab on Windows. Its owner reports that the devices work.
  - A device moved from a 900 or another remote keeps the commands whose protocol came with
    it.
  - Activities, devices and their pages, Off in the order chosen on the Devices tab, the
    Help flow and the Remote Assistant, in English or Portuguese. A command the 1000 cannot
    send is left out by name. Of the devices an activity switches on, the first can be
    chosen; the 1000 starts the others in Off's order, and the Power page says so.
  - An activity has Logitech's screens: play, pause and the rest on one, the digits on
    another, a page of buttons, and commands down both sides, all arranged on the
    activity's Screen buttons page. "Starting Activity" shows while the devices switch on.
  - Favourite channels, with logos. No Logitech file we have for the 1000 holds one, so
    their screen follows a photo of a remote. It has been seen in an emulator that runs the
    1000's own firmware, not on a remote.
  - Pictures of your own behind the screens and in the slideshow, and how long each
    picture shows, on Remote Settings.
  - A held key repeats its command as Logitech's configurations do, a command an activity
    or Off sends goes out once, and a step of a sequence can hold a command for a time.
  - A configuration, Logitech's or Afterglow's, reads back as a project: its devices,
    inputs, waits, each activity's own keys, screens, favourites and steps, the devices it
    leaves as they are, Off's, and the owner's pictures. The bare file copied off the
    remote can be imported too.
  - A project with more than the 1000 can count is refused with each place named. The space
    bar shows how full its memory and storage would be; those sizes are estimates, the
    larger of them from an emulator.
  - A configuration the remote could not start on is refused before anything is sent. After
    a write that stops, Afterglow says what to do for where it stopped; that was learnt in
    an emulator.
  - A key can be learned from another remote. The 1000 needs its own way of asking, worked
    out from its firmware and tried in an emulator whose infrared receiver is a stand-in:
    no real 1000 has learned a key with it yet.
  - Themes: every picture the screens are made of, the picture while the remote starts, and
    the colour, shadow, size and weight of each kind of text. A picture of the wrong size
    is refused by name. The typeface is the remote's own and stays. Seen in emulators only.
    On Remote Settings, "Background picture" and "Slideshow" say when they are the theme's.
  - Not there yet: RF devices and the remote's built-in tutorial.
- **New, experimental: the Harmony 688, 676, 670, 659 and 620.** Afterglow reads
  their configurations, and builds and writes new ones in the layout Logitech's software
  wrote: each device's and activity's page, key map and Help, the Activities and Devices
  lists, and Help asking whether each device is on and on the right input.
  - The keys beside the screen hold an activity's screen buttons; on the 688, 676 and
    659 the Media key lists its favourites, as the 659's own software listed its
    favourite channels. The editor shows one column of three names per page.
    On the 670 and 620 favourites follow the screen buttons.
  - A device's page is arranged on its Screen page: which commands it lists, in what
    order, under what text. A configuration reads back with its pages as they were.
  - Sound and Picture layouts for each activity, each edited in a window of its own.
  - A device's own Sound and Picture pages are arranged in its editor, as its Screen page
    is: which buttons each shows, in what order, under what text, and whether the device
    has the page. One nobody arranged says it is the default and shows what the remote
    will. A configuration reads back with their buttons as they were.
  - An activity can send one command as it is left (a player's Stop), however it is
    left, as Logitech's own 620 and 659 configurations did.
  - Remote settings: how long the backlight stays on, which keys light it, and a welcome
    that shows Logitech's help until it is hidden.
  - Themes: the picture on the Off screen and the typeface, as on the One.
  - Every word the remote shows is translatable, in English and Bulgarian; a device's
    name can be in Cyrillic or Greek too.
    A configuration read back keeps its language, and one in a language Afterglow has
    no words for says so.
  - A configuration, Logitech's or Afterglow's, reads back as a project.
  - Each remote has its own keypad and its own drawing in the keys view; the 620 is
    drawn as the 670, whose case it shares.
  - Learn from remote: a key is learned from the device's own remote through the
    Harmony, as on the One. Tried on a 688; the 676, 670, 659 and 620 not yet.
- **Harmony 880, 885 and 880 Pro (experimental).** Configurations are read, edited, built
  and written. What Afterglow builds has run only in an emulator with the remotes' firmware;
  **none has been written to a real remote yet**, so keep the backup it takes first.
  - Devices with every command, their power, inputs and delays, and the order the remote
    lists them in. A command nothing in the file names keeps a number.
  - Activities with their devices, inputs, keys, screen buttons and macros, in the order
    of the Activities menu. The Remote Assistant's notes are read past.
  - Favourite channels, with their logos; on the 880 Pro, Sound and Picture layouts,
    a device's own arranged in its editor.
  - Device and activity types, where the picture in the remote's menus tells one.
  - The remote's settings: backlight timeout, wake when picked up, 12 or 24 hours, the
    Remote Assistant, one or two columns in the menus, and whether they have pictures.
  - Your own background and slide show pictures. Remote Settings shows them, and lets you
    choose others.
  - Every word the remotes show can be translated; there is English so far. Names can be in
    Cyrillic or Greek too, and read back as they were.
  - Themes: every picture on the screens, the typeface, and the colours of the text. A
    picture of the wrong size is refused by name. A picture you chose yourself on Remote
    Settings is shown instead of the theme's. "Background picture" and
    "Slideshow" there say which they are.
  - The keys view draws all three remotes, from Danny Bloemendaal's harmony-explorations.
  - Every file is held against the remote's own rules before it is written, and one that
    breaks them is refused.
  - A write that stops, or a remote that no longer answers, is met with how to reach its
    safe mode. In that mode Afterglow can write to the remote, but cannot save or check
    what is on it.
- **Harmony 785 (experimental).** Read, edited, built and written as the 880 is. What
  Afterglow builds has run only in an emulator with the 785's own firmware; **none has been
  written to a real remote**, so keep the backup it takes first.
  - Pages of six buttons, one beside each of the screen's keys.
  - The two arrow keys and the four colour keys. Which key is which was worked out from
    configurations, and nobody has pressed them all on a remote yet.
  - Favourite channels open from the last button of the activity's own, since there is no
    Media key.
  - Devices, activities, the remote's settings, your own background and slide show, the
    check before a write and the way back to safe mode, as on the 880.
  - Themes and translations, as on the 880. An 880's theme works here without its three
    frames, which are another size.
  - The keys view draws the remote, from Danny Bloemendaal's harmony-explorations.
- **Harmony 720 (experimental).** The 785 without its colour keys: its pages, favourites,
  settings, themes, checks and safe mode are the 785's. What Afterglow builds has run only
  in an emulator with the 720's own firmware; **none has been written to a real remote**,
  so keep the backup it takes first.
  - A 785's project can be changed to a 720's. It is told which colour keys did something.
- **Harmony 890 (experimental, without its wireless extender, and not written yet).** Read,
  edited and built as the 880 is. **Nothing built for it has run anywhere**, on a remote or
  in an emulator, so Flash is off for it: a build can be exported and looked at, and is not
  written, from the Flash tab or as a file.
  - Devices, activities, pages, keys, favourites, the remote's settings, your own background
    and slide show, themes and translations, as on the 880. These remotes have no Remote
    Assistant.
  - Devices behind the wireless extender open with their names, keys and pages. Afterglow
    cannot send their commands yet: opening the file, the device's editor and a build all
    say so, and a project with nothing else to send is not built. Give such a device
    infrared codes, from the library or learned, and the remote sends them itself.
  - The keys view shows the 880's drawing, whose keys are the same.
- **Harmony 895 (experimental, without its wireless extender, and not written yet).** The 890
  with the 885's four colour keys: everything above is so for it too.
- **Harmony 550 and 555: a device's own Sound and Picture pages can be arranged.** The
  device editor has a Sound and a Picture section: which buttons the page shows, in what
  order, under what text, and whether the device has the page. They were read and built
  back before, with no way to change them.
- **Afterglow's window can be translated.** Its menus, pages, dialogs, tooltips, problem
  texts and build notes are in one template, and a translation is one `.po` file made with
  Poedit or any text editor; `src/afterglow/locale/README.md` says how. No translation comes
  with this version. Put one of your own in `Documents/Afterglow/Translations` and Settings
  gets Window Language..., which is apart from the remote's language on Remote Settings.
  Project files are the same in every language, and the log and problem reports stay English.
- **The project is kept before every write.** Flash puts the project on disk as it is on
  screen, saved or not, before the remote is written. If Afterglow then stops without
  closing, its next start offers the changes that were not saved. Your own file is never
  written over, and the last few copies are under File > Show Earlier Versions.

### Fixed

- **macOS: Afterglow could close by itself just after writing to a remote.** It happened
  when the remote restarted while its USB connection was being closed. Remotes that connect
  as a 900, 1000 or 1100 does were not affected. Found from a crash report; the fix has not
  been tried on a Mac with a remote yet.
- **Harmony 688, 676, 670, 659 and 620: bold letters keep their gaps.** An N was drawn
  so full that "No Menu" read "Mo Menu"; M, W, K, m and w were filled in too. They are now
  a little wider, as in Logitech's own configurations. Configurations built before still
  open as they did.
- **Harmony 688, 676, 670, 659 and 620: a long device name no longer stops a build.** A
  Help question that needed a fifth line for it was refused; the end of it now runs past
  the edge of the screen.
- **The space bar counts a change on Remote Settings at once.** Another theme, background,
  slideshow or language was measured only after the project was saved.
- **Harmony 900 and 1100: connecting no longer stands at 100%.** "Identifying the remote -
  100%" stayed up while the remote sent its whole configuration to be measured, which can
  take minutes. That part now has its own line and percentage.
- **A device's Screen page keeps its buttons through more renames.** A command renamed and
  named back lost its button if the page was looked at in between, and a command renamed
  to a removed one's name took over the removed one's button.
- **Learning on the One, 600, 650, 665, 700 and 5xx: a key not pressed in time says so.**
  It said "Learning stopped part-way" and asked to unplug the remote, though nothing was
  wrong with it. It now says nothing was received, and a Learn press listens ten seconds, as on the 900,
  instead of five.
- **Harmony One, 600, 650, 665 and 700: an activity's screen buttons stay screen buttons
  when a configuration is read back.** A page with an icon and no name on the One, or a
  digit, came back as favourites. Named stations are still favourites, and a One's
  favourites that run a macro stay with the others.
- **Moving a project to a Harmony 1100 keeps its favourites.** They were removed with "has
  no favourites", though the 1100 has a screen for them.
- **Harmony 900 and 1100: an activity's Advanced page no longer shows old rows over the
  new ones.** The rows it had before the activity's type was filled in stayed on top while
  the window was open.
- **Harmony 1100: a recording with no carrier frequency is reported** instead of being
  built at a guessed 38 kHz.
- **Checking a source in Device Sources no longer freezes the window.**
- **Writing a configuration to a different remote says which remote is attached** ("skin 49
  is a Harmony 1000"), not only how the numbers differ.
- **Harmony 600: a theme's own pictures are used.** The 600's grey pictures were drawn
  over them. Pictures the theme leaves as they were stay grey.
- **Add Device adds the model picked last, or none.** After one model was picked, picking
  another the database has no codes for, typing a new search or changing the source left
  Next on, and the first model was added. A model that says no waits of its own also got
  those of the one picked before it.
- **Changing the source looks up what you already typed.** With one online catalogue
  chosen after a manufacturer was typed, the models stayed hidden until something was
  typed again.
- **Another model no longer throws away what you did without asking.** In Add Device and
  Change model, picking another model silently replaced codes you had learned, typed,
  copied or read from a file, and your other changes. Afterglow now names them and asks,
  and keeps them unless you say otherwise. A name you typed stays either way.
- **Change model: picking a model without codes gives up the one picked before it.** Save
  still changed the device to that first model. The device now goes back to what it was
  when the editor opened, and the page says which model it is being changed to.
- **"Learn its commands" is offered only for the model picked now.** It stayed after
  another model was picked, and still learned the one without codes.
- **Two commands on one key are warned of as soon as the Commands page opens, for every
  key a command is on.** Only a command's first key was looked at, and only after a
  change. The warning said the last command in the list wins; no configuration can be
  built with such a key, and it and the picture of the remote now say so.
- **Change model no longer saves protocol definitions nothing uses.** One copied in with
  a command from another device stayed when another model took that command's place. A
  definition a command still needs is kept.
- **Harmony 600, 650, 665 and 700: a translation put in the locale folder is offered in
  Remote Settings**, as on the One. It could be built in, but not chosen.

## [0.3.0] - 2026-12-22

### Added

- **Afterglow says when a newer release is out.** Once a day, a few seconds after it
  starts, it asks github.com for the newest Afterglow release and, when that is newer,
  shows "Afterglow 0.4.0 is available" in the status bar: click it to open the
  release page or to skip that version. Nothing is downloaded or installed, and
  nothing about you or your remote is sent. Help > Check for Updates... asks at once
  and turns the daily check off.

- **A bar at the bottom of the window shows how much of the remote a project takes.**
  - It measures the configuration as it would be built now, in the background a moment
    after each change, and greys while it catches up. It shows how full the remote is
    against the size known to be safe for that remote: "0.69 of 1.72 MB", amber from
    90%, and full and red past it, with "Over by 25 KB".
  - Harmony 900 and 1100: it measures the memory the remote needs to load the
    configuration, which runs out before the space does, and also the size of the file
    and of the pictures. The fullest of these is shown, as a percentage.
  - Editing is never blocked. Flash and Export > .ezhex ask first when a configuration is
    over the safe size, and go on only once you tick that you understand. One the remote
    cannot hold is not written or saved, and you are told what is over and by how much.
    The same goes for Settings > Flash a Configuration File.
  - A "Limits" marker appears beside it while something the remote counts is near its
    maximum, such as the commands on one device (amber), or over it (red). Click the
    bar or the marker for each measure and the counts nearest their limits.
  - Remotes whose limits are not known yet show no bar.

- **Opening a project says what it names but no longer has.** A command, input or
  device a project still uses but does not have any more is listed once when the
  project opens - whose it is and where it is used - and nothing is changed.
- **Help > Save a Problem Report.** One file to attach when you report a problem: the
  log, what Afterglow asked the remote's library and what it did, this Afterglow's version
  and the remote last connected - and the project, only if you tick it. Folders and your
  account name are left out, and so are your name as the remote's owner and your RF
  bases' addresses.

### Changed

- **The Flash log colours what matters.** A failure is red, its last line bold; a warning
  is amber; the line that says an operation finished is green; the asks to plug the remote
  in stay bold amber. Everything else stays plain. The colours are Afterglow's own on every
  desktop, made lighter or darker to read on your theme, and follow it when it changes.

- **With no remote plugged in, Afterglow waits for one instead of failing.** Check
  Connection, reading and flashing ask you to plug the remote in (or replug it, if it
  has dropped off after a restart) and connect the moment it appears, the same way a
  remote that does not answer is waited for: up to 3 minutes, with a reminder every
  half minute and Cancel.

- **Harmony One and 800: a device with no Screen page of its own lists its buttons in
  the order of its commands**, as the Harmony 650 already did, in place of name order.
  Logitech's own One pages are not in name order either; the 800 follows the One, whose
  pages it shares. A device with a Screen page is built as before.

- **Screen buttons are arranged on the remote's own pages.** A device's Screen page, an
  activity's Screen buttons and the Sound and Picture layouts now draw every page at once,
  as the remote lays them out, in place of a list beside a one-page preview:
  - drag a button to the exact place it should go, within a page or to another one; drop
    it on an empty place to fill it, or hold Alt (Option on a Mac) to swap two buttons;
  - drag commands from the list beside the pages, one or several at once; the list marks
    the page each command's button is on;
  - the picked button's text and command sit under the pages, with Move and Remove, and
    the keyboard does all of it too;
  - the 5xx and 800 device pages now show what the build puts on the remote;
  - the 1100's four activity screens are each a picture of the screen: click a place to
    change it and drag a side-bar place onto another to swap them; Edit the favourites...
    and Edit the buttons... open their every page as above;
  - Favourites are on the same sheet, every page at once in the remote's own grid, logos
    where the remote shows them: drag one to another page, change its label, number or
    logo in the row under the pages; a number two favourites share is marked on both,
    and where the remote's own build will cut a name - a favourite's on the One, 800,
    650 and 700, a 5xx screen button's - the tile says so before you build; past the
    favourites Logitech's software allowed, or any real file of the remote held, a quiet
    line under the pages says the remote was not tested with so many.

- **Error messages say what happened, whether anything changed, and what to do next** -
  opening a project, building, and talking to the remote - with the technical part under
  Show Details.
- **The Devices and Activities lists highlight the row under the pointer** (issue #45),
  faintly and in the theme's own colour, and keep it while the pointer moves to its Edit
  button.

- **Harmony 900: a device's page no longer repeats what its hard keys send.** Logitech's
  900 pages leave those commands to their keys, and the 900's screen has a fixed amount
  of memory for every button it is given: a household of 15 database devices loses
  about 400 page buttons. A page you arranged on the device's Screen page, or one read
  from a configuration, is kept as it is. The 1100 is unchanged.
- **Harmony 900: a favourite channel is written the way Logitech wrote it.** Where the
  tuning device's number block dials the channel with the same keys, the favourite
  keeps only its name, number and logo and the remote dials it through that block, as
  Logitech's favourites did. Each one used to carry its own list of key presses, about
  40 elements of the screen's fixed memory. Where the number block would press
  something else (an Enter the favourite never sent, leading zeros), nothing changes.
- **The Mac download needs macOS 13 Ventura or later.** It moved to a newer Qt, which
  draws correctly on macOS 26. Macs on macOS 10.13 to 12 use
  `afterglow-macos-x86_64-legacy.dmg`.
- **macOS: the window looks like a current Mac app.** The title bar is dark over a dark
  window, the tabs sit straight over the page without a box under them, a page no
  longer repeats its tab's name as a heading, and the status bar's fields are plain
  text you can still click.
- **The Off button's order is now "Power-off order..." on the Devices tab.** It was
  "Off button" beside Add Activity, which looked like something each activity has. The
  remote's Off switches off every device that is on, whatever the activity; the window
  now says so, and that what an activity switches off when it ends is on its Power page.
- **The keys view fades out where the drawing leaves part of the remote out.** The
  650's and 700's closed-up screen band, and the screens left off the One, 800, 900
  and 5xx drawings, now fade into the background instead of ending in a hard edge. The
  800 is drawn across its whole case, its chin included.

### Fixed

- **Change Remote warns when two commands end up on the same physical key.**
  Both commands stay in the project. Build names the device and the conflicting
  commands so you can choose which one keeps the key.

- **Flash reports when the remote verified a write.** Flash and Flash a File now
  say "written and verified" only when the update included a successful check.

- **Harmony 650 and 700 Help commands keep the right device.** A pause between
  digits of 25.6 seconds or longer could make Help send a command to another
  device. Afterglow now explains why it cannot build that setting.

- **Harmony 800 keypad navigation follows the current activity.** On a device's
  keypad, physical buttons control that device. Devices on either keypad returns
  to the running activity's device list.

- **Harmony 1100 activities keep their number buttons.** The editor and preview
  show the required Numbers tab even if an older project switched it off.
  Changing activity type refreshes the screen and Advanced defaults and keeps
  choices you have already made.

- **Editing inputs keeps more of the original setup.** Cycling inputs retain
  their online settings through edits and renames. Opening the editor also
  preserves imported input delays longer than ten seconds.

- **Opening an older project shows when keys or inputs changed.** The project
  stays unsaved until you choose Save. Help > Show log file lists the changes.

- **Finder shows the version of the macOS build** instead of the version
  recorded when the app was packaged previously.

- **Import and Export keep the expected file name.** Importing a Harmony 900 or
  1100 file built by Afterglow leaves a single `_mod` at the end of the suggested
  name. Export uses the name just typed in Remote Settings, even before saving.

- **The Flash log highlights the first line of a failure in bold red.** The details
  below it stay red in regular type.

- **Harmony One, 800, 600, 650, 665 and 700: a project with more than 16 devices is
  refused.** These remotes tell devices apart by 4 bits, so a 17th device lost its delays
  or never sent at all (found by Danny Bloe in the firmware). Logitech's software
  allowed 15. Such a project still opens; the Limits marker shows the devices over, and
  Flash and Export say to remove devices.

- **Change Remote to a Harmony 900 or 1100: a device with no type is asked about, not
  crashed on.** A project from a remote whose files hold no device types built with a
  raw error, the space bar said only "Not measured", and the device editor showed and
  saved "A/V switch" though nobody chose it. The conversion's review now names the
  devices to give a type, the build and the space bar say which one has none, and the
  editor shows "(not chosen)" until you pick one. The review also says when Sound and
  Picture pages are not shown on the new remote (their commands stay) and when
  favourites change form.

- **Change Remote keeps what it says it keeps, and says what it does not.**
  - A key the new remote calls by another name (Clear and the 5xx's * clear, the 550's
    Page up and down) went dead in every imported activity that used it, while the
    activity's Physical buttons still showed it as Default. It now works there, and the
    page shows Default only on keys the build gives the activity.
  - A Harmony 1100 project moved to the 900 could not be built or measured ("not made on
    board 0.5.0"). The board now follows the model; a wrong one is said plainly.
  - Screen buttons that were an icon alone are no longer blank on remotes that draw
    labels only (600/650/665/700 and 5xx): each shows its command's name.
  - On the Harmony One, a single-command activity button whose only label was an
    unavailable icon now shows the command's display name.
  - A Harmony 900 project's favourite logos are drawn on the One and the 800.
  - A Harmony 1100 activity's tabs of buttons become one list on other remotes: the
    side buttons once, not once a tab, and the number pad and play buttons named.
  - The review says when a 600/650/665/700 device's wait before the next device is not
    used on the new remote.

- **Harmony One, 800, 600, 650, 665, 700 and 5xx: a pause in a sequence holds every device
  after it.** A button's "TV Select, wait 3 seconds, receiver Number1" sent the receiver's
  code at once: the remote holds back only the devices a wait names, and the wait named
  the TV (found by Danny Bloe in the firmware; measured on the 555's own firmware). A
  pause now waits for every device the sequence sends to after it, and an import reads
  those waits back as the one pause. An activity's start keeps Logitech's single wait,
  and a start pause whose device is no longer in the project now waits for the device
  before it instead of being dropped.

- **Harmony 600, 650, 665 and 700: a delay saved on the remote is not lost to old ones.**
  The remote keeps six or eight delays saved with Help held. A slot no device used any
  more was never freed, so once they were taken a newly saved delay was kept nowhere
  (found by Danny Bloe). Each start now clears the unused slots, as Logitech's
  configurations do.

- **Harmony 600, 650, 665 and 700: a long sequence sends all of its steps.** The remote
  holds 40 steps in hand at once and drops the rest, so a button of about 38 commands and
  pauses or more lost its last ones (found by Danny Bloe in the firmware). A sequence
  longer than any of Logitech's is now built in parts of 8, as the Harmony One's are.

- **Harmony 5xx: a device's own Sound and Picture pages keep Logitech's buttons.** An
  import kept only which of the two a device had, and a build filled them with the
  commands whose names looked like sound or picture settings: rows Logitech never had
  appeared, and theirs - one with no button on the device's own page, a label of its
  own - were lost. An import now keeps them, row for row, and a build shows them.

- **Linux: the window icon is drawn at its size on a scaled desktop.** At 125% the
  bundle's Qt asked for a 20-pixel icon and was given 25, scaled down again.

- **Harmony One import: a name Logitech's pages split after a hyphen reads back as one
  word.** "InputMd/Cd-" over "r" came back as "InputMd/Cd- r", with a space the original
  never had; it is now "InputMd/Cd-r", as Logitech's software named it.

- **Saving an activity you did not change no longer marks the project unsaved.** Save in
  the activity editor, or in a Sound or Picture layout, left the title's star and
  "Unsaved changes" even when nothing had changed.

- **Inputs keep their command's own name.** A command picked as an activity's input
  became an input called something made up from it ("InputHdmi1" became "HDMI 1"), as
  did the inputs of a device added from an IR database that lists none, and the One's
  and 800's Help asked with that made-up name. They are now called as the command is.
  Names an earlier version gave are kept as they are.

- **Add Command: a command typed out in full can be added.** OK stayed grey until the
  command was picked from the list or Return was pressed.

- **Harmony 550/555: an activity with a long name keeps its Sound and Picture layouts on
  import.** When the remote's menu had cut an activity's name ("Watch a Movie in t.."),
  reading the configuration lost both its layouts.

- **Harmony One, 600/650/665/700: the device page editor shows the page the remote
  gets.** Until a device's page is arranged, the editor listed every labelled command,
  where the remote leaves off any command a key sends (but Return and Home). It now
  leaves them off too.

- **Harmony One, 600/650/665/700: inputs come back under their own names.** Reading a
  configuration named an input after the command that selects it ("HDMI 1" came back
  as InputHdmi1), and an activity's input steps with it. Every input an activity sets
  now comes back as the remote's Help names it; one no activity sets keeps its
  command's name, the only name the remote holds for it.

- **Harmony 5xx: a device's pause between commands is kept as Logitech keeps it.** Digits
  a Number step or a favourite sends, and an activity's power, input and Help sends, now
  lead with the device's pause, as Logitech's own 5xx files do. Number steps ignored the
  pause, favourites kept it only above 100 ms, and a configuration read from the remote
  lost it on rebuild (a 495 ms gap between a radio favourite's digits came back as 245 ms).

- **Harmony 600/650/665/700: the pause between digits shows what the remote waits.** The
  editor showed 500 ms for a device that names no pause, where the remote waits the
  100 ms every send waits, and saving the device wrote the 500 ms into it. It now shows
  100 ms, and a device that named no pause still names none after a save. A device read
  from the remote with a 100 ms pause now comes back with it, where it came back with
  none.

- **Editing a device no longer opens the online device catalogues.** Every Edit and
  Duplicate Device downloaded their indexes for the Change model section, a wait on
  every edit and an error with no network. They now open when that section is first
  shown, and a catalogue that cannot be reached is said there.

- **Harmony 800: an opaque favourite logo fills its button.** A logo of other
  proportions than the button's box left a strip of the button's own colour down one
  side. It is now filled with the logo's edge colour, as on the Harmony One.

- **Opening an earlier version leaves the backup file as it was.** When an earlier
  version held commands that opening updates, the backup itself was rewritten, so that
  earlier version was lost. It is now opened unsaved, and only Save writes it, over the
  current project.

- **Harmony 5xx: a device added from the catalogue keeps its type.** The 5xx has no
  device types, and a device added there was saved with none, so after changing the
  project to another remote it had no type.

- **A Flipper .ir file with two commands of the same name brings in both.** Only the
  last one was kept, without a word, while the count said both. The later ones are now
  numbered, as copied commands are: "Power (2)".

- **A command copied from another device brings its protocol.** Copy from... took the
  code but not the definition of a protocol only the source device carried (a typed
  or Flipper code, or one from Logitech's database), so the copy stopped building once
  the source device was deleted.

- **"Press after the digits" offers the commands of the activity's control device.**
  Favourites dial on the control device, but the list offered every device's commands,
  and picking one only another device has made the flash fail. A key already chosen
  that the control device lacks is kept and marked.

- **The Favourites editor shows the logos of an imported Harmony 900/1100
  configuration.** Their rows showed the logo's file name and the preview showed only
  labels, because the editor did not look where the import keeps those pictures.

- **Saving a device to the library keeps the key that confirms a channel number.** A
  device whose number keys end with a confirm key (Enter, OK) lost it when saved to the
  library from a project.

- **Harmony 900/1100: a favourite that sends its one command for a set time keeps the
  time on import.** A favourite pressing one command for a time, as a device needing a
  long press has, came back from Read from Remote or Import without the time.

- **Harmony 5xx: waits are rounded to the nearest tenth of a second, and a short one is
  kept.** A 250 ms wait was built as 200 ms and 350 ms as 400 ms, and a wait under 50 ms
  was left out. Waits now round half up, and any wait is at least a tenth of a second.

- **Harmony 600/650/665/700: a wait before the next device longer than 2 seconds is
  reported.** These remotes wait at most 2 seconds there, and a longer wait was built
  as 2 seconds without a word. The Flash log now says so.

- **Saving a device keeps a wait longer than its timing box offers.** An imported
  device whose power-on wait or other delay was longer than the box's maximum - a
  projector's 45-second warm-up - was saved with the maximum instead, even when the
  save was for something else.

- **"First flash only" works for Harmony 900 projects from before remotes were named.**
  Such a project names no remote, and the welcome was built into every flash of it as
  if "Every flash" had been chosen. It is now judged as the 900's.

- **A damaged font is named instead of ending the build with an internal error.** A
  font chosen for a remote's text that was cut short or malformed stopped the build with
  a bare Python error, and one could keep it busy for hours. It is now refused with the
  font's name and what is wrong with it.

- **Harmony 900/1100: a configuration with a very short IR protocol block imports.** A
  protocol block shorter than 32 bytes stopped the whole import with an internal error.
  It is now read without its leader, and one too short to read at all is left out with
  a note, as other unusable blocks already were.

- **A damaged or oversized Harmony 800 file is refused with a reason.** Opening or
  flashing a zip that looks like an 800 configuration could crash with a raw zip error,
  or unpack a hostile file of any size into memory. Each part is now size-checked and a
  damaged one is named.

- **Windows: a shared project can no longer name a picture outside its own folder.** A
  picture named like `D:logo.png` or with backslashes in a shared `.afterglow` file was
  written where that name pointed. Only the bare file name is kept now, and a build
  refuses a picture name that is not one.

- **Linux: the USB link helpers are checked again by root before they run.** The copy
  run with your password sits in a folder your own programs can write to, and it was
  checked only before the password prompt. Root now copies it to a folder of its own,
  checks it there, and runs only that copy.

- **Switching a remote to direct access on Windows 7 no longer leaves a folder behind.**
  Each switch left a small folder holding the driver description in the temporary
  folder; it is now removed once Windows has taken its copy.

- **A Harmony 900 backup made with an older Afterglow imports into a project that
  builds.** Those versions bound the number keys to commands named "Number0" to
  "Number9" on devices whose own are "0" to "9", and the imported project refused to
  build. The number keys now send the device's own digits. A key, button or step that
  sends a device a command it does not have is left out on import - a key then does what
  the activity's keys usually do - and Import Complete lists each one, steps first.

- **The window no longer grows taller the first time Remote Settings is opened.** On a
  remote with settings of its own, such as the Harmony 900, the page needed a little more
  height than the window had, and the window stretched to make room. The window now opens
  a little taller, at the editors' size, so the page fits whole, and in a smaller window
  the page scrolls instead.

- **On a dark theme the drag grips can be seen.** The dots at the left of each row in the
  Devices and Activities lists, and beside rows and side buttons elsewhere, were near-black
  on a dark theme. They are drawn from the theme's own colours now, follow a theme change
  while Afterglow is open, and stand out a little more on the row under the pointer. The
  device editor's error and success messages, dark red and green, also read on dark now.

- **Without libconcord, the Flash, Read and Check Connection buttons stay off after a build.**
  They are off from the start when libconcord is missing, with a note saying why, but any
  build - an Export was enough - switched them back on.

- **A Sony code typed by its IRP name (Sony12, Sony15, Sony20) is sent three times a
  press, as the built-in Sony codes are.** A Sony receiver ignores a single frame; the
  first build sent one, and only an import and rebuild sent three. The build log also no
  longer calls an IRP code the Harmony 900 sends as a recording a bug in Afterglow.

- **Harmony 900: a NEC2 device comes back as NEC2 when its configuration is imported.**
  A device sending NEC2 or NEC2 extended came back as a code with no address or command,
  and building the import again wrote a different program for it. It now keeps its
  protocol and values, and the rebuild is the same as the first build.

- **Harmony 600, 650, 665, 700 and One: a new device page shows what Logitech's pages
  show.** A command a hard key sends is left off the page whatever it is called (Display
  on Info, OK on Select), as it already was when it had the key's own name; Return and
  Home stay on the page. A page read from a configuration is kept as it was.

- **Editors leave no empty space for a picture a remote cannot show.**
  - Harmony 5xx and Xbox 360: the screen-button list has rows as tall as their text, and the
    Command dialog is no taller than its fields.
  - Harmony 600 / 650 / 665 and 700: devices and activities have no empty icon column
    in their lists, favourites have rows as tall as their text, and the Favourite
    dialog is no taller than its fields. The device and activity pages no longer
    mention an icon.
  - On every remote, the Command and Favourite dialogs grow for a macro and shrink back
    for a command, instead of keeping the macro's room empty.

- **A build that is more than the remote can count says what, where and what to do.**
  Too many commands on a device, steps in one macro or activity start, different
  letters in the names, activities, devices or recorded codes now stop the build with
  a message naming the device, activity or button, the limit and how to get under it.
  Some of these used to stop with an error such as "bytes must be in range(0, 256)"
  (long macros, many Korean, Japanese or Chinese names, or over 249 activities on a
  600/650/665/700), and the One's and 800's size errors gave only hexadecimal numbers.
  Nothing is checked while you edit; only when a configuration is built.
- **Harmony 600, 650, 665 and 700: a configuration too large for the remote is refused
  when it is built.** The check allowed twice the room these remotes have; it now stops
  at their 1,769,472 bytes and says how far over the configuration is.
- **Harmony 900 and 1100: an activity whose id is not a number no longer freezes the
  remote.** A project written by a script or by hand could give an activity an id such
  as "act0" or "0"; tapping it locked every key, or it never started. A build now gives
  such an activity a number of its own.
- **Status bar messages are short and leave the project's fields in view.** The first
  start said "Copied the example theme in ..." with every folder, one after another,
  and filled the strip; it now says "Example themes copied". Saves, reopening and
  repairs name the file, not its folder. The details are in the log.
- **macOS 26: buttons, tabs and progress bars are drawn right again.** Progress bars
  were not drawn at all, push buttons were square and tabs were cut off.
- **Harmony One, 600/650/665/700, 800 and 5xx: a press sends as many frames as the
  device needs.** A device from the database that needs a code sent several times per
  press (many receivers and TVs: three) got it once, as the 900 and 1100 already did
  right; some devices ignored a single frame.
- **Harmony 600/650/665/700 import: a device page that shows a key's own command keeps
  it.** A Logitech page with Guide, Menu or Info on it as well as on their keys lost
  those buttons when rebuilt; the page is now kept as it was read.
- **A write whose last step, setting the remote's clock, fails is no longer reported as a
  failed flash.** The configuration was already written and verified; the Flash tab now
  says the clock was not set, so nobody flashes again for nothing.
- **Harmony 5xx import: a letter that cannot be read shows as unread, not a wrong guess.**
  A 510 came back with "jaraoke" and "+ump"; such letters now read as "?" and the import
  says so, as it does for every other unread letter.
- **Harmony One, 600/650/665/700 and 5xx import: a screen button that only sets an input
  comes back.** It was skipped, with no note, because it sends no code of its own.
- **Harmony One and 800: a letter only a favourite or an input name uses no longer stops
  the build.** "this font cannot draw" came for a favourite without a logo, an input Help
  asks about, or (on the One) a device's screen-button label with a letter nothing else
  used.
- **Harmony 600/650/665/700: a save path or a code's source with letters past ASCII no
  longer stops the build.** Every such letter anywhere in the project went into every
  font, and past 255 the build stopped with a raw error; now only drawn names count, and
  too many is refused by name.
- **Harmony One, 600/650/665/700 and 5xx import: a device whose name has "_" keeps its
  commands.** "My_TV" came back as "My TV" with every command name, page and key lost.
- **Harmony 5xx import: commands that could not be read are named.** A device came in
  with commands missing and nothing said; the import notes now name the device and how
  many.
- **Importing a second configuration of the same file name keeps the first one's
  pictures.** They were overwritten in Logos/Imported, so the first project's favourites
  showed the second remote's logos on its next build.
- **Flipper NECext codes with a two-byte command send both bytes.** The second command
  byte was replaced by the first one's complement; 253 codes in Flipper-IRDB use another.
- **Harmony One, 600/650/665/700, 800 and 5xx: a project with too many devices is refused,
  not built wrong.** Past about 50 devices a device's power or input was written into
  another variable, one of the remote's own among them; the build now says so.
- **Harmony 5xx: more than 127 different characters in one font is refused by name.**
  Past 127 the build wrote two-byte character codes, which Logitech's own 5xx images
  never use, and past 255 it stopped with a raw error.
- **Harmony 5xx: a character the remote's font lacks is reported with the text it is in.**
  The build said only which character it could not draw; it now names the label too.
- **Harmony 5xx: a recorded code too varied for the remote is named, not a crash.** A code
  with more than 255 different pulse blocks stopped the build with "bytes must be in
  range(0, 256)"; the device editor now says it cannot be sent, and the build names it.
- **Harmony 5xx: an activity of more than 40 steps runs all of them.** The remote holds
  40 instructions at a time and drops the rest; a longer start or end is now built in
  parts run one after another. Not yet tried on a 5xx.
- **Harmony 650, 700 and 5xx: a two-word screen button keeps its space.** "Movie Night"
  came back from the remote as "MovieNight"; the screen looks the same as before.
- **IR database codes for Zenith and similar protocols are built as the protocol says.**
  A row's device number replaced a value the protocol fixes itself - for Zenith, how
  many bits it sends - so the code was built with the wrong length; a huge number
  stopped the search with a raw error.
- **A download cut off half-way is tried again, not kept.** A device or code list from
  the IR database whose download broke off was saved as it was, and every later search
  failed on it until the cache was emptied; a connection dropped mid-file also showed a
  raw error.
- **A device from the Logitech database comes with the commands it can, if one cannot
  be read.** One command naming a protocol the database lacks, or a broken code, made
  the whole device unavailable.
- **Steps pasted after opening another project go to the right device.** Steps copied
  in one project and pasted in another were put on whichever device had the same
  number there; they now go to the device of the same name, or are not pasted.
- **The window no longer freezes while it waits on the network.** Add blasters read
  the remote's list every second on the window's own thread, and Find model opened the
  IR database there, so a slow remote or connection froze the window; offline, Find
  model now says the database could not be read.
- **Saving keeps a language or remote setting the window does not offer.** One another
  Afterglow or an import wrote was replaced by the first choice in the list.
- **A project that could not be saved is not shown as saved.** After Change Remote or
  opening a shared project, a failed save left the window saying "Saved", and closing
  it lost the moved or opened project without asking.
- **A device edited while a flash finishes stays "not new".** Saving the device's
  editor brought back the flag that makes the remote walk through a newly added device,
  so the next flash showed the walkthrough again.
- **A favourite's new logo is the one sent, whatever its file is called.** A picture
  named like one the project already had - "bbcone.png" from an imported or shared
  project - was left out, and the remote showed the old one.
- **Harmony 900 and 1100: a project moved from a One, 600/650/700 or 5xx builds.** Its
  activities have no type, which stopped the build, and so did a favourite's confirm
  key on another device than the one that dials.
- **Harmony 900: a favourite dialled on another device keeps that device.** Read from
  Remote took any favourite that sends digits as a channel for the activity's control
  device, so a rebuild dialled it there. An activity with no control device now says
  so when a favourite needs one, instead of failing with "KeyError: None".
- **Harmony 900 and 1100: a `"` in a name no longer breaks the file.** A command named
  `Power "On"` made an 1100 configuration the remote could not read. A built 900 or
  1100 file is now checked as the write checks it before it is kept or exported.
- **Harmony 1100: buttons and keys that run several steps are read back.** Read from
  Remote found an 1100's macros only where the 900 keeps them, so a macro button came
  back without its steps and a macro key as a command that does not exist.
- **Inputs set by hand are read back on the 600/650/700 and 5xx.** A device whose inputs
  no command selects - a PC's - lost them on Read from Remote, and with them the
  activities' choice of input.
- **An activity with a long name keeps its screen buttons after Read from Remote.** On
  the One and 5xx, pages whose title the remote cut short ("Watch a Movie in t..") were
  not matched to the activity, so its buttons were lost.
- **An input an activity sets on its way out, or a key or button sets, is read back.**
  On the One, 600/650/700 and 5xx, Read from Remote dropped those input steps, so a
  rebuild no longer switched the input. Three Logitech setups here have one.
- **A device an activity leaves as it is stays that way after Read from Remote.** On the
  One, 900, 1100 and 5xx, a device an activity neither switches on nor off came back as
  one to switch off, so a rebuild turned it off at every change of activity. Logitech's
  own 5xx setups have such devices too.
- **The Flash tab's progress bar says the step and how far it is, on every system.**
  While a remote is read or written, "Writing configuration - 42%" is written above the
  bar on a Mac, whose style never draws a bar's text, so the log looked like the only
  sign of progress. On Windows the text is inside the bar again and the bar spans the
  whole width: the Windows style kept an empty strip beside it, so it looked short.
- **Harmony 1100: held keys send what the code says.** A code that sends once - a
  discrete power key - is no longer repeated while held; a device or protocol that needs
  several frames per press gets them; and a command read from a One, 650 or 700 sends
  its first part once and repeats only its repeat part while held.
- **Harmony 5xx: a held step in an activity repeats for as long as it is held.** A
  command from a protocol was sent once however long the step was held.
- **Harmony 900: a configuration with an Xbox 360 and a Media Center PC builds again.**
  It stopped with "conflicting definitions for protocol block" when both used the same
  RC6 protocol.
- **Harmony 900 and 1100: Flash no longer refuses a project imported from a Harmony One
  after one of its activities is edited.** It stopped with "names device
  'harmony-one-2', which the project does not have" until Afterglow was restarted.
- **A shared project from a Harmony 900 or 1100 opens on another computer again.**
  Opening it stopped with "no IR protocol definitions are installed, so 'sony12' cannot
  be resolved" when that computer had no protocol library.
- **Afterglow no longer crashes now and then while it waits on a download, a build or
  the remote.** Windows already closed could be cleaned up on the thread doing that
  work, which Qt does not allow; it crashed at random, most often on macOS.
- **Harmony 1100: a device with more than 127 commands works again after a build.** An
  amplifier with 130 commands sent none of them, and one with 214 lost some, once a
  project was flashed: a device's recordings past the remote's 255 per table are now
  written on into the next table, as Logitech's configurations do.
- **Harmony One: a favourite's logo of other proportions than its button no longer shows
  a border.** A 75x44 or 150x88 picture used as it is was drawn 72x42, and the button
  showed down one side of it whatever the breathing room. An opaque logo's own edge
  colour now fills the rest, as the favourite's dialog does.
- **Harmony 900: a project with more recorded codes than the remote holds is refused by
  name.** Past 256 recordings, or 64 KB of them - a project moved from a Harmony 1100,
  where every command is one - commands were built with codes that played nothing, or
  the build stopped with "'H' format requires 0 <= number <= 65535". The build now
  stops naming the first command that does not fit.
- **Add Device: a model the Logitech database lists without codes can be learned.**
  Picking one ended at "has no commands" with Next greyed out. The wizard now says the
  model has no codes and offers "Learn its commands", which goes on to learning with
  the make, model and type kept.
- **Harmony Xbox 360: commands on the Clear key stay on Clear.** Opening a project
  moved them to the "* clear" key, so Clear sent nothing.
- **Flash a Configuration File: Force no longer writes a file that is not a
  configuration.** It skipped the is-it-a-configuration check as well as the
  which-remote one, so a firmware or learned-IR file could be written into the
  configuration region. Force now skips only the which-remote check.
- **Every write checks the file against its remote's format first.** The checks a
  build makes - above all the Harmony 5xx's configuration size - did not run when a
  file was written, so an oversized 5xx file from elsewhere could erase flash past
  the configuration region. A file the remote's format refuses is now not written.
- **A remote Afterglow has no profile for, but knows as another model, is asked about
  as another remote.** A Harmony 1000 plugged in for an 1100 build was asked about as
  "probably the same remote under another skin number", so one "Write anyway" wrote
  the 1100 file to it. A European or "i" variant of the same model still is asked as
  before.
- **Harmony 900/1100: an NEC or Samsung value past 8 bits is refused instead of sent
  as another command.** Command 264 went out as command 8 (its low byte, with a
  matching check byte, so the device acted on it), and Add Device listed it as
  supported. It is now refused by name.
- **Command editor: an address or command typed in hexadecimal is sent as typed.**
  The cells show hexadecimal, but what was typed was read as decimal on the Harmony
  One, 600/650/665/700, 800 and 5xx: "20" sent 0x14. It is now stored as the number
  it shows. Opening a project saved with such text converts it once and says so;
  on those remotes a value typed only in digits 0-9 now sends what the cell showed.
- **Harmony 800: start-up sets the Screen Sounds switch, and the choice is kept.**
  Start-up wrote the wrong variable, as the Harmony One's did before its fix, and
  ignored the project's Screen sounds setting. It now writes the switch's own flag,
  and Settings offers Screen sounds On or Off as on the One.
- **A favourite or screen button whose command was removed shows it as missing.**
  Editing one selected the device's first command in its place, so pressing OK -
  even only to change the label - made it send that. It now shows "(missing)
  <name>" and OK asks for a real command first.
- **Installing with pip carries the code the Harmony One, 600/650/665/700, 800 and
  5xx share.** It is listed in the package data, and CI now installs the built wheel
  on its own and imports every remote's code.
- **Importing a Harmony One, 600/650/665/700, 800 or 5xx no longer fails on a command
  it could not read.** A device whose power or input change sent such a command
  stopped the whole import with an error (KeyError). The step is now left out and
  the import notes say so, as activities already did.
- **Opening a project for a remote other than the 900 with an older device in it no
  longer crashes,** and a device whose input is several steps no longer stops the
  build with "cannot use 'list' as a set element".
- **Device editor: after removing a command, each key button still opens for its own
  command.** The buttons below kept their old row, so the key picker opened for the
  wrong command and the key could end up on none.
- **Sequences: Remove takes every step picked,** not only one of them.
- **Button icon picker: OK without choosing keeps the icon there was.** An icon not
  among those shown (an imported one the artwork lacks) was removed.
- **Edit Device: Change model keeps the device's name,** as the page says. It was
  renamed to the new model.
- **Edit Device: Change model to one without Advanced settings drops the old model's,**
  such as a disc count on a player that has no changer.
- **Add Device and Change model keep the model's inter-key delay.** A Logitech
  database device's own pause between commands (800 ms, say) was saved as 500 ms, so
  a slower device missed digits.
- **Projects saved by Afterglow's first releases keep their NEC-extended devices.** A
  device saved with an extended NEC address but marked plain NEC (an Apple TV, for
  one) was read back as plain NEC with no address, and its commands could not be
  built.
- **Device editor: a command keeps its own code through renames and removals.**
  Renaming one onto a name another command had (removed, or renamed away) gave it that
  command's code; a chain of renames moved power and other references one step too
  far; and a learned, typed or Flipper code was lost when its row was renamed, after
  which Save refused the device.
- **Edit Activity: a device newly chosen for an imported or duplicated activity is
  switched on with it.** Such an activity keeps its own power plan, so choosing
  another TV to watch on left that TV in the off list, and starting the activity
  switched it off.
- **Harmony 900/1100: power changes to an imported device reach the remote.** For a
  device read from a configuration, a new power on, off or toggle command or power-on
  delay chosen in the device editor was not built, and a renamed command was still
  sent by its old name from the device's power and input states. A device nobody
  changed still builds exactly as before.
- **One thing at a time on the remote.** Export during a flash turned Flash, Read and
  Check back on part-way through the write; Learn from remote and Flash a
  Configuration File could start beside a running write; opening another project
  while a flash was still building wrote that project's file; and Cancel hid the
  progress window while the work went on. Anything that reaches the remote now waits
  its turn and says "the remote is busy" with what it is doing, and Cancel keeps the
  window up until the work has stopped.
- **Harmony 900/1100: a command naming a recording its configuration lacks is named.**
  Importing says which command it is, and a build leaves it out with a plain reason
  (learn it again), so it can never play another command's recording.
- **A damaged configuration file is never written.** Flash, Flash a Configuration
  File (Force included) and the first-write tool now all refuse a file whose own
  checksum does not hold, instead of sending it to the remote. A file that declares
  no checksum is written as before.

## [0.3.0-beta.8] - 2026-12-08

### Added

- **New, experimental: the Harmony 510, 515, 520, 525, 550, 555 and Harmony for Xbox
  360.** Afterglow reads every 5xx configuration, and builds and writes new ones with
  Logitech's own layout: the Activities menu, the Devices list, Starting and Stopping
  Activity, and Help asking about each device and input.
  - Sound and Picture layouts for each activity on the 550 and 555, each edited in a
    window of its own.
  - A device's own page arranged on its Screen page: which commands, in what order,
    under what text.
  - Themes: the backdrops, the line under the titles and the typeface, from any PNG
    and a BDF font.
  - Learn a key from the original remote, as on the One.
  - Configurations in Russian read in Cyrillic, and a build draws them back the same.
  - Builds have run on the 520, 525, 550 and 555, and a key test on the Xbox 360. The
    remote's own menus are in English for now.
- **Imported devices looked up in the IR database.** A Harmony One, 600 / 650 / 665,
  700 or 800 keeps a device's commands but not its maker or model. After importing one,
  Afterglow offers to find each device's model from the codes it sends; where several
  models send the same codes, a window lists them all, with a search.
  - Once the model is set, a receiver's inputs are named as the model names them
    ("Video 1", "DVD") instead of "Input 1" to "Input 12".
  - **Find model** on a device's menu does the same at any time.
  - Samsung's 36-bit, Flirc, RC6 and Foxtel codes are found too.
- **Every IR protocol IRDB and Flipper-IRDB use.** Commands in a protocol Afterglow had
  no definition for were left out - IRDB's plain "NEC" among them, half its commands.
  Afterglow now sends any protocol from its IRP definition, so 98.9% of IRDB's commands
  come with their device, and Flipper-IRDB's Kaseikyo, RC6, NEC42, RCA and Pioneer
  codes too. The rest say why they cannot be sent.
- **Type a code, or bring in a Flipper .ir file.** A device's Commands page has Add a
  code: any protocol Afterglow knows, with its own numbers, or the commands of a
  Flipper .ir file.
- **Arrange a device's own page on the Harmony 600, 650, 665 and 700**, as on the 900
  and One.
- **Duplicate an activity or a device** from its row menu, opened in its editor to
  change what differs.
- **The order Off switches devices off** can be changed under Off button on the
  Activities tab - a soundbar the TV switches off over HDMI-CEC first.
- **Macro steps:** copy and paste them (Ctrl+C, Ctrl+V), even into another macro, and
  hold a command for a set time ("Held for"), as a long press.
- **A command on two keys:** the key picker's "Keep its other keys".

### Changed

- **Device and activity rows have a pencil to edit and a menu** (Delete, Duplicate,
  Find model), also on right-click. Icons replace "+" and arrows.
- **Types and makers are listed A to Z**, a new activity takes the type its name says,
  and typing a maker lists the exact match first.
- **A device's inputs say what an imported one does** ("Screen: HDMI2", "Source, Down,
  OK") instead of "(kept as imported)".
- **Change remote is in the File menu**, keeps the exact model you pick, and the
  review of a move names keys and settings as the remote shows them.
- **Every remote is listed by its own name, as Logitech lists them**: the European
  models, the One+, the Monster AVL 300 and 305 models, and remotes not supported yet,
  such as the Harmony 620, instead of "Unknown".

### Fixed

- **Harmony One and 800: writing back a configuration read from the remote** stopped
  with "too many values to unpack" when a receiver picks its inputs by type.
- **Sony devices read from a Harmony 900 or 1100 work on every remote.** Building them
  for another remote stopped at the first command. A Sony code the 900 sent once per
  press is now sent three times, so a favourite channel's "." reaches the TV.
- **A favourite channel with a dot, such as "9.1", builds** on every remote.
- **An activity switches a device that had no inputs set up.** A command picked as its
  input was skipped ("has no input 'InputDvd'"); it now becomes the device's input.
- **Help no longer freezes after you answer No**, waiting out a power-on delay of up
  to 20 seconds, and asks about devices and inputs you set by hand ("Ensure the PS4 is
  on."), as Logitech's does.
- **A remote that only listens right after it is plugged in can be read and written**
  (a Monster-branded Harmony 880, the AV-100): Afterglow asks you to replug it, waits
  up to 3 minutes, and can be cancelled.
- **Remotes sold in Europe are recognised**: the European 650, 700, 900, One and 800.
- **Harmony 900, One and 800: a favourite's logo fills its button**, as Logitech's do,
  with a breathing room you choose.
- **Harmony 600, 650, 665 and 700:**
  - devices kept on when switching activities stay on;
  - accents on capitals (Ö, Ü) are kept in the large bold labels;
  - MyHarmony favourites that dial digit by digit are imported;
  - More Activities goes back to the running activity.
- **Harmony One:**
  - screen sounds turned off stay off;
  - every favourite comes back when a configuration is read;
  - a translation longer than the English is no longer cut short.
- **Imported inputs keep their names** from the remote's own Help, instead of "Input 8".
- **Devices from IRDB and Flipper-IRDB** get their type and are named by their model,
  and JVC devices from them send the right codes.
- **Harmony 1100: recorded commands are no longer left out** when a device is added.
- **Learning a key a device already has replaces its code**, and learning that hears
  nothing says so on the 900 and 1100.
- **A step's command is no longer chosen for you** when adding it to a key or a macro.
- **A project whose Off list still named a deleted device builds.**
- **Harmony 900 and 1100: the first build no longer asks for your name.**

## [0.3.0-beta.7.1] - 2026-11-16

### Changed

- **The Harmony One is supported.** Configurations built for it have booted and run on
  testers' remotes since 0.3.0-beta.2.1, with no failure reported, and a One's own
  configuration now reads back with its settings, its look and its text. A write asks
  once, as the 900's does, and no longer saves the remote first: use Read from Remote to
  keep what is on it.

### Added

- **German on the Harmony One and 800**, translated by k3067e3: "Deutsch" in the
  language list, and the remote's own screens, Help and the Tutorial in German.
- **Learn from remote on the Harmony One, 600/650/665/700 and 800.** These remotes learn
  a key by themselves. Afterglow first asked for a learning mode that only the 900, 1000
  and 1100 have, and stopped at the "unknown error" the others answered, so learning was
  hidden on them. It now skips that step. Each key is still taken twice and kept only
  when the two presses agree, now also when one press was held longer. A learned key
  that a protocol Afterglow knows sends is kept as that protocol, so it repeats while
  held; the box after learning says whether it was saved as a protocol or a waveform.
- **A One's, 650's or 700's commands go across to the Harmony 900 and 1100.** These
  remotes keep a command as a recording of its press and of what it repeats while held,
  which the 900 cannot store; each is now sent as the command it is, recognised by
  rendering it back - NEC and its "still held" frame, Sony, RC5 and RC6 with their toggle,
  Samsung, RC-MM and what it sends on release, and codes of their own shape. Every
  command in the configurations testers have shared now goes across, where hundreds per
  remote used to be dropped.
- **Find model**, on the Devices tab: a device with no manufacturer or model - as a
  One's devices come - is matched against Logitech's database by the codes it sends and
  its name, and the model you pick names the device and the commands the configuration
  left unnamed.
- **Reading a Harmony One back keeps more of it:** how long the screen stays lit, the
  12- or 24-hour clock, whether the Remote Assistant is shown, the language, and a
  custom look, which comes back as a theme of its own. The One, 650, 700 and 800 read
  text in any script their fonts draw, Cyrillic included, and say what an import leaves
  out.
- **Long softkey labels wrap onto two lines on the Harmony One**, as Logitech's "Current
  Activity" does; French reads "Activité en cours" again.
- **A press sends at least the frames Logitech's database asks for** on the 900 and
  1100, for devices that need a code repeated before they act.

### Fixed

- **Harmony 900 and 1100: an activity no longer hangs while it starts** when a device
  has no model or a non-numeric id, as a configuration converted from a One had.
- **A letter Afterglow cannot read in an imported configuration reads as "?"** and no
  longer stops the build; the import names what had one, and asks for the configuration
  in an Issue so the letter can be learned.
- **Harmony One: the Devices list and a device's pages show which page you are on**;
  only the number of pages was drawn, as the "Current Activity" softkey ended the page
  before its number.

## [0.3.0-beta.7] - 2026-11-16

### Added

- **New: the Harmony 600, 650, 665 and 700, experimental.** Afterglow reads their
  configurations and builds and writes new ones from a project, with what these remotes do:
  - Logitech's own layout: the Activities menu, the Devices list, each device's and
    activity's pages, Starting and Turning off, Help and Delay Fixing, the Remote
    Assistant's note, and a welcome tour after the first flash (Settings, "Welcome after
    flashing").
  - The activity keys - Watch TV, Watch a Movie, Listen to Music - each set to the activity
    you choose, on the activity's first page or in the remote's picture.
  - Favourite channels by name; these remotes draw no logos.
  - Devices' delays, menu inputs, RC5/RC6 commands, and MyHarmony's backlight time and
    tilt-to-wake.
  - The 600 and 665 are 650s under their own model numbers, the 600 in its own grey look;
    the status bar names the exact model, and Change remote moves a project between them.
  - Every word they show comes from one translatable catalogue, English for now.
- **Menu inputs on every remote.** A device whose inputs are a menu - Source, then Up or
  Down, then OK, as Logitech's database has many televisions - keeps its way in and out
  when it comes from the database or a configuration, and the 900, 1100, One and 800
  send it so.
- **A device's inter-key delay on the One and 800** is the hold of the codes Help sends
  to fix it, as Logitech writes it, and is read from their configurations.
- **A welcome after flashing on the Harmony One and 800**, as Logitech's One shows it:
  the Remote Assistant's welcome, then the Tutorial, once after a write. Settings has a
  "Welcome after flashing" choice - first flash only, every flash or never - and "first"
  is decided before the write from whether the remote held one of Afterglow's
  configurations.
- **How long the screen stays lit, and a 24-hour clock, on the Harmony One and 800**, in
  Settings. The 24-hour clock is the European One's: hours 00 to 23 and no AM/PM step.
- **Each activity lists its own devices first** on the Harmony One and 800, as
  Logitech's compiles do: while it runs, Devices shows the devices it switches on first.
- **Harmony One: Logitech's favourite channels are imported**; those sent through the
  remote's number sender used to be lost.
- **The Harmony 900 can welcome you after a write**: the remote's own first-time setup,
  which tests each device and walks through the rest, runs on the first start after a
  write the app marks as a welcome (`settings["welcome"]`). A 900 or 1100 configuration
  read off a remote is now known as an Afterglow build or not (`afterglow_built`), so the
  app can tell a first write from a later one.

- **Bold text on the Harmony One and 800, where Logitech's own One draws it**: every
  label, title and softkey but the message text. Galmuri has no bold at the One's size,
  so each bold letter - Latin with its accents, Greek, Cyrillic - was drafted and then
  checked and corrected by hand; the 800 uses Galmuri 11 Bold, its designer's own, with
  the letters it lacks drawn the same way. The fonts are Galmuri Afterglow
  (`tools/galmuri/`, built by `tools/galmuri_afterglow.py`), under the OFL.
- **An activity's name wraps onto a second line while it starts** ("Starting ..."), on
  the One and the 800, in every language, before it is cut.
- **Long labels wrap onto a second line in Options** - rows and the date, time and
  sensitivity buttons - on the One and the 800, as buttons already did, before anything
  is cut.
- **The One and the 800 can be translated into any of the European languages written in
  Latin, Greek or Cyrillic**: every face, in every size and weight, now draws their
  letters - Romanian's ș ț, Azerbaijani's ə, Greek capitals with tonos - and the
  punctuation they set: typographic quotes and dashes, the ellipsis, €, №, and the narrow
  no-break space French puts before : ; ! ?
- **French on the Harmony One and 800**, translated by MickBim from the One's own French,
  with French spacing before "?", "!" and ":", which never wraps onto a line of its own.
  A `.po` file with a broken escape is refused rather than read wrongly.
- **Bulgarian on the Harmony One and 800.** A remote's languages are now the translations
  beside it: putting a `locale/<language>.po` there makes the language appear in Remote
  Settings, named in its own language.
- **The log says what libconcord did** in every session with the remote, so a log sent with
  a bug report shows which request a remote turned down instead of "Unknown error". It is
  kept short: the last 200 lines, none per packet, no serial numbers, and the log file
  still stops at two of a megabyte.

### Changed

- **Builds of the Harmony One and 800 are several seconds quicker.** Every build
  encoded each of the scaffold's pictures pixel by pixel, twice; the encoded pictures are
  now kept until their file changes. What is built is byte for byte the same.
- **Saving a device adds no timing fields its remote does not use.**
- **A delay written as text in a project file is read as a number**, or refused by name.
- **The remote's picture in the editors can be used from the keyboard**: arrows move
  between keys, Enter or Space chooses one.
- **Online device catalogues are opened in the background**, with a Cancel, instead of
  freezing the window while their indexes download.

- **Harmony One and 800 button labels wrap as Logitech's do**: before a capital after a
  lower case letter, so "DirectionDown" reads "Direction" over "Down"; three lines on the
  One's buttons.
- **Off's Help with no device to ask about says "Nothing to do"** on the Harmony One and
  800, and an activity's page arrows take the direction pad when its device has no
  arrows of its own. These, the welcome tour, the screen light and the device lists
  follow Danny Bloe's harmony-explorations, which measured them on Logitech's compiles
  and on remotes.

- **Device and activity icons are the project's remote's own.** A Harmony One or 800
  project shows the pictures that remote draws - the 800's glossy set, the One's own -
  in the Devices and Activities lists and in the type menus, instead of the Harmony 900's,
  and a device without a type shows the generic icon those remotes give it. A profile
  names its set in `interface.type_icons`; the 900 and 1100 keep `icons/`.
- A saved or shared project records the Afterglow version that wrote it (`saved_by`), and
  any recordings it had repaired (`repairs`), so a later fix to how a remote plays commands
  can repair the projects an older version left.
- **Linux downloads are AppImages**, for x86_64 and, new, ARM64 (`afterglow-linux-x86_64.AppImage`,
  `afterglow-linux-aarch64.AppImage`): they start without unpacking themselves first, and
  carry a menu entry and an icon for AppImage tools such as Gear Lever to install. They run on the same systems as before.

### Fixed

- **Cancel in the activity editor kept the changes** to its keys, which the next save or
  flash took along. Cancel now leaves the activity as it was.
- **Deleting a device that activities use** left steps, buttons and favourites pointing at
  nothing, and the 900 and 1100 then failed to build with a Python error. Deleting one now
  lists what uses it and removes those uses, and a build refuses a project naming a device
  or command it does not have, with a sentence saying where. A screen button or favourite
  that sends nothing - no command, no channel - is refused by its dialog.
- **Closing the window or opening another project during a read, build or write** threw
  away the window the operation was reporting to. Afterglow now asks you to wait.
- **A save that failed was not said**, and could leave half a file. A save now writes the
  whole project or nothing and says when it could not, and Save As adds `.json`.
- **Afterglow would not open with an unwritable Documents folder**, or when more than one
  remote was verified and none chosen.
- **A configuration whose header names no model was taken for a Harmony 900.** It is
  refused as no known remote.
- **Backups of two projects with the same name, and two logos with the same file name,
  overwrote each other.** They keep apart.
- **An Example theme you had edited was replaced** when Afterglow updated it. Your copy is
  kept beside the new one.
- **The helper scripts Afterglow runs as root are checked against the shipped ones**
  just before running, not only at install.
- **Every note at start-up is shown**, not only the first.
 reaches the remote on Arch and other systems without
  `libcrypt.so.1`.** Its libconcord loads Kerberos through libcurl, which needs that library,
  and the bundle left it to the system; it now carries it, and the build fails if anything
  else libconcord loads is missing from the bundle. When a bundled libconcord does not load,
  Afterglow names the library it lacks instead of saying libconcord was not found.
- **The Harmony 1100's Remote Assistant setting works.** It was written to a preference
  file the remote overwrites on the first start after every write, so the assistant came
  on whatever the setting said. It now goes into the configuration, where the 1100 reads
  it, and is the same Remote Assistant checkbox the One and 800 have. A project saved
  with it Off keeps it off.
- **Harmony 1100 commands an older Afterglow got wrong are repaired.** The 1100 keeps no
  protocols: importing one reads back what the build sent as recordings, and those were
  replayed as they were through every later fix - an MCE keyboard's Win+1 built by
  0.3.0-beta.5 still never released. Opening, importing or receiving a project now turns
  each such recording back into its protocol, from the same device saved with its
  protocols in your library or another project, when it is exactly what an earlier
  release rendered. Your own recordings and Logitech's are left as they are. The project
  is saved repaired, the previous version in Backups.
- **The One's softkeys cut a longer word short**, and its titles had less room than the
  top line leaves them: a softkey's label is centred on its half of the bar and may use
  all of it, as on the 800, and a title has the room up to the status icons.
- **The One's clock and page counters had no Cyrillic or Greek of their own**: Galmuri 7
  has neither. Galmuri Afterglow 7 draws them in its style.
- **The 800's number pad was drawn blocky**, its digits Galmuri's doubled pixel for
  pixel. They are drawn for the pad's size, smooth where Galmuri curves.
- **The 800's Help wrote its questions over the device's picture.** They are under it.
- **The 800's transmitting waves were cut off at the top**: the outermost arc was drawn
  past the picture's edge. The arcs are a little smaller and whole.
- **The 800's key and light test screens were part of every build**, past the last page
  of devices. They are only built when a project asks for them (`"key_test": true` in
  its settings, set by hand).
- **The One's clock and page counters could not draw Greek or Cyrillic**: their small
  face has neither, so a translation failed to build. A character it lacks now comes from
  the regular face, as a theme's own font already did.
- **A Harmony 1000 could not be identified** ("identifying the remote: Unknown error"):
  libconcord asked it for details only Logitech's website ever used, and the 1000 never
  answers one of them. They are no longer asked for, which also makes connecting to any
  900, 1000 or 1100 quicker. A 1000 sold as skin 53 is named a Harmony 1000. A remote's
  reply can no longer be copied past the end of the buffer it is read into.
- **A Harmony 1000 can be written, and says up front that it cannot be read.** Its
  firmware takes a configuration but never hands one back, in Safe Mode too - Logitech's
  own software never read one either. Identify now says so, Read stops before asking
  instead of answering "Model or configuration or operation unsupported", and Write
  goes ahead without the backup it cannot take, saying none was taken. A written 1000
  recovers through its Safe Mode. The concordance command line says the same.
- **Linux could not open a Harmony One or 800** without running as root: direct access
  gave the signed-in user only the 900, 1000 and 1100. It covers every Harmony now.
- **With the Remote Assistant hidden, the screen of a Harmony One or 800 stayed lit** for
  as long as an activity ran, and after Off: starting one stops the timer that darkens it,
  and the Assistant's note was what a key press then woke it from. Hidden, the remote
  wakes the keys itself and the screen goes dark as before.
- **A command whose release ends in a pause was refused** on the One and the 800, both
  reading a configuration and building one - Logitech writes an Apple TV's that way. The
  800's firmware plays the pause like any other, so it is kept.
- **An outdated USB rule is offered as an update**, also to anyone who ticked "Don't ask
  again": when the rule an earlier Afterglow installed differs from the one it ships now,
  Afterglow says so at startup, once for each change.

## [0.3.0-beta.6] - 2026-10-29

### Added

- **Leave a device as it is.** An activity's Power section offers *Leave as it is* beside
  Switch on and Switch off, for a device the activity should not touch. No Logitech
  configuration has one, so this is still to be confirmed on each remote.
- **Copy a command from another device.** A device's Commands has *Copy from another
  device...*: the commands picked come with their codes.
- **Icons on an activity's screen buttons, on the Harmony One and the 800.** The editors
  let a button carry an icon and the remote drew its label alone; the icon now fills the
  button with the label over it, as Logitech's builds draw one, and the preview shows it
  the same way.
- A Harmony One or 800 project can start with the **Remote Assistant** hidden (Remote
  Settings), rather than welcomed again after every write.

### Changed

- **A device's pages wrap round** on the One and the 800: past the last page to the
  first, and back from the first to the last, as Logitech's configurations do. They went
  back to the device list.
- **Learn from remote takes each key twice** and keeps it only when the two presses
  agree; learned codes can differ from press to press.
- Help's Yes and No light their softkey bars on the One and the 800.
- **Writing to a remote Afterglow is unsure of asks instead of refusing.** A board
  revision or flash chip not yet confirmed for that model (two Harmony 900s on board 0.0
  were refused, and work), a configuration that looks made for another remote, and a
  skin number no profile knows each get their own question - *Write anyway* or *Cancel*,
  Cancel the default - before anything is backed up or written. A file that is not a
  configuration, or for no remote Afterglow writes, is still refused.
- **Importing a Harmony One or 800 configuration keeps more of it**: a device's other
  states (Logitech's Screen, TVInput and the like), power off in several steps, commands
  only an activity's key or button sends, and commands that send nothing (Logitech's
  stand-in for a device it does not reach by infrared).

### Fixed

- **A Harmony 1100 activity could stay a blank blue screen**, with red boxes where its
  corner buttons go, when its number pad screen was switched off. The remote falls back
  to the number pad whenever the screen it should open is not there, and Logitech never
  turns it off. The number pad is now always on, also for activities read back from an
  earlier build; a device without number keys gets them dimmed, as on Logitech's.
- **Harmony 1100s on boards 0.0 and 0.2 were "not supported yet"** when read - two
  firmware-7.6 remotes, one of them issue #13. Their configurations read like any other
  1100's; they are recognised now, and written without asking.
- **Favourites that send a command or run a macro came back as channels** when a
  configuration was imported again - a streaming app favourite then tuned to a channel
  named "Netflix" and did nothing. They import as they were built.
- **Keyboard shortcuts such as Win+1 from a Media Center keyboard did nothing on the
  Harmony 1100.** The keyboard needs a "keys released" signal after each key, which the
  1100 did not send; it does now, at the end of every press, as a 900 does.
- **Harmony One: the charging screens never stopped**: on the cradle the battery and
  photos went round for as long as the remote sat there, keeping the backlight lit for
  hours. As every Logitech configuration does, the ring now goes round once and the screen
  goes dark; a key shows it once more, and lifting the remote wakes it.
- **Flipper-IRDB and IRDB devices could not be used**: their commands name a protocol -
  NEC, Samsung, JVC - and no definition of one shipped, so a device such as the OSSC was
  refused with "no IR protocol definitions are installed". The basic protocols ship now
  (NEC and its variants, Samsung, JVC, Sony, RC5, RC6), which the Logitech archive's
  commands map onto too. Flipper's and IRDB's Sony and RC5 commands are read as well, and
  a Flipper raw capture missing the silence after its last mark is given one.
- **Renaming a device's command lost its code**, and Save then did nothing at all - the
  reason, "missing signals", went only to the log. The code follows the rename, and so do
  the power choice, inputs, number keys, the device's page and the activities using it;
  a device that cannot be saved says why.
- **Imported labels read wrong letters**: "problem" as "probgem", "Is" as ".s", and a
  capital I and a lowercase l mixed up. They are told apart by their shape and their
  neighbours now.
- An import could name a device's pages or an activity's control device differently from
  one run to the next when two candidates tied.
- An output file named without `.ezhex` was built, and then could not be written: "no
  such configuration".

## [0.3.0-beta.5] - 2026-10-18

### Added

- **The Harmony 800, as an experimental remote.** Logitech never sold it; Afterglow builds
  its configurations from a prototype's firmware and factory files, and a tester's
  remote runs them: activities and devices send their commands, and it sleeps and wakes
  as it should. Its configuration file is the one Concordance reads and writes, and
  Afterglow reads it back as the project it was built from. Xbox, Media Center and other
  RC5/RC6 devices work as on the One. The battery icon uses the One's levels: the
  prototype's own showed full only above 4.20 V, which a charged battery never reaches.
  The keyboard, the touchpad and IR learning are not supported yet.

### Fixed

- **A remote whose configuration was damaged could not be repaired.** After an
  interrupted or failed write, libconcord reports the configuration as invalid, and
  Afterglow took that for a remote it could not identify - so the remote that most needed
  a new configuration could not be given one. The remote is now identified, and Check
  Connection says the configuration is damaged and how to repair it. Flash to Remote and
  Flash a Configuration File write over it, without first backing up the damaged one;
  Read refuses, as there is nothing sound to read.
- **Afterglow could restart while switching a Windows remote to direct access**, with
  "Unexpected error: KeyError: 'result'" in its log (issue #9): it read the switch's
  answer a moment before the answer was there. It now waits for it, and says plainly if
  none came.
- **A Harmony 1100 build stopped at Xbox 360 and Media Center devices** brought over
  from a Harmony 900, with "a backend-opaque signal has nothing to play back" for every
  command. Importing a 900 kept every RC5 and RC6 command - those with a toggle bit, so
  the device can tell a second press from a held key - in the 900's own code, which only
  a 900 can play. They are now imported as portable protocols like every other command,
  toggle bit included, and projects saved before are converted when they are opened. A
  rebuild for the 900 is unchanged: the same protocol programs, the same codes on air,
  and the same toggle declarations, now written from each protocol itself.
- **The Harmony One refused Xbox, Media Center and other RC5/RC6 devices** ("protocol has
  sender state; Harmony One state selection is not yet mapped"). These devices need a bit
  that changes between presses. The One stores both versions of each such command and sends
  them in turn, which Afterglow now writes as Logitech does - worked out from the Harmony
  800's firmware and matched against every RC5/RC6 command in Logitech-made One
  configurations.
- **Run from source, Afterglow named the wrong version** - 0.2.0 on 0.3.0 - when an
  older editable install was in the environment, and `python afterglow.py --version`
  opened the window instead of answering. The checkout's own version wins now, and every
  command-line flag works however Afterglow is started.
- **The PlayStation 3's Stop now waits as Logitech meant it to** on the Harmony One and
  1100. Logitech's PS3 adapter protocol ends Stop with 6 seconds of nothing, so the
  remote sends nothing else until the console has stopped; a 900 does that, and the One
  build refused the whole configuration over it. Both remotes now end Stop with that
  wait; holding Stop repeats after it.
- **Importing a Harmony One kept only one version of such commands**, so rebuilding it
  sent the same one on every press. Both are kept now, and a Harmony 1100 build of a One's
  devices plays them in turn too.
- **Projects with commands kept in a 900's own code are converted when opened** - also the
  one Afterglow reopens at start - and saved straight away, the previous version kept in
  Backups. Devices from the library are converted as they are added.

## [0.3.0-beta.4] - 2026-10-16

### Added

- **Arrange a device's own page of buttons.** Edit Device has a Screen page: pick which
  commands get a button on the device's page of the remote's screen, drag them into
  order, change what each says, leave a gap, or put one command there twice. Harmony
  900, 1100 and One.
- **See the page as the remote shows it.** Beside a device's and an activity's screen
  buttons, a drawing of the remote's screen - two columns by three rows on the 900 and
  the One, the 1100's own grids - a page at a time, with its arrows. Click a button there
  to pick it in the list.
- **Gaps between an activity's screen buttons**, with Add gap, on the Harmony 900, 1100
  and One. On the One, which Afterglow draws itself, a gap is a place with nothing drawn
  and nothing bound.
- **The Harmony 1100's activity tabs.** An 1100 activity's screen is up to four tabs -
  Transport, Numbers, one of Favourites, Game controller or Discs, and a page of buttons -
  each with side bars down both edges. Screen buttons now shows them as the remote lays
  them out: turn each tab on or off, choose the one it opens on, and put a command or a
  macro on any place. The game controller tab shows the Xbox or PlayStation pad the
  remote draws for the activity's main device.
- **The 1100's fixed buttons fill themselves.** Play, Pause, the number pad, the game pad
  and Next Disc send the activity's main device's own commands unless you choose
  otherwise - by name, or by the names Logitech used for them (Skip forward is
  NextTrack or ChapterNext on many players). Change one, set it to nothing, or put it
  back to the default. They follow the main device when it changes; imported activities
  keep exactly what they had.
- **The 1100's screen editor looks like the screen.** Each corner of the display is a
  tab - "Top left: Transport" and so on - drawn at the remote's own 4:3 shape, scaling
  with the window. The fixed buttons are marked as the remote's own pictures; your side
  buttons can be dragged between places by their handles; the top-right corner is one
  choice of Favourites, Game controller or Discs, as the remote shows only one. A side
  button is drawn as the remote draws it, its label over its icon, and offers only the
  icons a side bar can show.
- **Favourites as the remote shows them.** The Favourites page draws its pages beside the
  list - your logos, or the label where there is none, six a page in each remote's own
  grid. On the Harmony 1100 favourites are one of the activity's screens, so they are
  edited there, in the top-right corner, rather than in a section of their own.

### Fixed

- **A Harmony 900 in Safe Mode could not be reached** (issue #9). It reports itself
  differently there and runs no web server, so it was refused before anything was
  read. It is now recognised as the same remote in Safe Mode: it can be read, and a
  configuration - or a backup - written to it, which is how it is brought back. In Safe
  Mode it asks for its USB link only every few seconds, up to half a minute apart, so
  the first connection waits for it; later ones are immediate. This needs the
  libconcord that comes with this version.
- **A Harmony 1100 sold as skin 64 was refused** with "skin is 64 (expected 63);
  board is 0.4.14 (expected 0.3.0)", and was called "Unknown" throughout. Its firmware
  is the 1100's with only the model number changed, and Logitech's own software wrote
  it configurations, so it is an 1100: skin 64 and board 0.4 are now recognised. A
  remote libconcord has no name for is named by the profile that recognises it.
- **Two favourites with the same name did the same thing.** The remote finds a
  favourite by its number, and a favourite that sends a command or runs a macro used its
  name as that number - so the second of two alike ran the first's. Each now gets a
  number of its own.
- **A Harmony 1100 activity's favourites were never shown** unless it was a PVR
  activity: the remote shows them only on the top-right screen, which other types gave
  to Discs or the game pad. An activity with favourites now shows them there, unless
  that corner was chosen otherwise, and the editor says when they will not show.
- **Importing a configuration put every command on each device's page.** Logitech's
  configurations show a chosen few - an imported Harmony 900 or 1100 now keeps exactly
  the page it had: the same buttons, in the same places, under the same names, with the
  same icons. Projects imported before this have every command on the page; import the
  configuration again to get its own page back.
- **Importing a Harmony 900 configuration lost the layout of its activities' screen
  buttons**: the buttons were read in file order and the empty places between them
  dropped. Every activity page now comes back as it was.
- **A Harmony 1100 activity made in Afterglow had no screen.** The remote shows an
  activity's tabs only when the activity turns them on, and a new one turned none on.
  It now gets the tabs Logitech gives its type, and opens on Transport as Logitech's do -
  an older project too, the next time it is flashed. Imported activities keep their own.
- **The Harmony One drew a command's name on its button** rather than the button's text,
  and put a device's buttons in alphabetical order. It now draws the page as arranged,
  gaps included, and keeps the order when a configuration is imported.

## [0.3.0-beta.3] - 2026-10-15

### Added

- **The last project opens when Afterglow starts.** If it was moved, deleted or
  damaged, Afterglow starts with an empty project and says so in the status bar.
- **Earlier versions of a project are kept.** Each save first keeps the version it
  replaces in `Documents/Afterglow/Backups`, the last twenty for each project.
  **File › Show Earlier Versions** opens one; save to put it back.
- **Keyboard shortcuts** for the File menu: New (Ctrl+N), Open (Ctrl+O), Import
  .ezhex (Ctrl+I), Save (Ctrl+S), Save As (Ctrl+Shift+S), Export .ezhex (Ctrl+E),
  Export Shareable Project (Ctrl+Shift+E) and Exit (Ctrl+Q) - Cmd on a Mac.
- **Downloads for older computers.** `afterglow-windows7-x86.exe` runs on Windows 7
  SP1 and 8, and on 32-bit Windows; `afterglow-macos-x86_64-legacy.dmg` runs on Intel
  Macs with macOS 10.13 High Sierra to 10.15 Catalina. Both use Qt 5.15, the last Qt
  for those systems; Afterglow now runs on PyQt5 as well as PyQt6. Direct access works
  on Windows 7 too: Windows 7 has no generic WinUSB entry to choose, so Afterglow brings
  a small unsigned driver file, and Windows asks once whether to install it.
- **French, Norwegian, Polish and Portuguese** for the Harmony 900's and 1100's own
  screens. Both remotes' firmware has thirteen languages; Afterglow offered nine.

### Changed

- **The macOS downloads really run on macOS 11.** They said 11 but carried libraries
  built for macOS 13, 14 and 15, so on anything older than 15 they could fail to
  start. Every library is now built for 11 and the build checks each file.
- **The Linux download runs on Ubuntu 20.04 and newer.** It was built on Ubuntu 24.04
  and needed the libraries of a 2024 system, so Ubuntu 22.04, Debian 12 and Linux Mint
  21 could not start it. It is built on Ubuntu 20.04 now.
- **Flash to Remote builds the project itself.** There is no Build Config step to
  remember: it builds the project as it is on screen, unsaved changes included, and
  writes it. To keep the built file without writing it, use **File › Export .ezhex**.
  The output file name on Remote Settings is optional now; left empty, the file is
  named after the remote.
- **The Harmony 1100 and One are written like the 900.** Test write is gone: its
  typed phrases and read-back checks failed writes that had worked - a remote changes
  its own settings files after a write - and protected no one. **Flash to Remote** now
  says the remote's support is experimental, saves what is on the remote to the
  `Dumps` folder, and only then writes; if the backup cannot be saved, nothing is
  written. Put a backup back with **Settings › Flash a Configuration File**.

### Fixed

- **Direct access said "Windows' own USB driver was not found on this PC"** on
  Windows 11 and on Windows in other languages. It looked for Windows' generic USB
  driver by its English name; it finds it by its hardware ID now, and if it still
  cannot, it lists what Windows offered.
- **A configuration saved by Logitech's software (`.EZHex`) did not show** when
  importing or flashing a file on Linux and macOS, whose file dialogs match the
  extension's case. Every spelling shows now, and those dialogs always offer All files.
- **Build config failed on Windows with "[Errno 9] Bad file descriptor"** once a build
  had printed enough progress: the Windows application has no console to print to. That
  output is now dropped, and a failed build writes its details to the log file.
- **A Harmony 1100 froze when an activity started** if a device was set to dial numbers
  but had no number buttons, like a Roku. The configuration carried an empty number pad,
  which the remote's own scripts cannot read, so it never loaded; with only some digit
  buttons, dialling a channel needing a missing one failed. A device gets a number pad
  only when it has all ten digit buttons; this affected the Harmony 900 too.
- **Adding some devices from the Logitech database crashed Add Device**, among them a
  Panasonic CT27SF22 TV: a device that steps through its inputs with a wait before the
  step. The step's command is shown and its wait kept.
- **Devices from the Logitech database came in as the wrong kind.** Tape decks were
  added as amplifiers, cable boxes as game consoles, set-top boxes as PVRs and monitors
  as computers, and every amplifier, satellite receiver, projector and AV switch as a
  home appliance. They now take the type Logitech gave them; on a Harmony 900 or 1100
  that decides how the remote treats the device. Devices already in a project keep the
  type they have.
- **Saving did nothing but say "File not found" when Windows Security blocked it.**
  Windows' ransomware protection (Controlled folder access) can stop programs it does
  not know from saving in Documents, where Afterglow keeps its files. Afterglow now
  checks when it starts, says so, and shows how to allow it, with a button that opens
  the Windows Security page.
- **A finished build looked like it had stopped** at "Packing -> ...". The log now says
  when the configuration is built and ready to write.

## [0.3.0-beta.2.1] - 2026-10-14

A fix for beta 2: Test write on the Harmony One stopped after its backup.

### Fixed

- **Test write on the Harmony One stopped after its backup** with "backend 'harmony-one'
  cannot produce a change report", so Write was never offered. It now says which parts of
  the configuration the write changes, and goes on to Write and Verify.

## [0.3.0-beta.2] - 2026-10-14

What beta 1's testers ran into, fixed, and the editors made simpler to follow. Adding a
device or an activity is a couple of steps; editing one lists what people come to change
first and says which values are best left as they are. The remote's own keys are shown
on a picture of the remote, things are put in order by dragging them, and a log file is
there to attach to a bug report. Beta 1's crash on editing an imported One device is
fixed.

### Changed

- **The device and activity editors are laid out the same way**: a list of sections on
  the left, each with its title and a line saying what it is for, which the old tabs
  dropped. Sections whose values come from the device database or an imported
  configuration - Timing, Change model, Physical buttons, Power - are listed under
  **Usually left as they are**.
- **Adding a device is finding it and naming it.** Its commands, power, inputs and timing
  come with the model and can be changed under Edit. Adding an activity asks for its
  name, its devices and their inputs; buttons, favourites and what happens when it ends
  are for Edit. Both wizards list their steps on the left, the way the editors list
  their sections, so adding something and editing it look alike.
- Plainer words: "You watch on", "Volume goes to", "Play, channels and menus go to";
  Timing fields say when to change them. Power is chosen with the inputs.
- A key or screen button that sends one command shows that command ("TV · SmartHub")
  instead of "1 step". The command table's Label column is **On screen as**: a command
  left blank is not unnamed, it is kept off the screen. Its address and command columns
  are behind **Show codes**.
- The startup step editor has one **Add step** menu instead of five buttons.
- **The remote's keys as a picture of the remote.** A device's Commands and an
  activity's Physical buttons show the remote as its user guide draws it, each key lit
  in its own outline by what it does; hovering says what it sends, clicking changes it.
  Beside it: the commands on no key, or the keys the activity changes. Picture or List,
  remembered. Keys go by the names people use ("Volume +", "OK", "Page up"), and the
  keys the remote keeps for itself are dark. The Harmony One, 900 and 1100 are drawn: the
  900's colour keys in their colours, the 1100 with the printing its guide leaves off.
  The list's Key column picks a key on the same drawing, and a key another command was
  on moves to the one picked.
- **Drag to put things in order.** Devices and activities - the order the remote lists
  them in - startup and shutdown steps, the devices an activity switches on, screen
  buttons and favourites are moved by the grip on their row. Devices, activities,
  screen buttons and favourites could not be reordered at all; the steps and the power
  order had Up and Down buttons, which are gone.
- **Each remote is a folder** in `library/remotes/`: `profile.json`, and beside it what is
  that remote's alone - its drawing, `art.svg`, and `art.json` with where its keys sit
  and how the drawing is cut from its guide. Removing the folder removes the remote.

### Added

- **Favourites' logos come in without their button.** Logitech draws the logo onto the
  button, and the import kept the button with it. The button is taken out - against the
  configuration's own, so a blue logo keeps its blue - and the logo's drop shadow
  becomes a real shadow. A logo on a button Afterglow does not know keeps it, and
  covers the button when built.
- Importing a Harmony One says when the configuration wears a custom theme, which a
  build replaces with the default look unless a theme is chosen.
- A log file, `Documents/Afterglow/afterglow.log`, with what every remote operation did
  and any unexpected error; **Help > Show log file** opens it.
- Writing a remote, including Settings > Flash a Configuration File, shows how far along
  it is.

### Fixed

- Importing a Harmony One takes under a second rather than two or three: its checksum
  was worked out a byte at a time, forty times over.
- Editing a favourite or a screen button moved it to the end of the list.
- **Moving a Harmony 900 project to the One could fail** with "'tuple' object does not
  support item assignment" once a device had been edited: the editor kept its commands
  in a form the move could not change when it took away a key the One lacks.
- A remote profile with a character outside the platform's encoding - "Volume −" -
  would not load on Windows: profiles are read as UTF-8.
- **Learn from remote** is no longer offered on the Harmony One, where Afterglow cannot
  learn yet and it answered with "unknown error".
- A device card no longer starts with a lone dot when the device has no make or model,
  an activity card leaves out a role it does not fill instead of showing "?", and only
  a remote with RF blasters names each device's IR output.
- **Editing a device imported from a Harmony One could crash** when one of its inputs
  has no command - as Logitech's configurations write an input nothing selects. Such an
  input shows as "(none)", and a new input starts as "(none)" rather than the device's
  first command.
- A Harmony One device whose icon Afterglow does not know showed no icon in the device
  list. It is imported as a **Home appliance**, and Import Complete says so.

## [0.3.0-beta.1] - 2026-10-13

The **Harmony One and One+**, as an experimental remote: Afterglow builds the
configuration from your devices and activities - every screen, button, light and menu
generated, nothing copied from a previous configuration - and imports the one already on
it. Like the Harmony 1100, it is written only through **Test write**, which backs the
remote up first. Testers' remotes run it with activities, favourites, Help and the Remote
Assistant working, and it has been written from inside Afterglow; this beta is for
everyone else's setups.

### Added

- **Harmony One configurations, built from scratch.** The Activities menu, the device
  list and each device's command pages; activities that switch devices on and off, set
  inputs, route the keys and show their own buttons, with favourite channels and their
  logos, Help, and the Remote Assistant asking whether everything turned on; Off;
  Options with Date and Time, Screen Sensitivity, Screen Sounds, the Remote Assistant
  switch and a Tutorial; the keypad lights, sleep and waking when picked up, and the
  USB and charging screens. A step can hold a command for as long as a device needs, and
  an input can be chosen in several steps.
- **Importing a Harmony One configuration** brings across its devices - with their
  commands' names, power, inputs and the keys they are on - and its activities, with
  their buttons, keys and favourites, the favourites' logos (into `Logos/Imported`),
  and the type of every device and activity. A One draws its text rather than storing
  it, so names are read from their letters' shapes, in any language. **Import Complete**
  says what could not be carried over.
- **Themes for the Harmony One.** `Documents/Afterglow/Themes/harmony-one/Example` is
  the look Afterglow ships, to copy and change - pictures, fonts and colours, and a
  TrueType font of your own. **Remote Settings > Theme** lists your themes; a project
  remembers its theme by name.
- **A folder for each kind of file** in `Documents/Afterglow`: `Projects`, `Dumps`
  (configurations read from a remote or imported), `Generated` (configurations built
  here) and `Themes`, beside `Library` and `Logos`. Each dialog opens in its own.
- The Flash tab's log says what a build wrote, and where.
- **Harmony One:** while it charges it shows the battery, then three photos in turn, as
  Logitech's configurations did, and goes back to what it was showing when it is lifted
  off; a charging problem shows its notice. A theme can replace the pictures.
- **Smart TVs wait for their apps, and every device for its inputs** - on the Harmony
  One, 900 and 1100. A TV's online input (Netflix, nearly always) is sent only once its
  apps are up, Logitech's own delay after power-on, and only the first time after
  power-on - as Logitech's One configurations do; the 900 and 1100 now do it too, without
  Help asking anything more. A device switching inputs gets Logitech's time to settle
  before the next command. Both come with a device from the Logitech database and are on
  its **Timing** page.

### Changed

- **The Logitech device database is read from Afterglow's own archive**,
  [harmony-ir-archive](https://github.com/harmonic-afterglow/harmony-ir-archive): the
  capture of Logitech's service as it answered, served a device at a time - looking a
  device up fetches a few hundred kilobytes, never the database. It carries what the
  earlier source left out, such as each device's input delay and which inputs are a TV's
  apps, and the commands learned in Logitech's software, which were missing before.

- A device's **Timing** page, and the device and activity **Advanced** pages, show only
  what the remote's builder uses: the Harmony One has the power-on delay, the delay
  between a channel's digits, the input and apps delays and Always on.
- The activity list shows a type's name ("Watch a DVD"), as the editor does.
- Shareable projects unpack into `Projects`; an existing lowercase `projects` folder is
  renamed to it.
- Importing no longer leaves a `<name>_extracted` folder beside the file: it is
  unpacked out of sight, and the pictures the project uses are kept in
  `Logos/Imported/<name>`. Folders left by earlier versions can be deleted once no
  project made before this one is built again.
- **Harmony One:** a device's pages leave out what its keys already send - VolumeUp on
  VolumeUp, 1 on Number1 - as Logitech's do, and keep a command put on a key in another's
  place (Return on Exit). An imported configuration's press-only copies and nameless
  codes are on no page either. The living room's devices now show the buttons Logitech showed.

- **Harmony One: Help, the Remote Assistant and the Tutorial are Logitech's.** Help re-sends
  what the activity set, asks whether that fixed it, then asks after each device and input
  in turn, re-sending whatever is not right. The Remote Assistant shows Logitech's notes
  after a start and after Off - a new remote opens on its welcome - until it is hidden;
  Options turns it back on. The Tutorial is Logitech's eleven pages with their pictures of
  the remote, keeping a small page counter.

### Fixed

- Learning an imported configuration into the device library failed when a device had
  an input that no command selects.
- A macro of one step was described as "1 steps".
- The Harmony One's Remote Assistant asked whether a TV was "set to InputHdmi1"; it
  now says "HDMI 1".
- Reading a Harmony One built here back in could misread a look-alike letter ("Xbox
  One" as "Xbox ane"), skipping that device's buttons.
- **Test write** refused a Harmony One whose flash chip it reported in lower case
  (`0x1f:0xc8` against `0x1F:0xC8`): the same chip, now recognised however it is written.
- Editing an activity imported from a Harmony One crashed when one of its steps held a
  command (the import says for how long); the hold is now shown and kept
  ([#7](https://github.com/harmonic-afterglow/afterglow/issues/7)).
- An activity without a type opened in the editor as the first type in the list ("Listen
  to the CD Jukebox"), which saving it for any other reason then set. It opens as
  **Custom / Other**, and a Harmony One activity whose icon has no type - the One+'s
  Netflix and smart-TV icons - is imported as one.


### Known issues

- **Harmony One:**
  - Its screens are in English only: an imported configuration in another language is
    rebuilt in English.
  - Logitech's Off turns off whatever is on; an imported configuration's Off turns off
    every device that has a power command, which comes to the same.
  - Commands a Logitech configuration never shows on any button or key have no name in
    it, and keep a numbered one ("Command 12"). A favourite that shows only a logo is
    named after its channel or the command it sends.
  - A letter none of the configurations Afterglow has learned from draws, in that size
    of font, cannot be read: it shows as � and Import Complete lists the names that
    have one.
  - A step Logitech holds for a while comes in with a hold close to, not exactly, its
    length.
  - The One+'s Netflix and smart-TV activity icons have no type on the One, so those
    activities come in as Custom / Other.
- **Harmony 1100:** its Help and the wait for a smart TV's apps have not been tried on
  a remote yet.

## [0.2.0] - 2026-10-10

The first stable release of 0.2.0. Since 0.1.1, across four betas: Harmony 900
configurations no longer freeze the remote, every physical button can be mapped, a macOS
app, direct USB access on Windows and Linux without Logitech's driver, Test write with
automatic backup, shareable projects, and the Harmony 1100 as an experimental remote. The
betas below list each change.

The **Harmony 1100 stays experimental**: it is written only through Test write, which
backs the remote up first. Its configurations have been checked against the 1100's own
firmware (6.9 to 7.7), two real remotes' configurations rebuild exactly, and one tester
has flashed a build - but few have tried it yet. Please report how it goes.

### Fixed

- **Held buttons on an imported Harmony 1100 could send garbage.** Logitech stores the
  repeat signal some devices send while a button is held (NEC's) once per device, and
  points the other held commands at it; a rebuilt configuration pointed them at the
  wrong place. They now point where Logitech's did, byte for byte.
- An imported Harmony 1100 on the newer board (0.5) was rebuilt naming board 0.3.
- The Harmony 1100's favourite-channels page setting showed as unrecognised.

## [0.2.0-beta.4] - 2026-10-08

Every Harmony 1100 is recognised now, whichever model number and board it has.

### Fixed

- **Harmony 1100s with the newer board (0.5)** were "not supported" and could not be
  backed up: the profile knew only board 0.3. Both boards, and both model numbers
  (skins 62 and 63), are the same remote.
- Test write's backup of a Harmony 1100 failed asking for `ActionLists.xml`, a Harmony
  900 file the 1100 never has.
- "Configuration memory: … of 1 bytes used" on the 900, 1000 and 1100, whose total
  libconcord cannot know: only the size is shown.

## [0.2.0-beta.3] - 2026-10-08

Afterglow talks to the remote over USB itself on Windows and Linux too, and backups
can be put back from inside the app.

### Added

- **Direct access on Windows.** The first time a Harmony 900, 1000 or 1100 is
  connected, Afterglow offers to put it on a USB driver that comes with Windows
  instead of Logitech's, which is no longer maintained and is refused by many current
  PCs. Windows asks for administrator permission once. **Settings > Remote
  connection** shows how the remote is connected and switches either way. A remote
  plugged into a different USB port is a new device to Windows, so Afterglow asks
  again there.
- **Direct access on Linux**, offered on the first start alongside the network link: a
  udev rule that lets you open the remote, installed with one password prompt.
- **Settings > Flash a Configuration File** writes any `.ezhex` onto the remote as it
  is - a backup, to put the remote back how it was - like `concordance -C`. A file
  made for a different remote is refused unless **Force** is ticked.
- **A default remote.** The first start asks which Harmony you have, after the
  connection questions, and Afterglow then starts with a project for it instead of
  always the Harmony 900. Moving a project to another remote offers to make that one
  the default (with "Don't ask again"); **Settings > Default Remote** changes it.

### Changed

- Reading from and writing to the remote say **Connecting to the remote** while it is
  being found, which can take up to 20 seconds.
- Running from source, `AFTERGLOW_LIBCONCORD` names the libconcord to use, ahead of the
  one installed on the system.

### Known issues

- With a large configuration, the Harmony 900's screen can stay white after a restart
  until the remote has gone to sleep once; it is normal from then on.

## [0.2.0-beta.2] - 2026-10-07

The Harmony 1100 joins as an experimental remote, and Afterglow gets a macOS app.

### Added

- **Harmony 1100** (experimental): its configurations are read and imported - every
  command, activities and their touchscreen pages - and built back. Writing goes
  through Test write, which backs the remote up first and checks the result.
- **A macOS app** (`.dmg`) for Apple Silicon, and Intel where the build succeeds. It
  talks to the Harmony 900/1000/1100 over USB by itself: no driver to install.
  Logitech's own Mac driver does not work on current macOS.
- The bundles carry Afterglow's own libconcord
  ([harmonic-afterglow/concordance](https://github.com/harmonic-afterglow/concordance),
  branch `usbnet-link`), which reaches the 900/1000/1100 over USB itself wherever it can
  claim the remote, and falls back to the network link (Logitech's driver on Windows)
  where it cannot.

### Fixed

- **The macOS app crashing on Apple Silicon** when talking to a remote a second time,
  or on quitting after it had: every call into libconcord now runs on one thread.
- **Searching the Logitech database failing on macOS** with a certificate error: the
  app now checks downloads against the system's own certificates.
- **Skip and replay keys that did nothing**: a device's own command for them -
  ChapterNext, NextTrack, Replay and the like - now goes on the skip keys when nothing
  else is there, as in Logitech's configurations. Existing projects are filled once
  when opened; imported ones are left as they were.
- A key Logitech bound to a held command sent it only once when held.
- Reading a configuration from a remote shortly after a reset could crash: the
  remote's configuration had grown since it was measured. It is now measured again.
- Under KDE's Breeze, form fields stayed at their smallest size, leaving the role
  pickers a few letters wide.
- An activity could not be left without a Display, Control or Volume device.

### Changed

- The tabs run straight on from the title bar, with no frame of their own; on macOS
  without a line between them. The current tab's name is no longer underlined under
  Breeze and Oxygen.
- Device, activity and button pictures are taken from the Harmony 1100's PNGs, without
  the speckle the 900's left in every shadow.
- Each remote's profile decides which tabs, editor pages, settings and languages are
  shown for it.

## [0.2.0-beta.1] - 2026-10-06

A beta for testing on real remotes. Everything below passes the test suite and the
Harmony 900's own boot logic, but has not yet been flashed onto many remotes - please
report how it goes.

### Fixed

- **Harmony 900 configurations that froze the remote**: a device that can only step
  through its inputs was written without its input names, which stopped the remote's
  behaviour layer from loading - Help froze, Remote info did nothing and Advanced RF
  settings opened blank. Input names are now kept, and a cycle without them is left out
  rather than written broken.
- **Physical buttons that could not be mapped in an activity** (#5): every button on the
  Harmony 900 can now be assigned, under the names the remote answers to - Pg Up/Pg Dn,
  the transport skips, the colour buttons, Info, Guide, Exit and the two keys beside 0.
  Projects saved with the old names are renamed when opened.
- **"Failed with error 14" when reading or writing on Windows**, for files in folders
  whose names are not plain ASCII.
- **A remote refused as "not proven compatible"** because its board micro revision
  (0.1.15) differed from the 0.1.0 every configuration file records.
- **Remote info showing the configuration as last updated in 2020**: each build now
  carries the time it was made.
- Help text cut off under some desktop styles (KDE's Breeze).
- Unpacking and repacking a configuration is byte-identical on systems using zlib-ng
  (Arch, Fedora).

### Added

- **The remote a project is for**, shown in a new status bar along the bottom with the
  project's contents, file and saved state - each clickable. Clicking the remote moves
  the project to another remote, showing every change before anything is saved.
- **Unsaved changes** are marked in the title and the status bar, edits in Remote
  Settings included, and New, Open and Import ask before replacing unsaved work.
- **Shareable projects** (`.afterglow`): one file holding a project and every protocol
  and picture it needs, so it builds on any computer. File > Export Shareable Project;
  File > Open reads them.
- **An activity's power plan**: which devices turn on, in what order, and which turn off.
- **How a device switches inputs**: directly, by stepping with one command, or not at
  all, and how it takes channel numbers.
- **Help > Connecting a Remote**, walking through the driver and the first connection.
- **Test write** for remotes still in testing: the remote is backed up first, the
  result is read back and checked, and the backup can be restored.
- Learn from remote explains what is missing instead of being greyed out without
  libconcord.

### Changed

- Your device library and prepared logos now live in `Documents/Afterglow` (`Library`
  and `Logos`) beside your projects, instead of hidden application data. An existing
  library is copied there on first start and the old folder renamed, never deleted.
- Remotes are described by profiles, and the interface follows the project's remote:
  only what that remote can do is offered.

## [0.1.1] - 2026-09-07

### Fixed

- Convert and embed protocol definitions from the Logitech Harmony archive when no
  external protocol database is installed, instead of aborting device creation with a
  `LookupError`.
- Preserve the Pronto waveform fallback when neither a reviewed nor mechanically
  converted protocol definition is available.

### Removed

- Remove the redundant online-database source text box and the inaccessible legacy local
  Logitech archive folder mode from the Device Wizard.

## [0.1.0] - 2026-09-04

### Added

- **Initial release of Afterglow** — standalone local configuration author, builder, and flasher for Logitech Harmony remotes following the official service shutdown.
- **Logitech Harmony 900 Support (`harmony_pk`)**:
  - Full reverse-engineered support for `.ezhex` container packaging, XML configuration structure, checksum verification, and install scripts.
  - Native emission for `IrProto.bin` IR bytecode blocks and `SsIr.bin` captured raw waveforms.
  - Support for devices, discrete/toggle power, multi-step inputs, macro activities, routed states, channel prefixes, and key mappings.
  - Full control over remote hardware settings (backlight level, font size, tilt sensor, child lock, key beep, clock).
- **Multi-Source Device Catalogue**:
  - Built-in local device template library.
  - Online database search for the Logitech Harmony IR Archive (276,236 devices), Flipper-IRDB, and IRDB public catalogues.
  - Unified "All sources" search with source precedence ordering (Local > External Repos > Online Databases) and duplicate entry suppression.
  - Interactive source chip buttons for quick single-source filtering.
- **IR Protocol Engine**:
  - Generic IR compiler achieving 99.98% command reproduction across 2,067,455 unique commands in the Logitech archive.
  - Portable IR protocol grammar enabling full round-trip conversion and hardware-independent signal definitions.
  - Raw IR capture and remote learning engine for uncatalogued handsets.
- **Desktop Application & Utilities**:
  - PyQt6 multi-tab interface (Find/Edit Devices, Activity Builder, Button Mapping, Remote Settings, Flash Operations).
  - Standalone executable packaging for Linux and Windows.
  - Automatic Linux USB network link helper setup (`harmony_net.sh` / udev rule integration).
  - Direct USB operations: backup reading, configuration flashing, and RF blaster pairing.
