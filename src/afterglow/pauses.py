"""A pause, as a project says it and as a remote's lists carry it.

A project's pause is one step: "wait this long". On the remotes whose lists hold waits
(`0x7C`, the One, 800, 600/650/665/700 and 5xx), a wait holds back only the device it
names - the firmware counts it down against that device's queue (Danny Bloe's reading of
the firmware, harmony-explorations actions.md; measured on the 555's own firmware) - so
one pause is written as a wait for each device it must hold, one after another, all as
long (the builders' `_steps`). Logitech's sequences carry the same: a wait per activity
device.

An import reads such a run back as the one pause it is (`one_step_per_pause`).
"""
from __future__ import annotations


def one_step_per_pause(steps: list[list]) -> list[list]:
    """``steps`` (project steps) with each run of consecutive delays of the same length,
    each on a device the run has not named yet, read as one: the first, as long as each.
    Delays on one device one after another are already one step, added up (a pause past
    a wait's 10 seconds is split that way)."""
    out = []
    run = None                      # the devices of the pause being read
    for step in steps:
        if (step and step[0] == "delay" and run is not None and out[-1][0] == "delay"
                and step[2] == out[-1][2] and step[1] not in run):
            run.add(step[1])
            continue
        out.append(step)
        run = {step[1]} if step and step[0] == "delay" else None
    return out
