"""What an 890's or 895's configuration has to hold, before a build is handed out.

No firmware of these remotes is held, so the rules are the 880's (rules.py), whose structures
and instructions their configurations have, checked on the image in the 880's form
(arch10_reading.py); and beside them what every configuration held has alike. Nothing here
was read in the remotes' own software.

Format reference: docs/harmony_880/arch10.md
"""
from __future__ import annotations

from . import arch10, arch10_building, arch10_reading, rules

FLASH_END = rules.FLASH_END      # the 880's; an 895 gives its region the size that ends there
MOST_BYTES = FLASH_END - arch10.BASE
RADIO_EVENT, RADIO_ANSWER = 0x2E, (0xFFF2, 0x07)
FIRMWARE_VARIABLES, FIRMWARE_SCREENS, FIRMWARE_PROGRAMS = 22, 39, 5


class Check(rules.Check):
    most_bytes = MOST_BYTES
    least = (("screens", 6, FIRMWARE_SCREENS), ("programs", 12, FIRMWARE_PROGRAMS),
             ("contexts", 10, rules.PLATFORM_CONTEXTS + 1),
             ("variables", 14, FIRMWARE_VARIABLES + 1))
    parameter_lengths = {**rules.PARAMETER_LENGTHS, 9: len(arch10.LAST_PARAMETERS)}
    lowest_control = RADIO_ANSWER[0] & 0xFF
    acknowledged = {**rules.Check.acknowledged, RADIO_EVENT: RADIO_ANSWER}

    def __init__(self, payload: bytes):
        self.own = arch10.read(payload)
        super().__init__(arch10_reading.as_arch8(payload))
        self.payload = payload

    def run(self) -> list[str]:
        for kind, count in sorted(self.own.refused.items()):
            self.say(f"{count} {kind} structure(s) do not read as one")
        if self.own.unread:
            self.say(f"{self.own.unread_bytes} byte(s) belong to no structure")
        return super().run()

    def _block(self, kind: str) -> dict:
        return next((block.fields for block in self.own.of(kind)), {})

    def _opening(self) -> None:
        starts = self._block("header")["sections"][arch10.SECTION_OF["actions"]]
        atoms = self.own.blocks[(starts, "actions")].fields["atoms"]
        if len(atoms) != arch10_building.STARTS:
            self.say(f"it says how to start in {len(atoms)} ways and the remote has "
                     f"{arch10_building.STARTS}")
        for atom in atoms:
            self._instruction(atom, "what it starts with")
            if self._runs(atom, rules.POWER_DOWN):
                self.say("what it starts with switches the remote off")

    def _records(self) -> list[dict]:
        return [self.own.blocks[(target, "variable")].fields
                for target in self._block("variables").get("targets", ())
                if (target, "variable") in self.own.blocks]

    def _most_held(self, number: int, _narrow: int) -> int:
        return 0xFFFF if self._records()[number]["width"] == 2 else 0xFF

    def _memory(self, _taken: int) -> None:
        """Every variable has a place of its own in the memory, before the numbers the
        remote's parameters lead to; what starts there is what it can hold."""
        memory, at = self._block("memory").get("data", b""), 0
        skin = self._block("identity").get("skin")
        size, fixed = arch10.MEMORY.get(skin, (len(memory), b""))
        if len(memory) != size:
            self.say(f"it fills {len(memory)} bytes of the remote's memory and not {size}")
        end = arch10.MEMORY_FROM + size - len(fixed)
        for number, fields in enumerate(self._records()):
            if fields["place"] != at:
                self.say(f"variable {number} is not where the one before it ends")
            at = fields["place"] + fields["width"]
            inside = fields["place"] - arch10.MEMORY_FROM
            start = int.from_bytes(memory[inside:inside + fields["width"]], "little") \
                if inside >= 0 else 0
            if start > fields["highest"]:
                self.say(f"variable {number} starts at {start}, more than it can be")
        if at > end:
            self.say(f"its variables take {at} bytes of memory and the remote has {end}")
        places = [fields["places"] for fields in
                  (block.fields for block in self.own.of("parameters")) if "places" in fields]
        for place in (place for group in places for place in group):
            if not end <= place <= arch10.MEMORY_FROM + size - 2:
                self.say(f"a parameter leads to place {place} of the memory, which has no "
                         "number for it")
