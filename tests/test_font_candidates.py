"""A One or 800 font carries only the characters it draws, found by a first build over
candidates. A favourite without a logo, an input Help asks about and (on the One) a
device's screen-button label were not candidates, so a letter only they used stopped the
build with "this font cannot draw"."""
from __future__ import annotations

import contextlib
import io

import pytest

import projects


@pytest.mark.parametrize("remote, module", [("harmony-one", "harmony_one"),
                                            ("harmony-800", "harmony_800")])
@pytest.mark.parametrize("case", ["favourite", "input", "screen button"])
def test_a_letter_only_one_name_uses_is_drawn(remote, module, case):
    import importlib
    generate = importlib.import_module(f"afterglow.backends.{module}.generate")
    project = projects.project_for(remote, None)
    watch = project["activities"][0]
    tv = project["devices"][0]
    if case == "favourite":
        watch["image_buttons"] = [["Ñandú TV", "channel", 101, None]]
    elif case == "input":
        tv["inputs"][0][0] = "Vidéo ½"
        watch["enter"][0][2] = "Vidéo ½"
    else:
        tv["screen_buttons"] = [["VolumeUp", "Lautstärke"]]
    with contextlib.redirect_stdout(io.StringIO()):
        generate.build(project)
