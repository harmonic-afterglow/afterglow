"""Every word a generated configuration of the Harmony 880's family draws, and its
translations.

Each text has a stable key (the gettext context), its English, and a note telling a
translator where it is drawn and how much room it has. Where Logitech's remote breaks a
text into fixed lines, its English keeps them as line breaks. `locale/harmony-880.pot` is
written from this list (tools/harmony_880_pot.py) and `locale/<language>.po` answers it;
English is a catalogue like the others. A build asks through `Words`, which gives the
English for anything a catalogue leaves untranslated.

Device, activity and command names are the project's own and are drawn as typed.
"""
from __future__ import annotations

import logging
from pathlib import Path

from ... import po

DOMAIN = "harmony-880"
LOCALE_DIR = Path(__file__).resolve().parent / "locale"
# a project's language (settings.locale) uses Logitech's codes; a catalogue its gettext one
LOCALES = {"enu": "en", "esp": "es", "rus": "ru", "deu": "de", "nld": "nl", "dan": "da",
           "fin": "fi", "ita": "it", "sve": "sv", "fra": "fr", "nor": "nb", "plk": "pl",
           "ptg": "pt"}

MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August",
          "September", "October", "November", "December")
WEEKDAYS = ("Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat")
# as Logitech's own configurations in these languages show them: a remote keeps its days
# where no catalogue has the rest of its words yet
WEEKDAYS_IN = {"de": ("So", "Mo", "Di", "Mi", "Do", "Fr", "Sa"),
               "it": ("Dom", "Lun", "Mar", "Mer", "Gio", "Ven", "Sab"),
               "nl": ("zo", "ma", "di", "wo", "do", "vr", "za")}
# the firmware's own notices, by its number for each
NOTICES = (
    "Go to Website\nto update settings", "USB\nInitialization", "Bootloader\nLocked",
    "Real Time Clock", "IR LEDs\nand\nPhotodiode", "FLASH Memory\nID",
    "FLASH Memory\nErase", "FLASH Memory\nWrite", "FLASH Memory\nClear",
    "LCD Module\nFailed", "PLL Failure", "BootRAM\nTruncated", "Safe Mode",
    "Safe Mode\nRequested", "Battery Low", "Battery Fast\nCharge",
    "Battery Trickle\nCharge", "Battery Charge\nComplete", "IR Sending",
    "Invalid\nConfiguration", "Bootloader\nBad Image", "Bootloader\nUpgrade Failed",
    "Battery ADC\nNot Calibrated", "LightSense ADC\nNot Calibrated",
    "Revision ADC\nNot Calibrated", "Application\nTerminated", "Configuration\nCorrupted",
    "Missing\nLicense", "USB Connected", "Needs to be\nsetup.\nBattery\nCharging")

STATES = {
    "updated": "Update Successful", "upgraded": "Upgrade Success",
    "updating": "Update in progress", "learning": "Learning...",
    "upgrading": "Firmware upgrade in\nprogress"}

TITLE = "a screen's title, top left; about 120 pixels in the title font"
CELL = ("a label beside one of the keys at the screen; about 58 pixels a line, two "
        "lines at most")
ROW = "a row across the screen, centred; about 120 pixels a line, two lines at most"
NOTE = ("the Remote Assistant's words, from the left, broken into lines of about 122 "
        "pixels, seven at most")
GO_ON = "what the bottom right key does under them; about 120 pixels"
QUESTION = "Help's question, centred; about 122 pixels a line, four lines at most"
ANSWER = "an answer beside one of the two bottom keys; about 30 pixels"
CENTRED = "a message in the middle of the screen; about 124 pixels a line"
CLOCK = "the status bar's clock; about 20 pixels in the smallest font"


def _messages() -> list[po.Message]:
    message = po.Message
    return [
        message("activities.title", "Choose an Activity", "The Activities menu: " + TITLE),
        message("activities.options", "System Options",
                "Last in the Activities menu, opens the options: " + CELL),
        message("devices.title", "Devices", "The Devices list: " + TITLE),
        message("layout.sound", "{name} (Sound)",
                "An 880 Pro's Sound screen; {name} is an activity or a device: " + TITLE,
                brace_format=True),
        message("layout.picture", "{name} (Picture)",
                "An 880 Pro's Picture screen; {name} is an activity or a device: " + TITLE,
                brace_format=True),
        message("favourites.title", "Fav. {activity}:",
                "An activity's favourite channels; {activity} is its name: " + TITLE,
                brace_format=True),
        message("favourites.unnamed", "Favorite {number}",
                "A favourite with neither a name nor a logo: " + CELL, brace_format=True),
        message("favourites.button", "Favorite Channels",
                "On a 785 or a 720, last on an activity's page, opens its favourites: " + CELL),
        message("favourites.exit", "Exit",
                "On a 785 or a 720, last of the favourites, goes back to the activity: "
                + CELL),
        message("start.title", "{activity}:",
                "While an activity starts, and over the assistant's notes: " + TITLE,
                brace_format=True),
        message("start.wait", "Starting Activity...\nPlease keep the\nremote pointed at your\n"
                "system.", "While an activity starts: " + CENTRED),
        message("off.title", "PowerOff:", "Over the assistant's notes after Off: " + TITLE),
        message("off.help-title", "PowerOff", "Over Help's questions after Off: " + TITLE),
        message("battery.low", "Battery level low!\nPlace the remote\nin recharging stand to\n"
                "charge battery.\n\nPress \"-->\"",
                "When the battery is almost empty; the arrow is the key right of the "
                "screen's foot: " + CENTRED),
        message("usb.connected", "USB CONNECTED", "While the remote is on USB: " + CENTRED),
        message("page.of", "OF", "Between a page's number and how many there are; about 14 "
                "pixels in the page counter's font, which has no room for accents"),
        # the options
        message("options.title", "System Options:", TITLE),
        message("options.assistant-on", "Turn Remote\nAssistant on.", ROW),
        message("options.assistant-off", "Turn Remote\nAssistant off.", ROW),
        message("options.slides", "Start the Slide Show", ROW),
        message("options.time", "Set the Current Time", ROW),
        message("options.done", "I'm Done", "Leaves the options: " + ROW),
        *(message(f"time.{part}", f"Set Time: {part.capitalize()}", TITLE)
          for part in ("year", "month", "day", "hour", "minute")),
        *(message(f"month.{number}", name, CELL) for number, name in enumerate(MONTHS)),
        # the Remote Assistant
        message("assistant.heading", "Remote Assistant:",
                "Over the assistant's words; about 122 pixels"),
        message("assistant.welcome", "Welcome to your remote.", NOTE),
        message("assistant.off", "The remote thinks that all your devices are off. If any "
                "devices are still on, press \"Help\" now.", "After Off: " + NOTE),
        message("assistant.ready", "The remote has now set up your system for this Activity.",
                "After an activity's start: " + NOTE),
        message("assistant.help", "If any devices are not set up correctly, press "
                "\"Help\" now.", "After an activity's start: " + NOTE),
        message("assistant.hide", "Do you want to hide the Remote Assistant?",
                "Above Yes and No: " + NOTE),
        message("assistant.hidden", "To permanently hide the Remote Assistant, use the "
                "software to update your preferences.", NOTE),
        message("assistant.fine", "Everything is OK >", GO_ON),
        message("assistant.ok", "OK >", GO_ON),
        # Help
        message("answer.yes", "Yes", ANSWER),
        message("answer.no", "No", ANSWER),
        message("answer.ok", "OK", ANSWER),
        message("help.fixed", "Did that fix the problem?", QUESTION),
        *(message(f"help.{key}", text, f"{{device}} is its name{more}: " + QUESTION,
                  brace_format=True) for key, text, more in (
            ("on", "Is the {device} on?", ""), ("now-on", "Now is the {device} on?", ""),
            ("off", "Is the {device} off?", ""), ("now-off", "Now is the {device} off?", ""),
            ("ensure-on", "Ensure the {device} is on.", ""),
            ("ensure-input", "Ensure the {device} is set to the {input} input.",
             ", {input} its input's"),
            ("input", "Is the {device} set to the {input} input?", ", {input} its input's"),
            ("now-input", "Now is the {device} set to the {input} input?",
             ", {input} its input's"),
            ("state", "Is the {device} {state} set to {value}?",
             ", {state} one of its states and {value} what it should be"),
            ("now-state", "Now is the {device} {state} set to {value}?",
             ", {state} one of its states and {value} what it should be"))),
        # the clock
        *(message(f"weekday.{number}", name, CLOCK) for number, name in enumerate(WEEKDAYS)),
        message("clock.am", "AM", CLOCK),
        message("clock.pm", "PM", CLOCK),
        *(message(f"notice.{number}", text, "A notice of the firmware's own: " + CENTRED)
          for number, text in enumerate(NOTICES)),
        *(message(f"state.{name}", text, "An 890's or 895's while it is updated: " + CENTRED)
          for name, text in STATES.items()),
    ]


MESSAGES = _messages()
_ENGLISH = {message.context: message for message in MESSAGES}


class Words:
    """The words of one language, English where it has none. ``fell_back`` is the language
    they were asked for when no catalogue here has it, else None."""

    def __init__(self, catalogue: po.Catalogue | None = None, language: str = "en",
                 fell_back: str | None = None):
        self.catalogue, self.language, self.fell_back = catalogue, language, fell_back

    def __call__(self, key: str, **values) -> str:
        message = _ENGLISH[key]
        found = self.catalogue.get(key, message.text) if self.catalogue else None
        part, _dot, number = key.partition(".")
        if part == "weekday" and (self.fell_back or found is None):
            days = WEEKDAYS_IN.get(self.fell_back or self.language)
            if days:
                return days[int(number)]
        text = message.text if found is None else found
        if not message.brace_format:
            return text
        try:
            return text.format(**values)
        except (KeyError, IndexError, ValueError) as exc:
            logging.getLogger("afterglow").warning(
                "%s.po, message %s: %r does not fit (%s); English used", self.language, key,
                text, exc)
            return message.text.format(**values)


def translations() -> list[str]:
    """Every language a catalogue here translates into, by its gettext code."""
    return sorted(path.stem for path in LOCALE_DIR.glob("*.po") if path.stem != "en")


def load(language: str | None) -> Words:
    """The words for a gettext code (``fi``; ``pt_PT`` finds ``pt``) or a project's
    Logitech code (``fin``); English when it has no catalogue."""
    language = LOCALES.get(language, language) if language else "en"
    if not (LOCALE_DIR / f"{language}.po").is_file():
        language = language.replace("-", "_").split("_")[0]
    path = LOCALE_DIR / f"{language}.po"
    fell_back = None
    if not path.is_file():
        fell_back, language, path = language, "en", LOCALE_DIR / "en.po"
    if not path.is_file():
        return Words()
    try:
        return Words(po.parse(path.read_text("utf-8")), language, fell_back)
    except ValueError as exc:
        raise ValueError(f"{path}: {exc}") from exc


def template() -> str:
    return po.template(MESSAGES, DOMAIN)


def english_catalogue(existing: str | None = None) -> str:
    """`en.po`: every message, its wording kept from ``existing`` where that has one."""
    previous = po.parse(existing) if existing else po.Catalogue()

    def answers(message):
        forms = previous.messages.get((message.context, message.text))
        return forms if forms and all(forms) else [message.text]
    return po.template(MESSAGES, DOMAIN, answers, "en")


def wordings(*keys: str) -> list[str]:
    """What English and every translation say for ``keys``, their fields left in."""
    said = [_ENGLISH[key].text for key in keys]
    for words in map(load, ("en", *translations())):
        said += [found for key in keys if words.catalogue
                 and (found := words.catalogue.get(key, _ENGLISH[key].text))]
    return list(dict.fromkeys(said))


def language_of(shown: set[str]) -> str | None:
    """The language of what a remote shows, its titles and its clock's words: the code of
    the translation more of whose words are there than of the English for them; else, by
    the weekdays, a project's code for English or a language that has only those here."""
    best, most = None, 0
    for code in translations():
        words = load(code)
        pairs = [(words(key), message.text) for key, message in _ENGLISH.items()
                 if not message.brace_format and words(key) != message.text]
        ahead = sum(own in shown for own, _english in pairs) \
            - sum(english in shown for _own, english in pairs)
        if ahead > most:
            best, most = code, ahead
    if best:
        return best
    days = {"en": WEEKDAYS, **WEEKDAYS_IN}
    found = next((code for code, names in days.items() if set(names) <= shown), None)
    return next((code for code, name in LOCALES.items() if name == found), None)
