"""`SsIr.bin` as recorded device sequences: the SsIr family's shared module
(backends/_ssir/shared/ssir_sequence.py), run in this backend's package."""
from __future__ import annotations

from .._ssir import share

share(globals(), "ssir_sequence")
