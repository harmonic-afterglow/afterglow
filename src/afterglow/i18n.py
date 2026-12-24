"""The words of Afterglow's own window, in the language it is shown in.

The window's language is not the remote's: what a remote draws is chosen per project on
Remote Settings and translated by its backend's catalogue. This is the program on the
computer - its menus, pages, questions and problem texts - and is one choice for the
person at it, whichever project is open.

English is written where it is used, and is what the translator sees:

    tr("Add Device")                                  a text
    tr("Remove '{device}'?", device=label)            with something put in
    trn("{n} command", "{n} commands", count)         with a number; {n} is the number
    trn("and {n} more", count)                        where the English is the same
    trc("a button", "Open")                           the same English, two meanings
    later("Not saved yet")                            a text in a table, made at import;
    translated(TABLE[key])                            translated when it is shown
    listed(names), either(names)                      "A, B and C", "A, B or C"
    # tr: about 12 letters fit                        a note for the translator, on the
                                                      line above

A text is a whole sentence, never one put together from pieces: languages differ in order
and in endings. Only a literal can be marked, since `tools/window_pot.py` reads the source
for the list a translator works from (`locale/afterglow.pot`); see `locale/README.md`.

Text that is stored, compared or looked up is not marked: a project file, a command's name
and the log are the same in every language. A line that is both shown and logged is marked,
and the log puts it back in English (`in_english`). Without a translation, and for whatever
one lacks, the English stands.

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
_source: Path | None = None                # the file it was read from
_english: dict[str, str] = {}              # {what was shown: the same in English}
REMEMBERED = 5000


@lru_cache(maxsize=None)
def fields(text: str) -> frozenset | None:
    """The names a text puts in; None if its braces are not placeholders."""
    try:
        return frozenset(name for _t, name, _s, _c in Formatter().parse(text)
                         if name is not None)
    except ValueError:
        return None


def _filled(english: str, found: str | None, values: dict, same=None) -> str:
    """The translation with `values` put in, or the English: for a text not translated,
    and for one that cannot be filled in as the English is - other placeholders, or a
    format its value does not take - which would show braces or stop the window."""
    plain = english.format(**values) if values else english
    said = plain
    if found and not values:
        said = found
    elif found and fields(found) in (same or (fields(english),)):
        try:
            said = found.format(**values)
        except Exception as exc:                 # whatever a wrong format can raise
            LOG.warning("a translation cannot be filled in: %r: %s", found, exc)
    if _catalogue is not None:
        _remember(said, english, values)
    return said


def _remember(said: str, english: str, values: dict) -> None:
    """Keep what `said` is in English, for the log. Not a single word: one in a log line
    may as well be a name the person gave something."""
    if values:
        english = english.format(**{name: in_english(value) if isinstance(value, str)
                                    else value for name, value in values.items()})
    if said == english or " " not in english.strip():
        return
    _english.pop(said, None)
    _english[said] = english
    if len(_english) > REMEMBERED:
        del _english[next(iter(_english))]


def in_english(text: str) -> str:
    """`text` with every text shown lately in the window's language as the English has it.
    The log and a problem report are read by whoever helps, so they are always English
    (`applog`); nothing that writes a line there has to think of it."""
    if not _english or not text:
        return text
    if text in _english:
        return _english[text]
    for said in sorted((said for said in list(_english) if said in text), key=len, reverse=True):
        text = text.replace(said, _english[said])
    return text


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
    text, trn(text, n), the English says one and many alike - "and {n} more"."""
    if n is None:
        many, n = one, many
    return _filled(one if n == 1 else many, _found(None, one, n), {"n": n, **values},
                   (fields(one), fields(many)))


def later(text: str, /) -> str:
    """Marks a text that a table holds: it stays English there and `translated` translates it,
    since a table made at import does not know the language."""
    return text


def translated(text: str, context: str | None = None, /, **values) -> str:
    """A text marked with `later`, or one the profiles hold (`context` says what it is),
    translated now."""
    if not text:
        return text                  # an empty one is a catalogue's own header
    return _filled(text, _found(context, text), values)


def listed(names) -> str:
    """Names one after another: "A", "A and B", "A, B and C"."""
    *others, last = names
    return tr("{others} and {last}", others=", ".join(others), last=last) if others else last


def either(names) -> str:
    """A choice of names: "A", "A or B", "A, B or C"."""
    *others, last = names
    return tr("{others} or {last}", others=", ".join(others), last=last) if others else last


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
    return read(path) if path is not None else None


def read(path) -> po.Catalogue | None:
    """The catalogue in the file `path`; None, logged, where it cannot be read."""
    global _source
    try:
        found = po.parse(Path(path).read_text("utf-8"))
        _source = Path(path)
        return found
    except (OSError, ValueError) as exc:
        LOG.warning("the window stays in English: %s: %s", path, exc)
        return None


def source() -> Path | None:
    """The file the language shown was read from; None in English. For the part of
    Afterglow that runs on its own, as administrator, and says what it did."""
    return _source if _catalogue is not None else None


def use(catalogue: po.Catalogue | None) -> None:
    """Show what is drawn from now on in `catalogue`'s language; None is English. Called
    once at start: a window already drawn keeps its words."""
    global _catalogue
    _catalogue = catalogue
    _english.clear()
