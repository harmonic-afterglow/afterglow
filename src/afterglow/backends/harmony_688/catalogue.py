"""Every word a generated Harmony 688, 676 or 670 draws, and its translations.

A build draws words in two ways: as labels, in the configuration's own fonts (the Help
questions, the Activities list, the Sound and Picture pages' titles), and in pictures it
draws itself (the key maps, the welcome and the Off screen's two pictures). All of them are
named here: a stable key (the gettext context), the English, and a note telling a
translator where it is drawn and how much room it has, since they cannot see the screen.
`locale/harmony-688.pot` is written from this list (tools/harmony_688_pot.py) and
`locale/<language>.po` answers it; English is a catalogue like the others (`en.po`), so its
wording is edited the same way, and the text here is only what stands when a catalogue
gives none. A build asks for words through `Words`, which falls back to the English for
anything a catalogue leaves untranslated, fuzzy or missing, so a partial translation still
builds.

Device, activity and command names are the project's own and are drawn as typed.

Format reference: docs/harmony_688/platform.md
"""
from __future__ import annotations

from pathlib import Path

from ... import po
from . import keys

DOMAIN = "harmony-688"
LOCALE_DIR = Path(__file__).resolve().parent / "locale"

# The project's language setting (settings.locale) uses Logitech's codes, which the other
# remotes' builders read too; a catalogue is named by its gettext language.
LOCALES = {"enu": "en", "esp": "es", "rus": "ru", "deu": "de", "nld": "nl", "dan": "da",
           "fin": "fi", "ita": "it", "sve": "sv", "fra": "fr", "bgr": "bg"}

WIDTH = "84 pixels"
QUESTION = (f"a Help question, bold, wrapped between its words into four lines of {WIDTH} "
            "at most; a line it is wrapped onto starts with a space, as Logitech's did. "
            "A line break is kept as one")
PICTURE = f"drawn in a picture, {WIDTH} a line"
TOUR = (f"A page of the welcome, drawn as a picture: wrapped between its words into five "
        f"lines of {WIDTH} at most")


def _messages() -> list[po.Message]:
    out = [
        po.Message("help.now-off", "Now is the {device} off?",
                   "The Off key's Help asks again after turning a device off; {device} is "
                   "its name, kept on one line: " + QUESTION, brace_format=True),
        po.Message("help.is-off", "Is the {device} off?",
                   "The Off key's Help asks about each device: " + QUESTION,
                   brace_format=True),
        po.Message("help.now-on", "Now is the {device} on?",
                   "An activity's Help asks again after turning a device on: " + QUESTION,
                   brace_format=True),
        po.Message("help.is-on", "Is the {device} on?",
                   "An activity's Help asks about each device it turns on: " + QUESTION,
                   brace_format=True),
        po.Message("help.now-input", "Now is the {device} set to {input}?",
                   "An activity's Help asks again after sending an input; {input} is its "
                   "name: " + QUESTION, brace_format=True),
        po.Message("help.is-input", "Is the {device} set to {input}?",
                   "An activity's Help asks about each input it sets: " + QUESTION,
                   brace_format=True),
        po.Message("help.fixed", "Did that Fix the\n Problem?",
                   "Help asks after each answer No: " + QUESTION),
        po.Message("answer.yes", "Yes", "An answer, beside the left screen keys; about 40 "
                   "pixels"),
        po.Message("answer.no", "No", "An answer, beside the right screen keys; about 40 "
                   "pixels"),
        po.Message("activities.title", "Choose Activity:",
                   f"The Activities list, its title, centred; {WIDTH}"),
        po.Message("activities.more", '("Next" for more)',
                   f"The Activities list, under its title: the Next key shows more; {WIDTH}"),
        po.Message("favorites.title", "Favorites:",
                   f"An activity's Favorites list, which Media shows: its heading, from "
                   f"the left, when some favorite is not a channel; {WIDTH}"),
        po.Message("favorites.channels", "Fav. Channels:",
                   f"An activity's Favorites list, which Media shows: its heading, from "
                   f"the left, when every favorite is a channel - the 659's own words; "
                   f"{WIDTH}"),
        po.Message("page.sound-mode", "(Sound Mode)",
                   f"A device's Sound page, under its name; {WIDTH}"),
        po.Message("page.picture-mode", "(Picture Mode)",
                   f"A device's Picture page, under its name; {WIDTH}"),
        po.Message("layout.sound", "Sound",
                   f"An activity's Sound page, its title, above the activity's name; {WIDTH}"),
        po.Message("layout.picture", "Picture",
                   f"An activity's Picture page, its title, above the activity's name; "
                   f"{WIDTH}"),
        po.Message("keymap.button", "Button:",
                   "A key map, which Help held shows: bold, above the key's name; " + PICTURE),
        po.Message("keymap.action", "Action:",
                   "A key map: bold, above what the key does; " + PICTURE),
        po.Message("keymap.ir", "IR: {command}",
                   "A key map: the key sends this command; {command} is its name; "
                   + PICTURE + ", then cut", brace_format=True),
        po.Message("keymap.sequence", "Sequence",
                   "A key map: the key runs several steps; " + PICTURE),
        po.Message("keymap.exit", "-Exit",
                   "A key map, bottom left, bold: any key goes back; " + PICTURE),
        po.Message("off.next", 'Press "Next"\nfor instructions',
                   "The Off screen, under the Harmony logo, against the right: two lines "
                   f"at most, {WIDTH} each"),
        po.Message("off.more", "Press an Activity\nButton to start.\n\nPress More "
                   "Activities\nfor a complete list.",
                   "The Off screen after Next: each paragraph wrapped between its words, a "
                   f"blank line between them; six lines at most, {WIDTH} each"),
        po.Message("tour.welcome", "Welcome to your Harmony Remote.",
                   TOUR + "; the first page after the remote turns off"),
        po.Message("tour.off-help", "The Harmony thinks all your devices are off. If any "
                   "are still on, press Help now.", TOUR + "; after the welcome"),
        po.Message("tour.set-up", "The Harmony has now set up your system for this activity.",
                   TOUR + "; the first page after an activity starts"),
        po.Message("tour.set-up-help", "If any devices are not set up correctly, press Help "
                   "now.", TOUR + "; after it"),
        po.Message("tour.hidden", "To hide this help for good, turn off the welcome in "
                   "Afterglow.", TOUR + "; after the help is hidden"),
        po.Message("tour.next", 'Press "Next"...',
                   "Under a welcome page, against the right: the Next key goes on; " + PICTURE),
        po.Message("tour.hide", "Do you want\n to hide this help?",
                   "Asked after the welcome's last page, above Yes and No: " + QUESTION),
    ]
    buttons = dict.fromkeys(button for keypad in keys.KEYPADS.values()
                            for _code, button, _name in keypad.device_keys)
    out += [po.Message(f"key.{button}", button,
                       "A key's name on a key map, under 'Button:'; " + PICTURE)
            for button in buttons if not button.isdigit()]
    return out


MESSAGES = _messages()
_ENGLISH = {message.context: message for message in MESSAGES}


class Words:
    """The words of one language, each asked for by its key; the English where the
    language's catalogue has nothing for it."""

    def __init__(self, catalogue: po.Catalogue | None = None, language: str = "en"):
        self.catalogue = catalogue
        self.language = language

    def _text(self, key: str) -> str:
        message = _ENGLISH[key]
        found = self.catalogue.get(key, message.text) if self.catalogue else None
        return found if found is not None else message.text

    def __call__(self, key: str, **values) -> str:
        message = _ENGLISH[key]
        text = self._text(key)
        if not message.brace_format:
            return text
        try:
            return text.format(**values)
        except (KeyError, IndexError, ValueError) as exc:
            # a translation's misspelt {field}: the English, and a word in the log naming
            # the message, rather than a build stopped with a bare KeyError
            import logging
            logging.getLogger("afterglow").warning(
                "%s.po, message %s: %r does not fit (%s); English used", self.language,
                key, text, exc)
            return message.text.format(**values)

    def tokens(self, key: str, **values) -> list[list[str]]:
        """A question's words to wrap, line by line as it breaks. A value filled in
        breaks at its own spaces, as Logitech's break a device's name, and nothing in it
        is read as a field."""
        text = self._text(key)
        try:
            text.format(**values)
        except (KeyError, IndexError, ValueError):
            text = _ENGLISH[key].text
        held = {f"\0{n}\0": str(value) for n, value in enumerate(values.values())}
        text = text.format(**{name: place for name, place in zip(values, held)})
        out = []
        for line in text.split("\n"):
            words = [word for word in line.split(" ") if word]
            for place, value in held.items():
                words = [part for word in words
                         for part in word.replace(place, value).split(" ") if part]
            if words and line.startswith(" "):
                words[0] = " " + words[0]
            out.append(words)
        return out

    def is_english(self, key: str) -> bool:
        return self._text(key) == _ENGLISH[key].text


ENGLISH = Words()            # the catalogue's own text; a build reads en.po (load)


def translations() -> list[str]:
    """Every language a catalogue here translates into, by its gettext code; English is
    the base every build falls back to, so it is not one of them."""
    return sorted(path.stem for path in LOCALE_DIR.glob("*.po") if path.stem != "en")


def load(language: str | None, directory: Path | None = None) -> Words:
    """The words for ``language`` - a gettext code (``fi``) or the project's Logitech
    code (``fin``) - from its catalogue; English when there is none."""
    language = LOCALES.get(language, language) if language else "en"
    folder = LOCALE_DIR if directory is None else Path(directory)
    path = folder / f"{language}.po"
    if not path.is_file():
        language, path = "en", folder / "en.po"
    if not path.is_file():
        return Words(language="en")
    try:
        return Words(po.parse(path.read_text("utf-8")), language)
    except ValueError as exc:
        raise ValueError(f"{path}: {exc}") from exc


def every_language() -> list[Words]:
    """English and each translation, for reading a configuration back."""
    return [load("en"), *(load(code) for code in translations())]


def for_project(project: dict) -> Words:
    """The words a project's build draws: its language, or English (en.po)."""
    return load((project.get("settings") or {}).get("locale"))


def template() -> str:
    return po.template(MESSAGES, DOMAIN)


def english_catalogue(existing: str | None = None) -> str:
    """`en.po`: every message, its English kept from ``existing`` where that has one, the
    catalogue's text for anything new; messages no longer drawn are dropped."""
    previous = po.parse(existing) if existing else po.Catalogue()

    def answers(message):
        forms = previous.messages.get((message.context, message.text))
        if forms and all(forms):
            return forms
        return [message.text]
    return po.template(MESSAGES, DOMAIN, answers, "en")
