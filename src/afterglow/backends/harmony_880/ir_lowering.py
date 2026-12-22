"""Lower portable IR meaning into the GSPM family's waveform and carrier records, which
an 880's command records hold too: a carrier, and a press, a hold and a release, twice
over for a code with a toggle.

It also answers whether the remote's format can hold a signal at all.

Format reference: docs/harmony_880/image.md, docs/harmony_one/commands.md
"""
from .._gspm import share

share(globals(), "ir_lowering")
