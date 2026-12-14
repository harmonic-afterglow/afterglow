"""Portable IR lowered into the Harmony 688's signals: the carrier and three frame sets.

A command is rendered from its portable meaning by the shared protocol engine, as for
every other remote, and only then written in the 688's words, laid out the way Logitech's
software laid its signals out: the press after 50 ms of silence, the hold from the gap
that ends the press, the release empty.

Format reference: docs/harmony_688/configuration.md
"""
from __future__ import annotations

from dataclasses import dataclass

from ... import ir_protocol, ir_signal

MARK = 0x8000
LONGEST = 0x7FFF             # microseconds one word can hold
LEAD_US = 50_000             # the silence before every press in Logitech's configurations
HAS_HOLD = 0x02              # flag bit 1: the second frame set repeats while the key is held
# Flag bit 4, set on every signal of Logitech's 688 configuration of 2016: without it a
# key let go during the press cuts the signal short, and a quick tap sends nothing whole.
WHOLE_PRESS = 0x10
# the carrier period is a u16 in 10 ns: 65,535 is 1,526 Hz
LOWEST_CARRIER = 1526


@dataclass(frozen=True)
class Signal:
    period: int              # the carrier period, in 10 ns
    press: bytes
    hold: bytes | None

    @property
    def flag(self) -> int:
        return WHOLE_PRESS | (HAS_HOLD if self.hold else 0)

    def head(self) -> bytes:
        """The flag, the carrier period and the on time; the pointers follow."""
        return (bytes((self.flag,)) + self.period.to_bytes(2, "little")
                + (self.period // 2).to_bytes(2, "little"))


def words(pulses: list[int]) -> bytes:
    """Marks positive, spaces negative, in microseconds, ending in `00 00`; a stretch
    longer than one word holds is several, the longest first."""
    out = bytearray()
    for pulse in pulses:
        left = abs(pulse)
        while left > 0:
            part = min(left, LONGEST)
            out += ((MARK if pulse > 0 else 0) | (0x8000 - part)).to_bytes(2, "little")
            left -= part
    return bytes(out) + b"\0\0"


def _trailing_space(pulses: list[int]) -> tuple[list[int], int]:
    if pulses and pulses[-1] < 0:
        return pulses[:-1], -pulses[-1]
    return pulses, 0


def fixed_toggle(signal: dict, library=None) -> bool:
    """Whether a signal's protocol has a toggle the 688 sends fixed (lower())."""
    if signal.get("kind") != "protocol":
        return False
    return bool(ir_protocol.protocol(signal["protocol"], library).get("state"))


def lower(signal: dict, library=None) -> Signal:
    ir_signal.validate(signal)
    if signal["kind"] == "waveform":
        # a recording with sections is a press and the frame it repeats while held
        carrier = signal.get("carrier_hz")
        pulses, sections = list(signal["pulses_us"]), signal.get("sections") or {}
        intro = sections.get("intro_pulses", len(pulses))
        repeat = sections.get("repeat_pulses", 0)
        press = pulses[:intro]
        hold = pulses[intro:intro + repeat] or None
    elif signal["kind"] == "protocol":
        definition = ir_protocol.protocol(signal["protocol"], library)
        # A toggle (RC6, MCE, RECS80) is sent fixed at the protocol's first press, as the
        # 688 sent these before they kept their toggle: a signal is one fixed press and
        # hold, and nothing in it turns over between presses. Any other state is refused.
        # The design for a toggle that turns: harmony-688.md, "RC6 toggle".
        state = definition.get("state") or {}
        if any(entry.get("kind") != "toggle" or entry.get("advance", "press") != "press"
               for entry in state.values()):
            raise ValueError(f"protocol {signal['protocol']!r} keeps sender state other "
                             "than a toggle, which a Harmony 688 signal cannot follow")
        if definition["modulation"]["kind"] != "carrier":
            raise ValueError(f"protocol {signal['protocol']!r} is unmodulated")
        carrier = definition["modulation"]["carrier_hz"]
        first, state = ir_protocol.render_transmission(signal, phase="press", library=library)
        again, _state = ir_protocol.render_transmission(signal, phase="hold", state=state,
                                                        library=library)
        if first is None:
            raise ValueError(f"protocol {signal['protocol']!r} has an empty press")
        press = list(first["pulses_us"])
        hold = list(again["pulses_us"]) if again is not None else None
    else:
        raise ValueError("an opaque command has no portable IR meaning to lower")
    if not carrier:
        raise ValueError("a Harmony 688 signal needs a carrier")
    if carrier < LOWEST_CARRIER:
        raise ValueError(f"its carrier, {carrier:,.0f} Hz, is below the {LOWEST_CARRIER:,} Hz "
                         "a Harmony 688 can send")

    press, gap = _trailing_space(press)
    if hold is not None:
        # the hold set is played again and again: its first frame follows the press's gap,
        # and the rest of a longer gap of its own ends it, so repeats keep their period
        hold, hold_gap = _trailing_space(hold)
        hold = [-(gap or hold_gap)] + hold
        if gap and hold_gap > gap:
            hold.append(-(hold_gap - gap))
    return Signal(round(1e8 / carrier), words([-LEAD_US] + press),
                  words(hold) if hold else None)
