"""What the backends say alike: of a build in its log, and of what an import left out.

Each is a whole sentence in the window's language (`i18n`). What only one remote has to say
stays in its own backend, and so does a sentence whose English names the remote.
"""
from __future__ import annotations

from .i18n import tr, trn


# -- places in a project, as a sentence begins with them: "activity 'TV' key Menu: ..."

def in_activity(name: str) -> str:
    """`name` as it is to be shown, quotes and all."""
    return tr("activity {name}", name=name)


def key_of(place: str, key) -> str:
    return tr("{place} key {key}", place=place, key=key)


def button_of(place: str, name) -> str:
    return tr("{place} button {name}", place=place, name=repr(name))


def favourite_of(place: str, name) -> str:
    return tr("{place} favourite {name}", place=place, name=repr(name))


# -- what a project asks for and a build leaves out

def no_key(place: str, key) -> str:
    return tr("{place}: this remote has no key {key} to bind", place=place, key=repr(key))


def no_input(place: str, device, name) -> str:
    return tr("{place}: {device} has no input {input}", place=place, device=repr(device),
              input=repr(name))


def no_such_favourite(place: str, kind) -> str:
    # tr: {kind} is the favourite's kind as a project file has it, such as 'macro'
    return tr("{place}: a {kind} favourite is not one this remote can send", place=place,
              kind=repr(kind))


def no_such_step(place: str, kind) -> str:
    # tr: {kind} is the step's kind as a project file has it, such as 'number'
    return tr("{place}: a {kind} step is not something this remote can do", place=place,
              kind=repr(kind))


def delay_of_nothing(place: str, ms) -> str:
    return tr("{place}: a delay of {ms} ms names no device", place=place, ms=ms)


def no_digit(place: str, number, device, digit) -> str:
    return tr("{place} dials {number} on {device}, which has no {digit} key", place=place,
              number=number, device=repr(device), digit=digit)


def not_a_command(device, name) -> str:
    return tr("device {device} names {command}, which is not one of its commands",
              device=repr(device), command=repr(name))


def no_state(device, state: str, sequence: str) -> str:
    # tr: {sequence} is one of a device's lists of steps, by its English name
    return tr("device {device} sets {state} in {sequence}, which its states do not have",
              device=repr(device), state=state, sequence=sequence)


def no_logo(place: str, picture) -> str:
    return tr("{place}: no logo {picture}; its name is drawn instead", place=place,
              picture=repr(picture))


def no_icon(place: str, picture) -> str:
    return tr("{place}: no icon {picture}; the label is drawn alone", place=place,
              picture=repr(picture))


def words_in_english() -> str:
    return tr("the remote's own words are in English: there is no translation for the "
              "project's language yet")


def not_drawn_with(names) -> list[str]:
    """The files of a theme that no part of the remote is drawn with."""
    return [tr("the theme's {file} is not one of the files this remote is drawn with",
               file=name) for name in names]


# -- the lines of a build's log

def building(model: str, theme=None) -> str:
    if theme:
        return tr("Building for {model} with the theme {theme}", model=model,
                  theme=repr(theme))
    return tr("Building for {model}", model=model)


def with_theme(theme) -> str:
    return tr("With the theme {theme}", theme=repr(theme))


def warning(note: str) -> str:
    return tr("WARNING: {note}", note=note)


def wrote(path, size: int) -> str:
    return trn("Wrote {file} ({n:,} bytes)", size, file=path)


# -- what an import could not read

def unread_part(what: str) -> str:
    # tr: {what} is a part of the file's format and the error, in English
    return tr("could not read the image's {what}", what=what)


def unread_names(names, shown_as) -> str:
    return tr("these names have characters that could not be read (shown as {mark}): {names}. "
              "They build and can be renamed; please open an Issue in the Afterglow "
              "repository with this configuration so its letters can be learned",
              mark=repr(shown_as), names=", ".join(map(repr, names)))


def unread_steps(device: str, count: int) -> str:
    return trn("{device}: {n} power or input step sends a command that could not be read, and "
               "was left out",
               "{device}: {n} power or input steps send a command that could not be read, and "
               "were left out",
               count, device=device)


def help_placeholder(name) -> str:
    return tr("{name}: Logitech's help placeholder, a code no device answers to, was left out",
              name=repr(name))


def cannot_edit(counts: dict) -> str:
    """`counts` is {what: how many}, each in the window's language."""
    return tr("left out, because Afterglow cannot edit them yet: {things}",
              things=", ".join(f"{what} ({count})" for what, count in sorted(counts.items())))


def write_to(variable: str) -> str:
    # tr: something an import left out: a step that changes a value the remote keeps
    return tr("a write to {variable}", variable=variable)


def step_of_nothing() -> str:
    # tr: something an import left out
    return tr("a command or wait no device has")


def without_logos(count: int) -> str:
    return trn("{n} favourite was imported without its logo",
               "{n} favourites were imported without their logos",
               count)


# -- what a theme's own file says wrongly: {file} is assets.json or theme.json -----------------
def a_colour() -> str:
    return tr("red, green and blue, 0 to 255 each, as [255, 255, 255]")


def or_none(value: str) -> str:
    return tr("{value}, or null for none", value=value)


def true_or_false() -> str:
    return tr("true or false")


def pixels(least: int, most: int) -> str:
    return tr("a number of pixels, {least} to {most}", least=least, most=most)


def has_to_be(file: str, what: str, value: str) -> str:
    # tr: {what} is a name in the file; {value} "true or false", "a number of pixels, 1 to 16"
    return tr("{file}: {what} has to be {value}", file=file, what=what, value=value)


def text_has_to_be(file: str, key: str, text: str, value: str) -> str:
    # tr: {key} is "colour", "bold" and the like, as the file has them
    return tr("{file}: the {key} of the text {text} has to be {value}", file=file, key=key,
              text=repr(text), value=value)


def for_another_kind(file: str, schema) -> str:
    return tr("{file} is for another kind of remote ({schema})", file=file, schema=repr(schema))
