"""Made-up languages to test the window with; none ships.

    python3 tests/pseudo_language.py FOLDER      write qpl.po and qpc.po there

`qpl` is English in accented letters, about 40% longer and in brackets: a text without
them was never marked for translation, and one without its closing bracket is cut off.
`qpc` is the same in Cyrillic letters, with Bulgarian's plural rule. Put in the
Translations folder of a scratch AFTERGLOW_HOME, they can be chosen in the real window.
"""
from __future__ import annotations

from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parent.parent
for _folder in (ROOT / "src", ROOT / "tools"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

from afterglow import po  # noqa: E402

ACCENTED = str.maketrans("AaCcDdEeIiNnOoSsUuYyZz", "ÅåÇçĎďÉéÎîÑñÖöŠšÛûÝýŽž")
CYRILLIC = str.maketrans("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz",
                         "АБЦДЕФГХИЙКЛМНОПЯРСТУВШЖЪЗабцдефгхийклмнопярстувшжъз")
FILL = ("ein", "zwei", "drei", "vier", "fuenf", "sechs", "sieben", "acht", "neun", "zehn")
# a placeholder, a tag, a line break and a menu's path keep their form
KEPT = re.compile(r"(\{[^}]*\}|<[^>]+>|&\w+;|\n)")


def _letters(text: str, table) -> str:
    return "".join(part if KEPT.fullmatch(part) else part.translate(table)
                   for part in KEPT.split(text))


def longer(text: str) -> str:
    wanted, extra, at = max(2, round(len(text) * 0.4)), "", 0
    while len(extra) < wanted:
        extra += " " + FILL[at % len(FILL)]
        at += 1
    return f"[{_letters(text, ACCENTED)}{extra[:wanted].rstrip()}]"


def cyrillic(text: str) -> str:
    return f"[{_letters(text, CYRILLIC)}]"


LANGUAGES = {"qpl": longer, "qpc": cyrillic}


def source(code: str) -> str:
    """The .po file of a made-up language, from the template's messages."""
    import window_pot
    say = LANGUAGES[code]
    return po.template(window_pot.messages(), "afterglow", lambda message: [
        say(message.text), say(message.plural or message.text)], code)


def catalogue(code: str) -> po.Catalogue:
    return po.parse(source(code))


if __name__ == "__main__":
    target = Path(sys.argv[1])
    target.mkdir(parents=True, exist_ok=True)
    for name in LANGUAGES:
        (target / f"{name}.po").write_text(source(name), "utf-8")
        print(target / f"{name}.po")
