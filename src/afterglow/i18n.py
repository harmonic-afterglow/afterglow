"""The words of Afterglow's own window, in the language it is shown in.

The window's language is not the remote's: what a remote draws is chosen per project on
Remote Settings and translated by its backend's catalogue. This is the program on the
computer - its menus, pages, questions and problem texts - and is one choice for the
person at it, whichever project is open.

English is written where it is used, and is what the translator sees:

    tr("Add Device")                                  a text
    tr("Remove '{device}'?", device=label)            with something put in
    trn("{n} command", "{n} commands", count)         with a number; {n} is the number
    trn("{n} key(s)", count)                          where the English is the same
    trc("a button", "Open")                           the same English, two meanings
    later("Not saved yet")                            a text in a table, made at import;
    translated(TABLE[key])                            translated when it is shown
    # tr: about 12 letters fit                        a note for the translator, on the
                                                      line above

A text is a whole sentence, never one put together from pieces: languages differ in order
and in endings. Only a literal can be marked, since `tools/window_pot.py` reads the source
for the list a translator works from (`locale/afterglow.pot`); see `locale/README.md`.

Text that is stored, compared or looked up is not marked: a project file, a command's name
and the log are the same in every language. Without a translation, and for whatever one
lacks, the English stands.

Nothing here needs Qt: a build and the command line say problems too. `gui/language.py`
chooses the language and hands its catalogue to `use`.
"""
from __future__ import annotations

from functools import lru_cache
import logging
from pathlib import Path
import re
from string import Formatter

from . import paths, po

DOMAIN = "afterglow"
LOCALE_DIR = Path(__file__).resolve().parent / "locale"
# where a translator tries a catalogue in an installed Afterglow, in Documents/Afterglow
OWN_FOLDER = "Translations"
ENGLISH = "en"
_CODE = re.compile(r"[a-z]{2,3}(_[A-Za-z0-9]{2,8})*")
LOG = logging.getLogger("afterglow")

_catalogue: po.Catalogue | None = None


@lru_cache(maxsize=None)
def fields(text: str) -> frozenset | None:
    """The names a text puts in; None if its braces are not placeholders."""
    try:
        return frozenset(name for _t, name, _s, _c in Formatter().parse(text)
                         if name is not None)
    except ValueError:
        return None


def _filled(english: str, found: str | None, values: dict) -> str:
    """The translation with `values` put in, or the English: for a text not translated,
    and for one whose placeholders are not the English's, which would show braces or stop
    the window."""
    if found and (not values or fields(found) == fields(english)):
        return found.format(**values) if values else found
    return english.format(**values) if values else english


def _found(context: str | None, text: str, n: int | None = None) -> str | None:
    return _catalogue.get(context, text, n) if _catalogue is not None else None


def tr(text: str, /, **values) -> str:
    """`text` in the window's language, with `values` in its {placeholders}."""
    return _filled(text, _found(None, text), values)


def trc(context: str, text: str, /, **values) -> str:
    """`tr`, for a text whose English stands for more than one thing: `context` says
    which, and the translator sees it."""
    return _filled(text, _found(context, text), values)


def trn(one: str, many, n: int | None = None, /, **values) -> str:
    """A text about `n` things, by the plural rules of the window's language. With one
    text, trn(text, n), the English says one and many alike - "{n} key(s)"."""
    if n is None:
        many, n = one, many
    english = one if n == 1 else many
    found = _found(None, one, n)
    if found and fields(found) not in (fields(one), fields(many)):
        found = None
    return (found or english).format(n=n, **values)


def later(text: str, /) -> str:
    """Marks a text that a table holds: it stays English there and `translated` translates it,
    since a table made at import does not know the language."""
    return text


def translated(text: str, context: str | None = None, /, **values) -> str:
    """A text marked with `later`, or one the profiles hold (`context` says what it is),
    translated now."""
    return _filled(text, _found(context, text), values)


# which languages there are
def folders() -> list[Path]:
    """Where catalogues are looked for, the person's own first."""
    return [paths.app_dir() / OWN_FOLDER, LOCALE_DIR]


def translations() -> dict[str, Path]:
    """{gettext code: catalogue} of every language but English, which is in the code."""
    found: dict[str, Path] = {}
    for folder in reversed(folders()):
        if folder.is_dir():
            found.update({path.stem: path for path in folder.glob("*.po")
                          if _CODE.fullmatch(path.stem) and path.stem != ENGLISH})
    return dict(sorted(found.items()))


def best(wanted) -> str:
    """The first of `wanted` - codes in the order the system prefers them, "pt-BR" or
    "pt_BR" - there is a translation for, or for its language without the country.
    English counts as one: someone who reads it first is shown it."""
    have = {code.lower(): code for code in (ENGLISH, *translations())}
    for code in wanted:
        parts = str(code).replace("-", "_").lower().split("_")
        while parts:
            if "_".join(parts) in have:
                return have["_".join(parts)]
            parts.pop()
    return ENGLISH


def load(code: str) -> po.Catalogue | None:
    """The catalogue of `code`, or None: English, no such language, or a file that cannot
    be read, which is logged and must not keep the window from opening."""
    path = translations().get(code)
    if path is None:
        return None
    try:
        return po.parse(path.read_text("utf-8"))
    except (OSError, ValueError) as exc:
        LOG.warning("the window stays in English: %s: %s", path, exc)
        return None


def use(catalogue: po.Catalogue | None) -> None:
    """Show what is drawn from now on in `catalogue`'s language; None is English. Called
    once at start: a window already drawn keeps its words."""
    global _catalogue
    _catalogue = catalogue
