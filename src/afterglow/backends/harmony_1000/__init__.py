"""The Harmony 1000 / 1000i (arch 11, the "cognac" platform).

A configuration is a jar: Logitech's UI toolkit (`com.logitech.harmony.remoteuitoolkit`)
plus the user's setup as Java-serialised toolkit objects, the IR store (`SsIr.bin`, the
1100's format) and the RF store. See docs/harmony_1000/configuration.md.
"""

NAME = "harmony-1000"
