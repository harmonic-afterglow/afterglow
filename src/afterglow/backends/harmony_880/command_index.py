"""Read an 880's devices and commands: the GSPM family's index, and arch 8's records.

A record holds one group of three blocks, or two for a code with a toggle: what a press
sends once, what repeats while the key is down, and what follows when it is let go. The
remote plays the blocks one straight after the other, so what a block leaves open the
next one closes. Three shapes of Logitech's need that said for a portable signal, whose
sections are whole pairs of a mark and a space:

- a press with no silence before its first mark;
- a tail that opens with silence, after a press with nothing to repeat: the silence is
  the press's last space, a little longer;
- blocks that open with a space because the one before closed on a mark: the mark is
  moved to the block after it, and once more after the last, which plays the same.

Format reference: docs/harmony_880/image.md, docs/harmony_one/commands.md
"""
# ruff: noqa: F821 - share() brings the family's names into this module
from .._gspm import share

share(globals(), "command_index")

BACKEND = "harmony-880"
DEVICE_NAME = "Device {index}"
RECORD_CLASS = 1
# a once or held block ends in a space this short after its last one
CLOSING_US = 200


def _block(payload, absolute, *, closed):
    """A block's signed microseconds - a mark positive, a space negative, runs of either
    joined - and the words it is stored in. ``closed`` blocks lose the microsecond
    that ends them, which is the remote's signal to look at the key again."""
    offset = absolute - gspm.BASE
    if not 0 <= offset < len(payload):
        raise ValueError(f"a waveform at {absolute:#x} lies outside the image")
    words = []
    while True:
        if len(words) == MAX_WAVEFORM_WORDS or offset + 2 * len(words) + 2 > len(payload):
            raise ValueError(f"the waveform at {offset:#x} has no end")
        word = struct.unpack_from("<H", payload, offset + 2 * len(words))[0]
        if not word:
            break
        words.append(word)
    kept = words
    if closed and len(words) > 1 and not words[-1] & 0x8000 and words[-1] < CLOSING_US:
        kept = words[:-1]
    pulses = []
    for word in kept:
        pulse = word & 0x7FFF if word & 0x8000 else -word
        if pulses and (pulses[-1] > 0) == (pulse > 0):
            pulses[-1] += pulse
        else:
            pulses.append(pulse)
    return {"offset": offset, "entry_us": 0, "word_count": len(words) + 1,
            "pulses_us": pulses}


def _group(payload, pointers, offset):
    """One group's blocks as portable sections: ``press``, and ``hold`` and ``release``
    where it has them."""
    if not pointers[0]:
        raise ValueError(f"command record {offset:#x} has no press waveform")
    out = {name: _block(payload, absolute, closed=name != "release")
           for name, absolute in zip(("press", "hold", "release"), pointers) if absolute}
    press = out["press"]
    if not any(pulse > 0 for pulse in press["pulses_us"]):
        raise SilentCommand(f"command record {offset:#x} sends silence")
    if press["pulses_us"][0] < 0:
        press["entry_us"] = -press["pulses_us"].pop(0)
    if "hold" in out and not any(pulse > 0 for pulse in out["hold"]["pulses_us"]):
        del out["hold"]                      # repeats nothing
    hold, release = out.get("hold"), out.get("release")
    if release and release["pulses_us"][0] < 0:
        if hold or press["pulses_us"][-1] > 0:
            raise ValueError(f"command record {offset:#x} has a tail that opens with silence")
        press["pulses_us"][-1] += release["pulses_us"].pop(0)
        if not release["pulses_us"]:
            del out["release"]
    if hold and hold["pulses_us"][0] < 0:
        last = press["pulses_us"].pop()
        if release or last < 0 or hold["pulses_us"][-1] != last or not press["pulses_us"]:
            raise ValueError(f"command record {offset:#x} repeats from a space")
        hold["pulses_us"] = [last, *hold["pulses_us"][:-1]]
        out["release"] = {"offset": hold["offset"], "entry_us": 0, "word_count": 0,
                          "pulses_us": [last]}
    for name in ("press", "hold"):
        if name in out and (out[name]["pulses_us"][0] < 0 or out[name]["pulses_us"][-1] > 0):
            raise ValueError(f"command record {offset:#x}'s {name} is not whole pairs")
    return out


def _record(payload, offset):
    """The record whose own start is four bytes past ``offset``, as the family counts."""
    start = offset + 4
    if not 0 <= start <= len(payload) - 21:
        raise ValueError(f"command record {offset:#x} falls outside the image")
    period, half = _u24(payload, start + 1), _u24(payload, start + 4)
    groups = payload[start + 11]
    if payload[start + 7] != RECORD_CLASS or _u24(payload, start + 8) != gspm.BASE + start:
        raise ValueError(f"command record {offset:#x} does not name itself")
    if not period or half != period // 2:
        raise ValueError(f"command record {offset:#x} has inconsistent carrier fields")
    if groups not in (1, 2) or start + 12 + 9 * groups > len(payload):
        raise ValueError(f"command record {offset:#x} has {groups} groups of waveforms")
    waveforms = [_group(payload, [_u24(payload, start + 12 + 9 * group + 3 * part)
                                  for part in range(3)], offset)
                 for group in range(groups)]
    return {
        "record_offset": offset,
        "record_prefix": payload[offset:offset + 5].hex(),
        "carrier_period_ns": period,
        "carrier_half_period_ns": half,
        "carrier_hz": _carrier_hz(period),
        "waveform_mode": groups,
        "waveforms": waveforms[0],
        **({"alternate_waveforms": waveforms[1]} if groups == 2 else {}),
    }
