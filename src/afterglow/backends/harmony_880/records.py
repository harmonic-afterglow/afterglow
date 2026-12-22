"""Build an 880's command records, by the GSPM family's shared rules.

Format reference: docs/harmony_880/image.md, docs/harmony_one/commands.md
"""
from .._gspm import share

share(globals(), "records")
