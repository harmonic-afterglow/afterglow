<a href="https://harmonic-afterglow.github.io/"><img src="src/afterglow/branding/afterglow-icon.svg" alt="Afterglow website" width="100" align="right"></a>


[![Discord](https://img.shields.io/badge/-updates-5865f2?logo=discord&logoColor=white&labelColor=gray)](https://discord.gg/GEUdc2FfRH)
      <h1>Afterglow</h1> <!-- removes underline under the h1 -->


**Set up a Logitech Harmony remote after the service shut down.**

Logitech closed the Harmony service in 2025. The remotes still work - they just cannot be *reconfigured*, because every way to change what a button does went through a server that no longer answers.

Afterglow builds the configuration on your own computer and writes it back over USB.
Nothing is sent anywhere.

> [!WARNING]
> Not affiliated with, endorsed by, or connected to Logitech. *Harmony* and *Logitech*
> are trademarks of Logitech International S.A.

> [!CAUTION]
> We're not responsible for bricked devices, dead flashes,
> thermonuclear war, or you getting fined because your
> receiver blasted music at full volume. Please ask questions
> if you have any concerns about certain functions included
> in this software before using it! YOU are choosing to make 
> these operations, and if you point the finger at us for
> messing up your device, we will laugh at you.

## Which remotes are supported?

- **Supported**
  - Harmony 900
  - Harmony One
- **Experimental** - configurations are read, imported, built and written, but not yet
  confirmed on every remote. Before each write Afterglow saves what is on the remote to
  the `Dumps` folder, and **Settings > Flash a Configuration File** puts it back.
  - Harmony 1100
  - Harmony 688, 676, 670, 659 and 620 (development builds only, starting after v0.3.0)
  - Harmony 1000 (development builds only, starting after v0.3.0) - one early build has been
    written to one remote, from the command line; the Flash tab is untried on it
  - Harmony 785 and 720 (development builds only, starting after v0.3.0) - what Afterglow
    builds for them has run only in an emulator, not on a real remote yet
  - Harmony 880, 885 and 880 Pro (development builds only, starting after v0.3.0) - what
    Afterglow builds for them has run only in an emulator, not on a real remote yet
  - Harmony 890 and 895 (development builds only, starting after v0.3.0) - read, edited and
    exported, **not written**: nothing built for them has run anywhere yet. Devices behind
    the wireless extender open, and their commands cannot be sent
  - Harmony 600, 650, 665 and 700
  - Harmony 510, 515, 520, 525, 550, 555 and Harmony for Xbox 360
  - Harmony 800 - a prototype Logitech never sold

## Download

Get the build for your system from [Releases](https://github.com/harmonic-afterglow/afterglow/releases).
Nothing needs installing: no Python, no Logitech software, no driver.

- **Windows** 10 and 11; a separate build covers Windows 7, 8 and 32-bit Windows.
- **macOS** 13 Ventura and later; a separate build covers macOS 10.13 to 12. Open the `.dmg`
  and drag Afterglow to Applications. It is not notarized: the first time, choose
  **Open Anyway** in **System Settings > Privacy & Security**.
- **Linux** AppImage for x86_64 or ARM64 (Ubuntu 20.04, Debian 11, Fedora 32 or newer):
  `chmod +x` it and run it.

On Windows and Linux, the first time a remote is connected Afterglow offers **direct
access** to it over USB, and asks for permission once.

## Using it

> [!IMPORTANT]
> **Save a backup before anything else.** On the **Flash** tab, choose **Read from
> Remote** and keep the file somewhere safe. It is your only way back to the setup you
> have now: **Settings > Flash a Configuration File** puts it back.

Then:

- **File > Import** that backup to bring your existing devices and activities into Afterglow - or skip it and start from an empty project.
- Set your equipment up on the **Devices** and **Activities** tabs.
- Back on **Flash**, choose **Flash to Remote**. It builds the project as it is and writes it;
  **File > Export .ezhex** saves the built file instead, without writing anything.

## Something went wrong

**The remote will not connect.** Give it a few seconds - it is not ready the instant it is plugged in. If it still will not connect after 20 seconds, unplug it and plug it back in.

**Flashing succeeded but the remote rejected the configuration.** Re-flash your backup with **Settings > Flash a Configuration File**, then open an issue with what you built.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for the architecture, and [docs/](docs/) for the configuration format itself - the container, the IR bytecode, the device and activity XML.

Running from source needs Python 3.11 or newer: `uv sync --extra gui --extra dev` (or
`pip install -e '.[dev,gui]'` in a venv), then `.venv/bin/afterglow`; tests with `pytest`.
More in [Running from source](CONTRIBUTING.md#running-from-source).

## Special Thanks

- **[Concordance / libconcord](https://github.com/jaymzh/concordance)** - for reverse engineering the Harmony USB protocol and maintaining `libconcord`.
- **[Logitech Harmony IR Archive](https://github.com/pickysysadmin/logitech-harmony-ir-archive)** - for capturing, preserving and sharing Logitech's device database, which Afterglow reads from its own copy, [harmony-ir-archive](https://github.com/harmonic-afterglow/harmony-ir-archive).
- **[Flipper-IRDB](https://github.com/Lucaslhm/Flipper-IRDB)** - for the open community IR remote database.
- **[IRDB](https://github.com/probonopd/irdb)** - for the public open-source IR database.
  Contains/accesses irdb by Simon Peter and contributors, used under permission. For licensing details and for information on how to contribute to the database, see https://github.com/probonopd/irdb
- **[IrpTransmogrifier](https://github.com/bengtmartensson/IrpTransmogrifier)** - for the IRP definitions of every IR protocol, which Afterglow renders to send IRDB's and Flipper-IRDB's codes.
- **The community** - who provided donor configuration dumps, hardware captures, and testing to make open Harmony configuration possible.

## AI Disclosure

This project has been developed with the assistance of AI tools and language models (including Anthropic's Claude, Google's Gemini, and OpenAI's ChatGPT). AI assistance was used for reverse-engineering analysis, code auditing and refactoring. All AI-assisted contributions are reviewed, tested, and validated against real hardware or automated test suites.
