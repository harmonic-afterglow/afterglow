"""What an editor's Save leaves as it was: a part the person did not touch is written
back as it was loaded - its value, or its absence - and every key keeps the order the
file had. An untouched Save then leaves the project file as it was."""
from __future__ import annotations

import copy
import json


def ordered_like(new, old):
    """``new`` with each dict's keys in ``old``'s order, keys ``old`` lacks after them."""
    if not isinstance(new, dict):
        return new
    was = old if isinstance(old, dict) else {}
    order = [key for key in was if key in new] + [key for key in new if key not in was]
    return {key: ordered_like(new[key], was.get(key)) for key in order}


def _same(a, b) -> bool:
    return json.dumps(a, sort_keys=True, default=str) == json.dumps(b, sort_keys=True,
                                                                     default=str)


def as_opened(spec: dict, opened: dict | None, loaded: dict) -> dict:
    """``spec`` as an editor collected it on Save, with every key it still has as the
    editor had it when opened (``opened``, collected then) put back as ``loaded`` had it:
    the defaults an editor shows for what a spec leaves out, and the columns it fills in,
    are not written unless the person changed them. Without ``opened`` - the editor
    could not collect on opening - ``spec`` is only put in ``loaded``'s order."""
    loaded = loaded or {}
    out = dict(spec)
    if opened is not None:
        for key, value in spec.items():
            if key in opened and _same(value, opened[key]):
                if key in loaded:
                    out[key] = copy.deepcopy(loaded[key])
                else:
                    del out[key]
        # and what the editor leaves out whatever is done in it, which no page holds
        for key, value in loaded.items():
            if key not in spec and key not in opened:
                out[key] = copy.deepcopy(value)
    return ordered_like(out, loaded)
