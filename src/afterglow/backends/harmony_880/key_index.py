"""Read an 880 screen's key registers, by the GSPM family's shared rules. A screen slot
names no touch template: it is the key register and the drawing program.

Format reference: docs/harmony_880/image.md, docs/harmony_one/screens.md
"""
from .._gspm import share

share(globals(), "key_index")

SLOT_LEAD = 0
