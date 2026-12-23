# Documentation

Reference documentation for supported remote architectures and configuration formats.

## Remote Architectures & Configuration Formats

| Directory | Architecture / Target | Format Reference |
|---|---|---|
| [harmony_pk/](harmony_pk/README.md) | Harmony 900 (`harmony_pk`) | `.ezhex` container, XML payload, `IrProto.bin`, `SsIr.bin` |
| [harmony_one/](harmony_one/README.md) | Harmony One (`harmony-one`) | arch-12 `GSPM` indexed image and native integrity |
| [harmony_650_700/](harmony_650_700/gspm.md) | Harmony 650 and 700 (`harmony-650`, `harmony-700`) | arch-14 `GSPM`: where it differs from the One's |
| [harmony_800/](harmony_800/README.md) | Harmony 800 (`harmony-800`) | `GSGD` image read from the 800's firmware |
| [harmony_5xx/](harmony_5xx/ahcm.md) | Harmony 510-555 and Xbox 360 (`harmony-555`) | arch-9 `AHCM`: where it differs from arch 14 |
| [harmony_880/](harmony_880/image.md) | Harmony 880, 885, 880 Pro, 785 and 720 (`harmony-880`) | arch-8 `TPTP`: where it differs from the One's, what a build keeps to, and what to do when a write goes wrong |
| [harmony_880/](harmony_880/arch10.md) | Harmony 890 and 895 (`harmony-880`) | arch-10 `TPTP`: the 880's structures in another container, and the wireless extender. Built, never run, not written |
| [harmony_688/](harmony_688/README.md) | Harmony 688, 676, 670, 659 and 620 (`harmony-688`) | arch-7 `BMBM` configuration: a program for the remote's interpreter |
| [harmony_1000/](harmony_1000/configuration.md) | Harmony 1000 and 1000i (`harmony-1000`) | arch-11 `Config.EzHex` jar: Logitech's Java toolkit and serialised data |

### Harmony 900 (`harmony_pk`) Format Documents

- [ezhex.md](harmony_pk/ezhex.md) — The `.ezhex` container: XML header, checksum, ZIP payload
- [configuration.md](harmony_pk/configuration.md) — The unpacked tree: `UserConfiguration.xml`, `platformconfig`, install scripts
- [irproto.md](harmony_pk/irproto.md) — `IrProto.bin`: the IR bytecode blocks and the `<Code>` values that select them
- [ssir.md](harmony_pk/ssir.md) — `SsIr.bin`: recorded waveforms for commands no protocol describes
- [ssir-sequences.md](harmony_pk/ssir-sequences.md) — `SsIr.bin` on the Harmony 1100: every command a recorded device sequence
- [remote-identities.md](harmony_pk/remote-identities.md) — Which remote a configuration is for, and profile status

### Harmony One (`harmony-one`) Format Documents

- [README.md](harmony_one/README.md) — What the `GSPM` image is, what Afterglow does with one, and where each part is described
- [image.md](harmony_one/image.md) — Identity, the outer structure and checksum, absolute pointers, what each section holds, the start-up list, timers, and how a whole image is laid out
- [firmware.md](harmony_one/firmware.md) — The factory configuration in firmware, what a configuration made from nothing contains, and the forty screens that belong to the firmware
- [commands.md](harmony_one/commands.md) — IR waveforms, section 5's command index and records, toggling (RC5/RC6) commands, command objects
- [screens.md](harmony_one/screens.md) — Section 6's screens, slots and key registers, how command screens and menu rows are drawn, paging, modes and their handler lists
- [drawing.md](harmony_one/drawing.md) — The drawing VM, fonts, pictures and their encodings, section 12's status overlays, touch geometry, where the artwork comes from
- [activity-engine.md](harmony_one/activity-engine.md) — Section 10's contexts, section 14's state machines, how an activity reaches its commands, the Activities menu
- [harmony-800-firmware.md](harmony_one/harmony-800-firmware.md) — What the Harmony 800's firmware, a reader that can be read, says about instructions, lists, the key stack and settings
- [generating.md](harmony_one/generating.md) — How a build generates an image from a project: layout, the hub, words and font codes, the device menu, command pages
- [options.md](harmony_one/options.md) — The Options screens and the date, time and sensitivity pickers; section 15's switch tables
- [idle.md](harmony_one/idle.md) — Key lights, wake and sleep, the firmware's events, start-up, and the charging screens
- [activities.md](harmony_one/activities.md) — Devices' power and input state variables, and how a build generates activities, Help and the Remote Assistant
- [reading.md](harmony_one/reading.md) — What an import relies on when it reads a configuration back, and what validation proves

### Harmony 650 and 700 (`harmony-650`, `harmony-700`) Format Documents

- [gspm.md](harmony_650_700/gspm.md) — The arch-14 indexed image: section order, screen slots, command objects, drawing

### Harmony 5xx (`harmony-555`) Format Documents

- [ahcm.md](harmony_5xx/ahcm.md) — The arch-9 image: identity, outer structure, glyphs, class 5 infrared

### Harmony 880, 885, 880 Pro, 785 and 720 Format Documents

- [image.md](harmony_880/image.md) — The arch-8 indexed image, whose builds have run only in an emulator: where it differs from the One's, commands, screens, text, keys, devices, activities, favourites, type icons, remote settings, the firmware's rules, recovery after a failed write, what an import leaves out
- [arch10.md](harmony_880/arch10.md) — The 890's and 895's container: the header's order, the eleven starts, variables and their memory, the platform's differences, commands sent through the wireless extender, what is not known of writing

### Harmony 800 (`harmony-800`) Format Documents

- [README.md](harmony_800/README.md) — What the `GSGD` image is and where the remote keeps it
- [image.md](harmony_800/image.md) — The header and close, the checksum, the Afterglow mark, what each section holds, and the embedded image
- [lists-and-instructions.md](harmony_800/lists-and-instructions.md) — Lists and their tags, the events the firmware posts, and the instructions it runs
- [hardware.md](harmony_800/hardware.md) — The lights, the keys and the battery levels
- [drawing.md](harmony_800/drawing.md) — Screens, the drawing VM, and touch

### Harmony 688 and 670 (architecture 7) Format Documents

- [README.md](harmony_688/README.md) — What the `BMBM` configuration is, where it lives in flash, and the clock
- [configuration.md](harmony_688/configuration.md) — The header, every structure and every pointer in the configuration
- [program.md](harmony_688/program.md) — The instructions, routines, state variables, modes and how keys reach them
- [screens.md](harmony_688/screens.md) — How the firmware lays out and draws a screen's lines, items and pictures
- [platform.md](harmony_688/platform.md) — The layer every configuration holds: clock, global keys, Off mode, Activities list, layout order
- [import.md](harmony_688/import.md) — Reading a configuration back as a project: devices, commands, power, inputs, activities

### Harmony 1000 (`harmony-1000`) Format Documents

- [configuration.md](harmony_1000/configuration.md) — The `Config.EzHex` jar: the toolkit, the serialised Context and screens, what the remote checks, the action model
- [generating.md](harmony_1000/generating.md) — How a build generates a whole configuration from a project
- [activity-screens.md](harmony_1000/activity-screens.md) — An activity's screens (Transport, Numbers, favourites, buttons), the "Starting Activity" screen and the owner's own pictures: what is observed and what is derived
- [text.md](harmony_1000/text.md) — How a label's lines are broken and placed the way the remote draws them
- [help.md](harmony_1000/help.md) — The Help flow (Synchronize steps) and the Remote Assistant a build adds to each activity and to Off
- [importing.md](harmony_1000/importing.md) — Reading a configuration back into a project: what is recovered, and what the configuration does not keep
