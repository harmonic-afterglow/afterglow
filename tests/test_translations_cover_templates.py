"""Every translation of a remote's words covers its template: a message a translation
lacks is drawn in English on a remote set to that language. The gaps known today are
listed, so a new one fails here and a filled one asks to be taken off the list."""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from afterglow import po

BACKENDS = Path(__file__).resolve().parents[1] / "src" / "afterglow" / "backends"
TEMPLATES = sorted(BACKENDS.glob("*/locale/*.pot"))

# (backend, language): messages the translation does not have yet - each waits on its
# translator, not on code.
KNOWN_GAPS = {
    ("harmony_one", "fr"): 2, ("harmony_one", "bg"): 2,
    ("harmony_800", "fr"): 2, ("harmony_800", "bg"): 2,
}


def _messages(path: Path) -> set:
    return set(po.parse(path.read_text("utf-8")).messages)


def _template_messages(path: Path) -> set:
    """A template's (context, message) keys. Its translations are empty, which the
    parser leaves out, so each is filled with a placeholder first."""
    text = re.sub(r'^(msgstr(\[\d+\])?) ""$', r'\1 "x"', path.read_text("utf-8"),
                  flags=re.MULTILINE)
    return set(po.parse(text).messages)


@pytest.mark.parametrize("template", TEMPLATES, ids=lambda path: path.parent.parent.name)
def test_every_translation_covers_its_template(template):
    wanted = _template_messages(template)
    assert wanted, f"{template} lists no messages"
    backend = template.parent.parent.name
    for catalogue in sorted(template.parent.glob("*.po")):
        language = catalogue.stem
        if language == "en":
            continue
        missing = wanted - _messages(catalogue)
        known = KNOWN_GAPS.get((backend, language), 0)
        assert len(missing) <= known, (
            f"{backend} {language}.po lacks {sorted(m for _c, m in missing)[:5]}")
        assert len(missing) == known, (
            f"{backend} {language}.po fills a known gap: lower KNOWN_GAPS to {len(missing)}")
