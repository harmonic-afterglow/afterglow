"""What a Harmony 688 configuration must stay within to run as it was written.

The interpreter keeps the instructions still to run in a ring of 120 bytes, 40
instructions (`0x013430`). Calling a routine, and a state variable's handlers, put their
instructions in front of the rest (`0x013750`), so a routine runs inline. An instruction
pushed while the ring is full is dropped without a sign (`0x01364C`). The state variables
live in 64 bytes of RAM from `0x165` (`0x0159EA`): a byte each, two for a word variable.

`check` refuses a configuration that could overflow either, and one larger than its flash
area: from 0x020000 to the state journal at 0x1E0000, 1,835,008 bytes. Neither libconcord
nor the remote checks a write's size, and libconcord's own figure for the area, 1,966,080,
runs over the journal to the end of the chip; past 0x200000 its erase would reach the boot
block (afterglow-research/688-limits-2026-12-13/report-1-backup-and-safety.md).

Format reference: docs/harmony_688/program.md
"""
from __future__ import annotations

from . import bmbm

QUEUE = 40               # instructions the interpreter's ring holds
CONFIG_BYTES = 0x1E0000 - 0x020000   # the configuration area, up to the state journal
VARIABLE_BYTES = 64      # the state variables' RAM
WORD = 0x40              # a variable number with this bit is a word variable
ANY = 0xFFFE             # a handler's from or to: any value
CALL = 0x7F


def check(payload: bytes) -> None:
    """Raise ValueError if `payload` could overflow the instruction ring or the variables'
    RAM, or is larger than the configuration area."""
    check_size(payload)
    check_program(payload)


def check_program(payload: bytes) -> None:
    """Raise a Problem if `payload` could overflow the instruction ring or the variables'
    RAM: a project's limit, said for the person."""
    from ...problems import Problem, say
    program = _Program(payload)
    used = program.byte_variables + 2 * program.word_variables
    if used > VARIABLE_BYTES:
        raise Problem(say("build.too_much_state", used=used, most=VARIABLE_BYTES),
                      details=f"state variables take {used} bytes of {VARIABLE_BYTES}")
    for number in range(len(program.routines)):
        deepest = program.deepest([(number, CALL)])
        if deepest > QUEUE:
            raise Problem(say("build.sequence_too_long", used=deepest, most=QUEUE),
                          details=f"routine {number} can queue {deepest} instructions; "
                                  f"the ring holds {QUEUE}")


def check_size(payload: bytes) -> None:
    """Raise ValueError if `payload` does not fit the configuration area (CONFIG_BYTES)."""
    if len(payload) > CONFIG_BYTES:
        raise ValueError(f"the project's configuration has {len(payload):,} bytes; this "
                         f"remote holds at most {CONFIG_BYTES:,}. Remove devices, commands "
                         "or activities.")


class _Program:
    def __init__(self, payload: bytes):
        self.b = payload
        routines = self._entry(bmbm.ROUTINES)
        self.routines = [self._ptr(routines + 2 + 3 * i) for i in range(self._u16(routines))]
        variables = self._entry(bmbm.VARIABLES)
        self.byte_variables = self._u16(variables + 2)
        self.word_variables = self._u16(variables + 4)
        self.variables = [self._ptr(variables + 8 + 3 * i)
                          for i in range(self._u16(variables))]
        self.costs: dict[tuple[int, int], int] = {}

    def _u16(self, at: int) -> int:
        return self.b[at] | self.b[at + 1] << 8

    def _ptr(self, at: int) -> int:
        return (self._u16(at) | self.b[at + 2] << 16) - bmbm.BASE

    def _entry(self, entry: int) -> int:
        return self._ptr(5 + 4 * entry)

    def _instruction(self, at: int) -> tuple[int, int]:
        return self._u16(at), self.b[at + 2]

    def _pushed(self, operand: int, opcode: int) -> list[tuple[int, int]]:
        """The instructions running this one puts in front of the queue: a routine's,
        or, for a variable set, those of every handler that may match - one for each
        step of a stepping one."""
        if opcode == CALL:
            at = self.routines[operand]
            return [self._instruction(at + 1 + 3 * i) for i in range(self.b[at])]
        if opcode < 0x80:
            return []
        number = opcode & 0x7F
        index = number & ~WORD if number & WORD else number
        at = self.variables[index + (self.byte_variables if number & WORD else 0)]
        size = self._u16(at + 2)
        count = self._u16(at + 4) | self.b[at + 6] << 16
        at += 7
        out = []
        for _ in range(count):
            kind, to = self.b[at], self._u16(at + 3)
            first = self._instruction(at + 5)
            at += 11 if kind & 0x7F == 3 else 8
            if to not in (operand, ANY):
                continue
            out += [first] * (1 if kind & 0x7F == 0 else max(1, size))
            if kind & 0x80:
                break
        return out

    def deepest(self, queue: list[tuple[int, int]]) -> int:
        """The most instructions the queue holds while `queue` runs."""
        most = len(queue)
        for n, instruction in enumerate(queue):
            most = max(most, self._cost(instruction, ()) + len(queue) - n - 1)
        return most

    def _cost(self, instruction: tuple[int, int], calling: tuple) -> int:
        """The most instructions what `instruction` pushes holds while it runs."""
        if instruction in self.costs:
            return self.costs[instruction]
        if instruction in calling:
            raise ValueError("a routine calls itself")
        pushed = self._pushed(*instruction)
        most = len(pushed)
        for n, inner in enumerate(pushed):
            most = max(most, self._cost(inner, (*calling, instruction)) + len(pushed) - n - 1)
        self.costs[instruction] = most
        return most
