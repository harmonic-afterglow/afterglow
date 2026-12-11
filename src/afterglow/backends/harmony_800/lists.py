"""The numbers the 800's lists are written with: handler lists, key registers and
contexts, and the opcodes of the instructions in them (structures.py writes them).

Format reference: docs/harmony_800/lists-and-instructions.md
"""

from __future__ import annotations

KEY_DOWN = 0xC000
KEY_UP = 0x8000
MAX_ROWS = 0xFF

# Events a screen's list or a context answers (lists-and-instructions.md, "Lists").
ENTER = 0x06
LEAVE = 0x07

# Opcodes (lists-and-instructions.md, "Instructions").
OBJECT = 0x7F
SCREEN = 0x7E
IR_SEND = 0x7D
IR_REPEAT = 0x7C
NOTHING = (0x0000, 0x00)


