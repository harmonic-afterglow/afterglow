"""Read an 880's names of its state variables, by the GSPM family's shared rules.

Format reference: docs/harmony_880/image.md, docs/harmony_one/reading.md
"""
from .._gspm import share

share(globals(), "named_index")
