"""Words on a Harmony 1000: the translations, and lines laid out as the remote draws them."""
from pathlib import Path

import pytest

from afterglow import backends, po, remotes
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


def _translated(tmp_path, monkeypatch, code, answers):
    from afterglow.backends.harmony_1000 import generate
    from test_harmony_1000_generate import SCAFFOLD, project
    if not (tmp_path / "en.po").is_file():
        (tmp_path / "en.po").write_bytes((catalogue.LOCALE_DIR / "en.po").read_bytes())
        monkeypatch.setattr(catalogue, "LOCALE_DIR", tmp_path)
    (tmp_path / f"{code}.po").write_text(
        po.template(catalogue.MESSAGES, catalogue.DOMAIN, answers, code), "utf-8")
    built, skipped = generate.build(project(code), directory=SCAFFOLD)
    drawn = set()
    configuration = config.read(built)
    for name in configuration.menus():
        for value in M.walk(configuration.menu(name)):
            for part in value.data:
                drawn |= {str(part.values[key]) for key in ("m_wholeText", "m_format")
                          if part.values.get(key) is not None}
    return drawn, skipped


def test_the_scaffolds_labels_name_their_words_and_hold_no_text_of_their_own():
    """As tools/harmony_1000_scaffold.py leaves them: a build lays the words out."""
    from afterglow.backends.harmony_1000 import jser
    from test_harmony_1000_generate import SCAFFOLD
    held = [f"{path.stem}: {values['m_wholeText']}"
            for path in sorted((SCAFFOLD / "templates" / "menu").glob("*.bin"))
            for root in jser.read(path.read_bytes()) for value in M.walk(root)
            if value.classname.endswith("FontRenderImp")
            and str((values := value.values()).get("m_wholeText")).startswith(catalogue.MARK)
            and any(str(line) for line in values["m_Text"].items)]
    assert held == []


def test_every_word_drawn_that_is_not_a_projects_is_the_catalogues(tmp_path, monkeypatch):
    """In a language of one letter, what is left in other letters is a name."""
    import json
    import re

    from test_harmony_1000_generate import project
    drawn, _skipped = _translated(tmp_path, monkeypatch, "xx", lambda message: [
        re.sub(r"[A-Za-z]", "\u0436", message.text)])
    names = json.dumps(project("xx"))
    left = {word for text in drawn for word in re.findall("[A-Za-z]+", text)}
    assert left and [word for word in left if word not in names] == []
    assert {"10\u0436", "60\u0436"} <= drawn          # the ends of the backlight's slider


def test_a_catalogue_in_the_folder_is_a_language_and_its_missing_letters_are_said(
        tmp_path, monkeypatch):
    drawn, skipped = _translated(tmp_path, monkeypatch, "el", lambda message: [
        {"devices.title": "\u03a3", "pages.format": "%# \u03b1 %$"}.get(message.context, "")])
    assert "el" in backends.translations(remotes.get("harmony-1000"))
    assert "\u03a3" in drawn and "Slideshow" in drawn       # the rest stays English
    said = [line for line in skipped if "the remote's font has no" in line]
    assert len(said) == len(set(said)) == 2


def test_a_language_with_no_translation_is_said():
    assert catalogue.load("ptg").language == "pt"           # as a 900's project names it
    for asked, fell_back in (("deu", True), ("xx", True), ("enu", False), ("en_GB", False),
                             ("ptg", False), (None, False)):
        assert catalogue.fell_back({"settings": {"locale": asked}}) is fell_back, asked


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
