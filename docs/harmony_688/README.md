# Harmony 688 and 670 `BMBM` configuration

The Harmony 688 (skin 10) and 670 (skin 50) are architecture 7: a PIC18 with a 2 MiB
AMD Am29LV116DB flash (`0x01:0x4C`) on its external-memory bus, protocol 7, USB `0400:C359`.
The configuration is a program for the remote's own interpreter together with its data:
screens, fonts, IR signals, state variables, and the routines and event tables that tie them
together. Everything here was read from the 688's firmware 3.0, dumped with Concordance, and
checked against three real configurations: two 688s and a 670. Function names are firmware
addresses (`0x01xxxx`). A configuration with every structure moved to another place and every
pointer filled in again has been flashed to a 688 and runs as the original did, and so have
Afterglow's builds from a project.

## Documents

| Document | What it covers |
| --- | --- |
| [configuration.md](configuration.md) | The header, every structure and every pointer in the configuration |
| [program.md](program.md) | The instructions, routines, state variables, modes and how keys reach them |
| [screens.md](screens.md) | How the firmware lays out and draws a screen |
| [platform.md](platform.md) | The layer every configuration holds, and the order Logitech laid blocks out in |
| [import.md](import.md) | Reading a configuration back as a project: its devices, activities and settings |

## Where it lives

| Flash | What |
| --- | --- |
| `0x010000`-`0x020000` | Firmware: 64 KiB, the interpreter included |
| `0x020000`-`0x1E0000` | The configuration: Concordance's "1920 KiB" |
| `0x1E0000`-`0x1FE000` | The state journal the configuration's header entry 3 names |

The configuration's pointers are those flash addresses: three bytes, little-endian, the
configuration starting at `0x020000`.

## The clock and the build timestamp

The clock Concordance reads and sets is state variables 0-5, one byte each: seconds,
minutes, hours, day − 1, month − 1, year − 2000. Logitech's software wrote the time it built
the configuration as their initial values and again into header entry 4. A year variable's
range is that year − 2000 + 2 in every configuration seen.
