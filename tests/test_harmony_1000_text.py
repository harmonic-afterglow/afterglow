"""Words on a Harmony 1000: the translations, and lines laid out as the remote draws them."""
from pathlib import Path

import pytest

from afterglow import po
from afterglow.backends.harmony_1000 import catalogue, config, text
from afterglow.backends.harmony_1000 import model as M

ROOT = Path(__file__).resolve().parent.parent
METRICS = text.Metrics.load(ROOT / "src" / "afterglow" / "scaffolds" / "harmony-1000"
                            / "metrics.json")
CONFIGS = sorted((ROOT / "configs" / "1000").glob("*/Config.EzHex"))


def test_the_template_and_english_are_in_step_with_the_catalogue():
    """Run tools/harmony_1000_pot.py after changing a message."""
    assert (catalogue.LOCALE_DIR / "harmony-1000.pot").read_text("utf-8") == \
        catalogue.template()
    english = (catalogue.LOCALE_DIR / "en.po").read_text("utf-8")
    assert catalogue.english_catalogue(english) == english


def test_portuguese_translates_every_message_with_the_counter_kept():
    words = catalogue.load("pt_PT")
    assert words.language == "pt"
    parsed = po.parse((catalogue.LOCALE_DIR / "pt.po").read_text("utf-8"))
    for message in catalogue.MESSAGES:
        assert parsed.get(message.context, message.text), message.context
    assert "%#" in words("pages.format") and "%$" in words("pages.format")
    assert not METRICS.missing("".join(words(m.context) for m in catalogue.MESSAGES))
    assert catalogue.load("xx")("devices.title") == "Devices"


def test_a_label_breaks_where_logitech_breaks_it():
    assert text.pieces("InputHdmi1 Next") == [("Input", ""), ("Hdmi", ""), ("1", ""),
                                               ("Next", " ")]

    def width(s):
        return METRICS.width(s, 11, True)
    assert text.wrap("Entrada de DVD", 59, 3, width) == ["Entrada", "de DVD"]
    assert text.wrap("Teletexto", 30, 3, width)[0].endswith("..")
    assert text.wrap("Line one\nLine two", 200, 3, width) == ["Line one", "Line two"]


def test_a_tile_stacks_its_lines_up_from_the_bottom():
    lines, xs, ys = text.layout(METRICS, "Game Console", text.Box(11, 0, 68, 73), 12, True,
                                text.BOTTOM_UP)
    # as Logitech's server stores a tile: last line first, on the box's bottom edge
    assert (lines, ys) == (["Console", "Game"], [73, 61])
    lines, _xs, ys = text.layout(METRICS, "Entrada RGB", text.Box(5, 1, 61, 37), 11, True)
    assert (lines, ys) == (["Entrada", "RGB"], [19, 30])


@pytest.mark.skipif(not CONFIGS, reason="no Harmony 1000 configuration in configs/1000")
def test_most_of_a_real_configurations_labels_come_out_as_logitech_laid_them_out():
    """Logitech's server's own layout code is not known; these rules give the same lines
    at the same heights for all but its Remote Assistant prompts, whose first line is a
    second font."""
    same = total = 0
    configuration = config.read(CONFIGS[0])
    for name in configuration.menus():
        if "tutorial" in name:
            continue
        for value in M.walk(configuration.menu(name)):
            if not value.classname.endswith("FontRenderImp"):
                continue
            render = value.values()
            if not render.get("m_wholeText") or render.get("m_TextOffsets") is None:
                continue
            box = render["m_TextOffsets"].values()
            font = render["m_font"].items[0].values()
            want = ([str(t) for t in render["m_Text"].items], list(render["m_textLineY"].items))
            total += 1
            same += any(
                (got[0], got[2]) == want for got in (
                    text.layout(METRICS, str(render["m_wholeText"]),
                                text.Box(box["x"], box["y"], box["width"], box["height"]),
                                font["size"], bool(font["style"] & 1), place)
                    for place in (text.CENTRE, text.TOP, text.BOTTOM_UP)))
    assert total > 1000 and same / total > 0.93
