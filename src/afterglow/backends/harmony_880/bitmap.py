"""Read an 880's pictures, by the GSPM family's shared rules.

Format reference: docs/harmony_880/image.md, docs/harmony_one/drawing.md
"""
from .._gspm import share

share(globals(), "bitmap")
