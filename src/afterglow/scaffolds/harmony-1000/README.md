# The Harmony 1000 scaffold

Made by `tools/harmony_1000_scaffold.py` from a configuration read from a Harmony 1000 and
the firmware's PrimaSans BT; see that tool and `NOTICE.md`. Do not edit these files by
hand: run the tool again.

- `jar/`: files a build copies into every configuration, under their names in the jar.
- `templates/userconfiguration.bin`: the Context, with no devices or activities.
- `templates/menu/*.bin`: the fixed screens, and `SelectActivity`, `SelectDevice`,
  `Device`, `Activity`, `ActivityStarting` and the Help and Assistant screens, which a
  build makes copies of.
- `metrics.json`: PrimaSans BT's character widths (backends/harmony_1000/text.py).
- `assets.json`, `THEME.md`: what a theme may change of these files, and the looks of the
  screens' texts by name (backends/harmony_1000/theming.py). Written by hand; the tool keeps
  them.

docs/harmony_1000/generating.md says how a build uses them.
