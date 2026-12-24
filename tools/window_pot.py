#!/usr/bin/env python3
"""Write the translation template of Afterglow's own window, from its source.

    python3 tools/window_pot.py            write src/afterglow/locale/afterglow.pot
    python3 tools/window_pot.py --count    say how many texts each file has

A text is marked where it is used (`afterglow/i18n.py`: tr, trn, trc, later), and this
reads the source for the marks - it does not run the window - and adds the texts the
remotes' profiles hold. A translator copies the template to `<language>.po`; Poedit and
the rest bring an older `.po` in step with a newer template themselves. A test fails when
the template is out of step with the source, so run this after changing a text.
"""

from __future__ import annotations

import ast
from collections import Counter
import io
from pathlib import Path
import re
import sys
import tokenize

SOURCE = Path(__file__).resolve().parent.parent / "src"
sys.path.insert(0, str(SOURCE))

from afterglow import (  # noqa: E402
    i18n, po, preferences, properties, remotes, vocabulary)

PACKAGE = SOURCE / "afterglow"
# each marker, and how many of its first arguments are texts
MARKERS = {"tr": 1, "later": 1, "trc": 2, "trn": 2}
NOTE = "# tr:"


class Unreadable(ValueError):
    """A mark the template cannot be made from."""


def _notes(source: str) -> dict[int, str]:
    """{line: note} of the `# tr:` comments; one over several lines is one note, found
    under its last."""
    notes, going = {}, None
    for token in tokenize.generate_tokens(io.StringIO(source).readline):
        if token.type != tokenize.COMMENT:
            continue
        line, text = token.start[0], token.string
        if text.startswith(NOTE):
            notes[line], going = text[len(NOTE):].strip(), line
        elif going is not None and line == going + 1 and not token.line[:token.start[1]].strip():
            notes[line], going = notes.pop(going) + " " + text.lstrip("# ").strip(), line
    return notes


def marked(source: str, name: str):
    """Each mark in `source`, as (context, text, plural or None, note)."""
    notes = _notes(source)
    calls = [node for node in ast.walk(ast.parse(source)) if isinstance(node, ast.Call)]
    for node in sorted(calls, key=lambda call: (call.lineno, call.col_offset)):
        if not (isinstance(node.func, ast.Name) and node.func.id in MARKERS):
            continue
        marker = node.func.id
        texts = [arg.value if isinstance(arg, ast.Constant) and isinstance(arg.value, str)
                 else None for arg in node.args[:MARKERS[marker]]]
        if marker == "trn" and len(node.args) == 2:       # one text, for one and many
            texts = [texts[0], texts[0]]
        if len(texts) < MARKERS[marker] or None in texts:
            raise Unreadable(f"{name}:{node.lineno}: {marker}() takes a text written out "
                             f"there, not a name or an f-string")
        note = notes.get(node.lineno - 1) or notes.get(node.lineno) or ""
        if marker == "trc":
            yield (*texts, None, note)
        else:
            yield (None, texts[0], texts[1] if marker == "trn" else None, note)


def sources() -> list[Path]:
    """The files that can say something in the window."""
    return sorted(PACKAGE.rglob("*.py"))


def _of_profile(profile):
    """The words of one profile the window shows, as (context, text, note)."""
    words = profile.vocabulary
    for label in profile.device_types.values():
        yield vocabulary.DEVICE_TYPE, label, ""
    for label, _identifier in profile.activity_types:
        yield vocabulary.ACTIVITY_TYPE, label, ""
    for label in (*(words.get("hard_key_labels") or {}).values(),
                  *(cell["label"] for cell in profile.hard_key_layout)):
        yield remotes.KEY_LABEL, label, ""
    for name, _code in profile.languages:
        yield remotes.LANGUAGE, name, ""
    yield None, profile.notes, f"about the {profile.model}, beside its name"
    yield None, profile.write_off, f"why Afterglow does not write to the {profile.model}"
    yield None, profile.not_answering, ""
    for text in profile.write_stopped.values():
        yield None, text, ""
    settings = profile.preference_definitions or {}
    yield None, settings.get("_note"), ""
    for definition in preferences.definitions(profile).values():
        yield None, definition["label"], "one of the remote's own settings"
        for label, _value in preferences.choices(definition) or ():
            yield None, label, "a choice of one of the remote's own settings"
    favourites = profile.interface.get("favourites") or {}
    if favourites.get("form"):
        yield None, favourites["form"], "what a remote's favourites are"
    for text in (favourites.get("notes") or {}).values():
        yield None, text, ""
    screens = profile.activity_screens or {}
    for text in (screens.get("corners") or {}).values():
        yield None, text, "a corner of the remote's screen"
    for tab in screens.get("tabs") or ():
        yield None, tab.get("required_note"), ""
    for measure in (profile.space or {}).get("measures") or ():
        yield None, measure.get("unit"), "what the space bar counts, after a number"
        yield None, measure.get("reason"), "why a configuration may not take more space"
    for scope in ("activity", "device"):
        for entry in properties.catalog(profile)[scope].values():
            for field in ("label", "description", "when_absent"):
                # a plain "true" is what the remote does; a sentence says it with a colon
                if entry.get(field) not in (None, "unknown"):
                    yield properties.CONTEXT, entry[field], ""


def from_profiles():
    """The words the remotes' profiles hold for the window, as `marked` gives them."""
    seen: dict = {}
    for profile in remotes.load_all():
        for context, text, note in _of_profile(profile):
            if text and re.search("[A-Za-z]{2}", str(text)):
                seen.setdefault((context or "", text), (context, text, None, note))
    return [seen[key] for key in sorted(seen)]


def messages() -> list[po.Message]:
    """The template's messages, each once: in the order of the files, notes and files of
    every place gathered."""
    found: dict = {}
    places = [(path.relative_to(PACKAGE).as_posix(),
               marked(path.read_text("utf-8"), path.name)) for path in sources()]
    for file, marks in [*places, ("library/remotes", from_profiles())]:
        for context, text, plural, note in marks:
            message = found.setdefault((context, text), po.Message(
                context, text, brace_format=bool(i18n.fields(text))))
            if plural is not None:
                if message.plural not in (None, plural):
                    raise Unreadable(f"{file}: {text!r} has two plurals")
                message.plural = plural
            if note and note not in message.comment.splitlines():
                message.comment = "\n".join(filter(None, (message.comment, note)))
            if file not in message.files:
                message.files += (file,)
    return list(found.values())


def template() -> str:
    return po.template(messages(), i18n.DOMAIN)


def main(argv: list[str]) -> int:
    if "--count" in argv:
        counted = Counter(file for message in messages() for file in message.files)
        for file, count in sorted(counted.items(), key=lambda pair: -pair[1]):
            print(f"{count:5} {file}")
        print(f"{len(messages()):5} texts, each once")
        return 0
    path = i18n.LOCALE_DIR / f"{i18n.DOMAIN}.pot"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(template(), "utf-8")
    print(f"wrote {len(messages())} messages to {path}")
    return 0


if __name__ == "__main__":
    if {"-h", "--help"} & set(sys.argv[1:]):        # says what it does, and does nothing
        print(__doc__)
        raise SystemExit(0)
    raise SystemExit(main(sys.argv[1:]))
