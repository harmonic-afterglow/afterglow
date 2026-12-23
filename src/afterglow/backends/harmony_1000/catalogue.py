"""Every word a generated Harmony 1000 draws, and its translations.

Logitech's server wrote a configuration's screens in its owner's language, laid out line
by line; the remote draws them as they are (text.py). So the words are a build's, not
the firmware's: the screens Afterglow generates and the fixed screens it carries from the
scaffold - settings, USB and battery notices - take theirs from here, in the project's
language (`settings.locale`), English where a translation has none. Device, command and
activity names are the project's own.

A label in the scaffold that says ``@<key>`` is one of these messages: the build puts the
words in and lays them out in the label's own box (text.py).

Translations live in `locale/<language>.po` (README.md there); `tools/harmony_1000_pot.py`
writes the template and `en.po` from the list below.
"""

from __future__ import annotations

from pathlib import Path

from ... import po

DOMAIN = "harmony-1000"
LOCALE_DIR = Path(__file__).resolve().parent / "locale"
# a project from another remote names its language by Logitech's code; a catalogue its
# gettext one
LOCALES = {"enu": "en", "ptg": "pt", "deu": "de", "fra": "fr", "esp": "es", "ita": "it",
           "nld": "nl", "dan": "da", "nor": "nb", "sve": "sv", "fin": "fi", "plk": "pl",
           "rus": "ru"}
# A scaffold label holding this, then a key, is a message of this catalogue.
MARK = "@"

TITLE = "a screen's title, centred at the top; about 175 pixels in 14-pixel bold"
TOPBAR = "the top bar's Help button; about 70 pixels in 14-pixel bold"
ROW = "a row of the settings list; about 250 pixels in 14-pixel bold"
NOTICE = ("a notice centred on the screen; about 250 pixels a line in 14-pixel bold, "
          "three or four lines; a line break is \\n")
SOFTKEY = "a button at the bottom of a settings screen; about 100 pixels in 14-pixel bold"
CAPTION = "a caption on a settings screen; about 250 pixels in 12-pixel type"
SLOT = "a button at the edge of the screen; about 50 pixels in 11-pixel bold"
PROMPT = ("the question on a Help step; about 250 pixels a line in 14-pixel bold, one or "
          "two lines. %$ is the device's name; keep it")
INPUT_PROMPT = ("the question on a Help step for a device input; about 250 pixels a line "
                "in 14-pixel bold. %$ is the device, %# the input; keep both")
ASSISTANT = ("a Remote Assistant prompt, centred; about 250 pixels a line in 14-pixel "
             "bold, up to about eight lines; a line break is \\n")


def _messages() -> list[po.Message]:
    return [
        po.Message("devices.title", "Devices",
                   "The device list, opened with the Devices key: " + TITLE),
        po.Message("topbar.help", "Help", "On the Activities screen: " + TOPBAR),
        po.Message("device.current-activity", "Current Activity",
                   "On a device's screen, back to the activity that is running; two lines "
                   "of about 90 pixels in 11-pixel bold"),
        po.Message("activity.devices", "Devices",
                   "The button under an activity's page of buttons, which opens the device "
                   "list; about 105 pixels in 11-pixel bold"),
        po.Message("activity.starting",
                   "Starting Activity... \n Please keep your remote pointed at your system.",
                   "While an activity switches its devices on: " + NOTICE),
        po.Message("slot.menu", "Menu", "At the right of an activity's screens, where its "
                   "devices have no such command: " + SLOT),
        po.Message("slot.guide", "Guide", "The same: " + SLOT),
        po.Message("slot.info", "Info", "The same: " + SLOT),
        po.Message("slot.exit", "Exit", "The same: " + SLOT),
        po.Message("slot.top-menu", "TopMenu", "The same, watching a disc: " + SLOT),
        po.Message("slot.eject", "Eject", "The same, watching a disc: " + SLOT),
        po.Message("pages.format", "%# of %$",
                   "The page counter beside a screen of buttons: %# is the page shown, %$ "
                   "how many there are; keep both. About 40 pixels in 14-pixel bold"),
        po.Message("power-off.stopping",
                   "Turning system off... \n Please keep your remote pointed at your system.",
                   "While Off switches the devices off: " + NOTICE),
        po.Message("usb.connected",
                   "USB Connected.\nDo not disconnect until instructed by the remote control "
                   "software.",
                   "While the remote is connected to a computer: " + NOTICE),
        po.Message("usb.update-done", "Update Successful",
                   "After the remote has been updated over USB: " + NOTICE),
        po.Message("usb.updating", "Update in progress",
                   "While a configuration is written over USB: " + NOTICE),
        po.Message("usb.learning", "Learning...",
                   "While the remote learns a code from another remote: " + NOTICE),
        po.Message("usb.firmware", "Firmware upgrade in progress",
                   "While the remote's firmware is written over USB: " + NOTICE),
        po.Message("battery.low", "Battery Low!\n Please Charge Remote",
                   "When the batteries run low: " + NOTICE),
        po.Message("common.ok", "OK", "Accepts a settings screen or a notice: " + SOFTKEY),
        po.Message("common.cancel", "Cancel", "Leaves a settings screen unchanged: "
                   + SOFTKEY),
        po.Message("options.slideshow", "Slideshow", "Options: " + ROW),
        po.Message("options.remote-settings", "Remote Settings",
                   "Options, and the title of the screen it opens: " + ROW),
        po.Message("options.devices", "Devices", "Options: " + ROW),
        po.Message("options.harmony-settings", "Harmony Settings",
                   "The title of Options: " + TITLE),
        po.Message("settings.volume", "Volume",
                   "Remote Settings, and the title of the screen it opens: " + ROW),
        po.Message("settings.backlight", "Backlight",
                   "Remote Settings, and the title of the screen it opens: " + ROW),
        po.Message("settings.calibrate", "Calibrate Screen", "Remote Settings: " + ROW),
        po.Message("settings.assistant", "Remote Assistant",
                   "Remote Settings, and the title of the screen it opens: " + ROW),
        po.Message("volume.mute", "Mute",
                   "The Volume screen's switch for the remote's sounds: " + CAPTION),
        po.Message("backlight.brightness", "Brightness",
                   "The Backlight screen, over its brightness slider: " + CAPTION),
        po.Message("backlight.timeout", "Timeout Duration (seconds)",
                   "The Backlight screen, over the slider for how long the screen stays "
                   "lit: " + CAPTION),
        po.Message("backlight.shortest", "10s",
                   "Under the left end of that slider, ten seconds: about 40 pixels in "
                   "12-pixel type"),
        po.Message("backlight.longest", "60s",
                   "Under its right end, sixty seconds: about 40 pixels in 12-pixel type"),
        po.Message("assistant.explain",
                   "For help with correcting a problem, turn on the Remote Assistant, "
                   "which will ask you for feedback.",
                   "The Remote Assistant screen, above its switch; about 250 pixels a line "
                   "in 12-pixel type, five lines"),
        # The Help flow (Synchronize): a step asks whether a device did what the activity
        # told it, and resends the code if not. Device and input names are the project's.
        po.Message("common.yes", "Yes", "A Help step's yes button: " + SOFTKEY),
        po.Message("common.no", "No", "A Help step's no button: " + SOFTKEY),
        po.Message("help.close", "Close",
                   "The top-bar button that leaves the Help flow: " + TOPBAR),
        po.Message("help.power-on", "Is the %$ on?", "A Help step: " + PROMPT),
        po.Message("help.power-on-now", "Now is the %$ on?",
                   "A Help step, after resending the power code: " + PROMPT),
        po.Message("help.power-on-sure", "Make sure %$ is on.",
                   "A Help step for a device that is always on: " + PROMPT),
        po.Message("help.power-off", "Is the %$ off?", "A Help step while turning off: "
                   + PROMPT),
        po.Message("help.power-off-now", "Now is the %$ off?",
                   "A Help step while turning off, after resending: " + PROMPT),
        po.Message("help.input", "Is the %$ set to the %# input?",
                   "A Help step: " + INPUT_PROMPT),
        po.Message("help.input-now", "Now is the %$ set to the %# input?",
                   "A Help step, after resending the input code: " + INPUT_PROMPT),
        po.Message("help.input-sure", "Make sure %$ is now set to the %# input.",
                   "A Help step for an input the remote cannot re-send: " + INPUT_PROMPT),
        po.Message("help.resolved", "Did that fix the problem?",
                   "The last question of a Help step: " + PROMPT),
        po.Message("help.off-title", "PowerOff",
                   "The title on the Help steps for turning everything off: " + TITLE),
        # The Remote Assistant: after an activity starts, it offers Help and, in Normal
        # mode, the option to hide itself.
        po.Message("assistant.configured",
                   "Remote Assistant:\n The remote has now set up your system for this "
                   "Activity.", ASSISTANT),
        po.Message("assistant.welcome",
                   "Remote Assistant:\n Welcome to your remote.", ASSISTANT),
        po.Message("assistant.check-devices",
                   "Remote Assistant:\n If any devices are not set up correctly, press "
                   '"Help" now.', ASSISTANT),
        po.Message("assistant.check-off",
                   "Remote Assistant:\n The remote thinks that all your devices are off.  "
                   'If any devices are still on, press "Help" now.', ASSISTANT),
        po.Message("assistant.hide",
                   "Remote Assistant:\n Do you want to hide the Remote Assistant?",
                   ASSISTANT),
        po.Message("assistant.hide-info",
                   "Remote Assistant:\n To permanently hide the Remote Assistant, use the "
                   "software to update your preferences.", ASSISTANT),
    ]


MESSAGES = _messages()
_ENGLISH = {message.context: message for message in MESSAGES}


class Words:
    """The words of one language, English where it has none."""

    def __init__(self, catalogue: po.Catalogue | None = None, language: str = "en"):
        self.catalogue = catalogue
        self.language = language

    def __call__(self, key: str) -> str:
        message = _ENGLISH[key]
        found = self.catalogue.get(key, message.text) if self.catalogue else None
        return found if found else message.text

    def marked(self, text: str) -> str | None:
        """The words a scaffold label marked ``@key`` stands for, or None if it is not
        marked."""
        if isinstance(text, str) and text.startswith(MARK) and text[1:] in _ENGLISH:
            return self(text[1:])
        return None


ENGLISH = Words()


def translations() -> list[str]:
    """Every language a catalogue here translates into, by its gettext code; English is
    the base every build falls back to, so it is not one of them."""
    return sorted(path.stem for path in LOCALE_DIR.glob("*.po") if path.stem != "en")


def load(language: str | None, directory: Path | None = None) -> Words:
    """The words for ``language`` (a gettext code: ``pt``, or ``pt_PT``, which falls back
    to ``pt``; or Logitech's, ``ptg``), from its catalogue; English when there is none."""
    folder = LOCALE_DIR if directory is None else Path(directory)
    language = LOCALES.get(language, language) if language else None
    for code in ([language, language.split("_")[0].split("-")[0]] if language else []):
        path = folder / f"{code}.po"
        if path.is_file():
            try:
                return Words(po.parse(path.read_text("utf-8")), code)
            except ValueError as exc:
                raise ValueError(f"{path}: {exc}") from exc
    path = folder / "en.po"
    if path.is_file():
        return Words(po.parse(path.read_text("utf-8")), "en")
    return Words()


def for_project(project: dict) -> Words:
    return load((project.get("settings") or {}).get("locale"))


def fell_back(project: dict) -> bool:
    """Whether a project asks for a language no catalogue here has."""
    asked = (project.get("settings") or {}).get("locale")
    return bool(asked) and not LOCALES.get(asked, asked).startswith("en") \
        and for_project(project).language == "en"


def template() -> str:
    return po.template(MESSAGES, DOMAIN)


def english_catalogue(existing: str | None = None) -> str:
    """`en.po`: every message, its English kept from ``existing`` where that has one."""
    previous = po.parse(existing) if existing else po.Catalogue()

    def answers(message):
        forms = previous.messages.get((message.context, message.text))
        return forms if forms and all(forms) else [message.text]
    return po.template(MESSAGES, DOMAIN, answers, "en")
