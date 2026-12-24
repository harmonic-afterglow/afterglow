"""What a failure means to the person using Afterglow, in one place.

Every failure the interface shows goes through `explain(exc, doing)`, which says it in
the house style (docs/error-messages.md):

1. what happened, in the person's words, naming the exact thing;
2. what is safe - nothing sent, the remote not changed, the project unchanged;
3. what to do next;
4. whose it is, when it is not the person's: a limit of Afterglow, or a fault in it -
   and only a fault asks for a problem report;
5. the technical line last, as `Said.details`, never in the main text.

Known failures carry text written for the person: a `Problem` (raised where the words
are written), `limits.TooMuch`, a `concord.RemoteError` (libconcord's codes, said per
operation in concord.py), `remotes.UnknownRemote` (said here, by what was being done),
and the usual file errors. An unknown `ValueError` is shown as its own sentence with a
note that it may be a fault; anything else is a fault in Afterglow.

The shared sentences are `TEXT`, each one whole with named fields, and `say` says one in the
window's language (i18n.py). Headless: no Qt here.
"""
from __future__ import annotations

import errno
import json
import zipfile
import zlib
from dataclasses import dataclass
from pathlib import Path

from .i18n import later, tr, translated

REPORT = later("Please send us a problem report: Help > Save a Problem Report, then send that "
               "file on Discord or GitHub.")

TEXT = {
    # whose it is
    "fault": later(
        "This is a fault in Afterglow, not something you did. Please send us a problem "
        "report: Help > Save a Problem Report, then send that file on Discord or GitHub."),
    "maybe_fault": later(
        "If this does not make sense, it may be a fault in Afterglow: Help > Save a Problem "
        "Report, then send that file on Discord or GitHub."),
    # what was being done, said as what did not happen - the first sentence of a fault
    "doing.build": later("The configuration was not built - nothing was sent to the remote."),
    # an Export refused by the build: nothing is ever sent to a remote there
    "doing.export": later("The configuration was not saved."),
    "doing.import": later("{file} was not imported - nothing was changed."),
    "doing.open": later("{file} was not opened."),
    "doing.read": later("Reading the remote did not finish. The remote was not changed."),
    "doing.write": later("Writing to the remote did not finish."),
    "doing.identify": later("Afterglow could not check the remote. Nothing was changed."),
    "doing.learn": later("Nothing was learned."),
    "doing.flash_file": later("{file} was not written to the remote."),
    "doing.export_bundle": later("The shareable project was not made."),
    "doing.save": later("The project was not saved."),
    "doing.change_remote": later("The project was not moved to another remote - it is unchanged."),
    "doing.driver": later("The remote's connection was not changed."),
    "doing.lookup": later("The device database could not be searched."),
    "doing.use_model": later("The chosen model's commands were not brought in."),
    "doing.device": later("The device was not saved."),
    "doing.picture": later("The picture was not used."),
    "doing.other": later("What Afterglow was doing may not have finished."),
    # a remote no profile of Afterglow's knows
    "unsupported.import": later(
        "Afterglow cannot open configurations from the {model} yet. Your file is fine, and "
        "nothing was changed.\n\nIf you share the file with us (Discord or GitHub), it "
        "helps us add the {model}."),
    "unsupported.import_unknown": later(
        "Afterglow cannot open this configuration: it is from a remote Afterglow does not "
        "know yet (Logitech model number {skin}). Your file is fine, and nothing was "
        "changed.\n\nIf you share the file with us (Discord or GitHub), it helps us add "
        "that remote."),
    "unsupported.keep": later(
        "Keep the file: it is a good backup, and Settings > Flash a Configuration File can "
        "write it back to the remote."),
    "unsupported.write": later(
        "{file} is a configuration for the {model}, which Afterglow cannot write yet. "
        "Nothing was written - the remote is unchanged."),
    "unsupported.read": later(
        "Afterglow does not support the {model} yet, so it cannot open what was read. The "
        "file you just saved is what adding it starts from - please share it with us "
        "(Discord or GitHub) if you are happy to."),
    "unsupported.read_unknown": later(
        "Afterglow does not support this remote yet, so it cannot open what was read. The "
        "file you just saved is what adding it starts from - please share it with us "
        "(Discord or GitHub) if you are happy to."),
    "unsupported.no_model": later(
        "{file} does not say which remote it came from, so Afterglow cannot open it. Read "
        "the remote with Read from Remote (Flash tab) and import that file instead."),
    "unsupported.project": later(
        "This project is for a remote this copy of Afterglow does not know. It may have "
        "been made by a newer Afterglow - update Afterglow to open it."),
    "unsupported.unknown": later(
        "This is for a remote Afterglow does not support yet, so nothing was changed. If "
        "you share the file with us (Discord or GitHub), it helps us add that remote."),
    # building: what a project names must be there
    "build.device_gone": later(
        "A device that is no longer in the project is still used here: {where}. Open it, "
        "take the missing device out, and build again."),
    "build.device_no_type": later(
        "'{device}' has no device type, which this remote needs to know how to treat it. "
        "Open the device, choose its type, and build again."),
    "build.command_gone": later(
        "'{device}' has no command '{command}' any more, but it is still sent here: "
        "{where}. Choose another command there, or add '{command}' back to '{device}'."),
    "build.no_command": later("{where} sends nothing to '{device}'. Choose one of its commands."),
    "build.key_conflict": later(
        "On '{device}', both '{first}' and '{second}' use the {button} key. Edit the device "
        "and choose a different key for one command or clear its key."),
    "build.favourite_no_number": later(
        "The favourite '{favourite}' in {where} has no channel number. Give it one in the "
        "activity's Favourites."),
    "build.read_only": later(
        "Afterglow cannot build for the {model} yet - it can only read its configurations. "
        "This is a limit of Afterglow, not of your project."),
    "build.read_only_write": later(
        "Afterglow cannot write to the {model} yet - it can only read its configurations. "
        "Nothing was written."),
    "build.write_off": later(
        "Afterglow does not write to the {model} yet: {reason} Nothing was written."),
    "build.nothing_to_send": later(
        "This configuration would do nothing: the {model} cannot send any command of its "
        "devices ({reason}). Add a device with Find model, or learn its commands, and build "
        "again."),
    "build.read_only_move": later(
        "Afterglow cannot build for the {model} yet, so the project cannot be moved to it. "
        "Your project is unchanged."),
    "build.no_platform": later(
        "Afterglow cannot build for the {model} yet: it first needs a copy of that model's "
        "own configuration. If you have one (made with Read from Remote), please share it "
        "with us on Discord or GitHub."),
    "build.missing_part": later(
        "Part of Afterglow's own files is missing (the {model}'s starting configuration), "
        "so nothing can be built for it. Reinstalling Afterglow should fix this."),
    "build.failed_check": later(
        "The configuration Afterglow built did not pass its own check, so it was not kept. "
        "This is a fault in Afterglow, not in your project. Please send us a problem "
        "report: Help > Save a Problem Report, then send that file on Discord or GitHub."),
    "build.theme_gone": later(
        "The theme '{theme}' chosen in Remote Settings is no longer in the Themes folder. "
        "Choose another theme in Remote Settings, or put the theme's folder back in "
        "Documents/Afterglow/Themes."),
    "build.theme_unusable": later(
        "The theme '{theme}' cannot be used: {problems}. Put it right in the theme's folder "
        "(Open folder in Remote Settings), or choose another theme."),
    "build.wrong_model": later(
        "This project is set for a remote model Afterglow cannot build for this way "
        "(Logitech model number {skin}). Use File > Change Remote to choose the model "
        "again."),
    "build.wrong_board": later(
        "This project is set for a {model} made on circuit board {board}, which the {model} "
        "is not made on. Use File > Change Remote to choose the model again; that sets the "
        "board too."),
    "build.old_device": later(
        "Device '{device}' was saved by an older Afterglow in a form this one cannot read. "
        "Import it again from the configuration it came from, or add it again with Find "
        "model."),
    "build.not_milliseconds": later(
        "Device '{device}': '{field}' is '{value}', which is not a number of milliseconds. "
        "Set it again in the device's Timing."),
    "build.cannot_show": later(
        "The name '{name}' uses characters this remote cannot show: {characters}. Rename it "
        "without them."),
    "build.cannot_show_many": later(
        "The names {names} use characters this remote cannot show: {characters}. Rename "
        "them without those characters."),
    "build.too_wide": later(
        "The name '{name}' is too wide for the remote's screen. Use a shorter name."),
    "build.too_many_letters": later(
        "The names in this project use more than {count} different letters outside the "
        "Latin alphabet, the most the remote can draw ('{name}' is the first past it). "
        "Write some names in Latin letters."),
    "build.sequence_too_long": later(
        "An activity's start or a macro is too long for the remote to run: it can line up "
        "{used} steps at once, and the remote holds {most}. Shorten the activity's start or "
        "its macros."),
    "build.too_much_state": later(
        "The remote cannot keep track of this many devices with power and inputs: they need "
        "{used} bytes of its memory, and it has {most}. Remove devices you do not use, or "
        "inputs no activity selects."),
    # what a build leaves out, one whole sentence a line (migrate.without_unsendable)
    "left_out.command": later(
        "{command} on {device} was left out of this build: the {model} cannot send it "
        "({reason}). Learn it again, or add the device again with Find model."),
    "left_out.device": later(
        "{device} can do nothing in this build: the {model} cannot send any of its commands "
        "({reason}). To use it, add it again with Find model or learn its commands."),
    "left_out.key": later(
        "What {slot} did in {holder} was left out - it sent a command this remote cannot "
        "send."),
    "left_out.key_steps": later(
        "Some steps on {slot} in {holder} were left out - they sent a command this remote "
        "cannot send."),
    "left_out.button": later(
        "A touchscreen button in {holder} was left out - it sent a command this remote "
        "cannot send."),
    "left_out.buttons": later(
        "{count} touchscreen buttons in {holder} were left out - they sent commands this "
        "remote cannot send."),
    "left_out.step": later(
        "A step in {where} was left out - it sent a command this remote cannot send."),
    "left_out.not_checked": later(
        "Afterglow cannot tell which commands the {model} can send, so none were checked or "
        "left out."),
    # importing
    "import.not_understood": later(
        "Afterglow could not read {file}. The file looks whole, so this is most likely "
        "something Afterglow does not understand yet - not something you did. Nothing was "
        "changed. Please send us the file with a problem report: Help > Save a Problem "
        "Report, then send both on Discord or GitHub."),
    "import.no_devices": later(
        "This configuration holds no devices, so there is nothing to import. It may come "
        "from a remote that was never set up."),
    "import.library_not_updated": later(
        "The devices were imported, but they could not be added to your device library. The "
        "project itself is fine."),
    "save.failed": later(
        "The project was not saved in {folder}. {why}\n\nYour changes are still open in "
        "this window. Use File > Save Project As to save it somewhere else, such as the "
        "Desktop."),
    # writing
    "write.project_not_kept": later(
        "Before each write Afterglow keeps a copy of the project as it is on screen. This "
        "time it could not, in {folder}. {why}\n\nIf Afterglow stops during the write, "
        "changes you have not saved are lost. Write to the remote anyway?"),
    "write.built_file_gone": later(
        "The configuration Afterglow just built ({file}) is missing, so nothing was "
        "written. Build again; if it happens again, please send us a problem report: Help > "
        "Save a Problem Report, then send that file on Discord or GitHub."),
    "write.too_large": later(
        "{name} is too large for this remote, so nothing was written - the remote keeps the "
        "configuration it has now.\n\nRemove devices, activities or learned commands you do "
        "not use - the space bar at the bottom of the window shows what takes the room - "
        "and build again."),
    "write.not_configuration": later(
        "{file} is not a Harmony configuration file, so nothing was written - the remote is "
        "unchanged. Choose a file saved with Read from Remote, or one Afterglow built."),
    "write.other_model": later(
        "{file} is a configuration for {other}, not for this {model}, so nothing was "
        "written - the remote is unchanged.\n\nChoose a file made for this remote."),
    "write.other_version": later(
        "{file} was made for another version of the {model} (a different circuit board, "
        "memory chip or software), so nothing was written - the remote is unchanged.\n\n"
        "Choose a file read from this remote, or tick Force if you are sure it fits."),
    "write.unsupported": later(
        "Afterglow cannot write configurations to the {model}. This is a limit of "
        "Afterglow, not of your remote. Nothing was written."),
    "write.no_backup_read": later(
        "Afterglow could not read what is on the remote to keep a backup of it, so nothing "
        "was written - the remote is unchanged.\n\nUnplug the remote, plug it back in and "
        "try again."),
    "write.no_backup_saved": later(
        "Afterglow could not save a backup of what is on the remote in {folder}, so nothing "
        "was written - the remote is unchanged. {why}\n\nFree some space, or check that "
        "Afterglow may write in that folder, and try again."),
    "write.backup_incomplete": later(
        "The backup read from the remote came back incomplete, so nothing was written - the "
        "remote is unchanged.\n\nUnplug the remote, plug it back in and try again."),
    "remote.connection_missing": later(
        "This copy of Afterglow is missing its connection to the remote, so it cannot read, "
        "write or learn. Building and exporting still work. Reinstalling Afterglow should "
        "fix this."),
    # the online IR databases, learning
    "lookup.offline": later(
        "Afterglow could not reach the online IR database. Check the internet connection "
        "and try again."),
    "lookup.no_maker": later(
        "No maker called '{maker}' in this database. Check the spelling, or pick one from "
        "the list."),
    "lookup.none_sendable": later(
        "None of the {model}'s codes in this database can be sent by the {remote} - they "
        "use kinds of IR code it cannot send. Try another model of the same make, or learn "
        "the keys from the original remote."),
    "learn.differ": later(
        "'{name}' came out differently the second time, so either could be wrong. Hold the "
        "original remote 5 to 10 cm (2 to 4 inches) from the front of the Harmony, press "
        "the key briefly, and try again?"),
    "learn.unusable": later(
        "The signal that came through was not usable, so nothing was saved. Hold the "
        "original remote 5 to 10 cm (2 to 4 inches) from the front of the Harmony and press "
        "the key briefly once."),
    # a code typed by hand (Add a code)
    "code.fill_in": later(
        "This code needs {names} as well - the protocol has no value of its own for {them}. "
        "Fill {them} in and try again."),
    "code.out_of_range": later(
        "{name} is {value}, but in this protocol it must be {low} to {high}. Change it and "
        "try again."),
    "code.cannot_send": later(
        "This code cannot be turned into a signal a Harmony can send. Check the values, or "
        "choose another protocol."),
    # Windows' driver for the remote (windows_driver; the elevated helper)
    "driver.windows_failed": later(
        "Windows could not {step}, so the remote's connection was not changed. Please send "
        "us a problem report: Help > Save a Problem Report, then send that file on Discord "
        "or GitHub."),
    "driver.helper_fault": later(
        "The part of Afterglow that changes the remote's connection stopped unexpectedly, "
        "so the connection was not changed. This is a fault in Afterglow, not something you "
        "did. Please send us a problem report: Help > Save a Problem Report, then send that "
        "file on Discord or GitHub."),
    "driver.no_result": later(
        "Windows did not say whether the remote's connection was changed. Unplug the "
        "remote, plug it back in and look at Settings > Remote connection again."),
    "driver.not_started": later(
        "Windows could not start the change of the remote's connection, so nothing was "
        "changed. Try again; if it happens again, please send us a problem report: Help > "
        "Save a Problem Report, then send that file on Discord or GitHub."),
    "driver.installer_failed": later(
        "The Windows 7 driver installer stopped with an error, so the remote's connection "
        "was not changed. Please send us a problem report: Help > Save a Problem Report, "
        "then send that file on Discord or GitHub."),
    # files
    "file.gone": later(
        "{file} is not there any more - it may have been moved, renamed or deleted."),
    "file.no_permission": later(
        "Afterglow is not allowed to use {file} - the file or its folder is protected. "
        "Choose another folder, such as the Desktop."),
    "file.disk_full": later(
        "There is no room left on the disk for {file}. Free some space and try again."),
    "file.os": later("The computer would not let Afterglow use {file} ({reason})."),
    "file.damaged": later(
        "{file} is damaged - its contents do not match its own checksum - so it was not "
        "opened. Nothing was changed.\n\nIf you copied or downloaded it, copy it again. If "
        "it is a backup of your remote, read the remote again with Read from Remote."),
    "file.not_configuration": later(
        "{file} is not a Harmony configuration file, so nothing was changed. Choose a file "
        "saved with Read from Remote, or a backup from Logitech's software."),
    "file.not_project": later(
        "{file} is not an Afterglow project, so it was not opened. A project is the .json "
        "file Afterglow saves. To bring in a remote's configuration (.ezhex), use File > "
        "Import .ezhex."),
    "file.damaged_project": later(
        "{file} is damaged - it may have been saved only part-way - so it was not opened. "
        "Nothing was changed.\n\nAfterglow keeps the earlier versions of a project. The "
        "newest is {newest}, in\n{folder}\nOpen it with File > Open Project."),
    "file.damaged_project_no_copy": later(
        "{file} is damaged - it may have been saved only part-way - so it was not opened. "
        "Nothing was changed.\n\nAfterglow has no earlier version of it. If you have a copy "
        "somewhere else, open that one."),
    # an external Afterglow device database (a Git repository)
    "sources.no_git": later(
        "Afterglow needs Git to use an external device database, and Git is not installed "
        "on this computer. Install Git (git-scm.com), then try again."),
    "sources.timeout": later(
        "The external device database did not answer in time. Check the internet connection "
        "and try again."),
    "sources.not_fetched": later(
        "The external device database could not be downloaded. Check its address in "
        "Settings and the internet connection, then try again."),
    "sources.damaged_copy": later(
        "The downloaded copy of this device database is damaged. Remove the database in "
        "Settings and add it again."),
    "sources.other_address": later(
        "The downloaded copy of this device database is from another address. Remove the "
        "database in Settings and add it again."),
    "sources.no_devices": later(
        "This repository is not an Afterglow device database - it has no devices folder. "
        "Check its address in Settings."),
    # the remote, by libconcord's codes (concord.py says which applies)
    "remote.not_found": later("Afterglow could not find the remote. Nothing was changed."),
    "remote.not_found_advice": later(
        "Check that it is plugged in with a USB data cable (some cables only charge) and "
        "that Logitech's software is closed. If you just plugged it in, wait a few seconds "
        "and try again; if it still does not connect after 20 seconds, unplug it and plug "
        "it back in."),
    "remote.held": later(
        "Afterglow found the remote, but the computer would not let it open the connection. "
        "Nothing was changed.\n\nClose any other program that may be using the remote - "
        "Logitech's software, or another Afterglow window - then unplug the remote, plug it "
        "back in and try again."),
    "remote.no_answer": later(
        "The remote was found but did not answer. Nothing was changed.\n\nUnplug it, plug "
        "it back in and try again. If it keeps happening, Afterglow may be talking to your "
        "remote the wrong way - please send us a problem report: Help > Save a Problem "
        "Report, then send that file on Discord or GitHub."),
    "remote.refused": later(
        "The remote would not do this: it does not do it over USB, or not in the mode it is "
        "in now. Nothing was changed.\n\nUnplug it, plug it back in and try again. If it "
        "keeps refusing, please send us a problem report: Help > Save a Problem Report, "
        "then send that file on Discord or GitHub."),
    "remote.read_stopped": later(
        "Reading the remote stopped part-way. Nothing on the remote was changed.\n\nUnplug "
        "it, plug it back in and try again. If it fails again, please send us a problem "
        "report: Help > Save a Problem Report, then send that file on Discord or GitHub."),
    "remote.write_unstarted": later(
        "The remote stopped answering before writing began. Nothing on the remote was "
        "changed.\n\nUnplug it, plug it back in and try again. If it fails again, please "
        "send us a problem report: Help > Save a Problem Report, then send that file on "
        "Discord or GitHub."),
    "remote.write_stopped": later(
        "Writing stopped part-way, so the remote may not start normally until a "
        "configuration is written to it.\n\nLeave it plugged in and press Flash to Remote "
        "again. If that fails too, write the backup Afterglow saved just before with "
        "Settings > Flash a Configuration File, and please send us a problem report: Help > "
        "Save a Problem Report, then send that file on Discord or GitHub."),
    "remote.write_stopped_backup": later(
        "Writing stopped part-way, so the remote may not start normally until a "
        "configuration is written to it.\n\nLeave it plugged in and press Flash to Remote "
        "again. If that fails too, write the backup Afterglow saved just before, {backup}, "
        "with Settings > Flash a Configuration File. It is in\n{folder}\n\nPlease send us a "
        "problem report: Help > Save a Problem Report, then send that file on Discord or "
        "GitHub."),
    "remote.write_stopped_file": later(
        "Writing {file} stopped part-way, so the remote may not start normally until a "
        "configuration is written to it.\n\nLeave it plugged in and write the file again. "
        "If that fails too, please send us a problem report: Help > Save a Problem Report, "
        "then send that file on Discord or GitHub."),
    # {again} in a profile's own advice after a write that stopped (its "write_stopped")
    "remote.again_backup": later(
        "write the backup Afterglow saved just before, {backup}, with Settings > Flash a "
        "Configuration File. It is in\n{folder}"),
    "remote.again_file": later(
        "write a backup, or another configuration that ran on this remote before, with "
        "Settings > Flash a Configuration File."),
    "remote.file_not_taken": later(
        "{file} could not be prepared for writing, so nothing was written - the remote is "
        "unchanged. Please send us a problem report: Help > Save a Problem Report, then "
        "send that file on Discord or GitHub."),
    "remote.learn_garbled": later(
        "The Harmony heard a signal but could not read it. Nothing was saved.\n\nHold the "
        "original remote 5 to 10 cm (2 to 4 inches) from the front of the Harmony, pointing "
        "at it, press the key briefly once, and try again."),
    "remote.learn_too_long": later(
        "The signal was longer than the Harmony can take in at once, so nothing was "
        "saved.\n\nPress the key on the original remote more briefly - a quick tap - and "
        "try again."),
    "remote.learn_stopped": later(
        "Learning stopped part-way, so nothing was saved.\n\nUnplug the Harmony, plug it "
        "back in and try again."),
    "remote.nothing_learned": later(
        "Nothing was received from the other remote.\n\nHold it 5 to 10 cm (2 to 4 inches) "
        "from the front of the Harmony, pointing at it, and press the key as soon as "
        "Afterglow asks for it. Some newer remotes (Samsung's SolarCell, many streaming "
        "sticks) send their keys over Bluetooth, which the Harmony cannot hear: look the "
        "device up with Find model instead."),
}


def say(key: str, **fields) -> str:
    """The sentence `key`, its fields filled in."""
    return translated(TEXT[key], **fields)


class Problem(ValueError):
    """A failure whose text is written for the person: it says what happened, what is
    safe and what to do. `fault` marks one that is Afterglow's doing (a report helps);
    `details` is the technical line, kept out of the main text."""

    fault = False

    def __init__(self, text: str, details: str = ""):
        super().__init__(text)
        self.details = details


class NotFound(Problem, LookupError):
    """Something the person named is not there - a maker misspelt in a search. Still a
    LookupError, so callers that look things up catch it as before."""


class Fault(Problem):
    """A failure that is Afterglow's doing - a missing file of its own, a build that
    fails its own check - written for the person, with the problem report offered."""

    fault = True


@dataclass(frozen=True)
class Said:
    """A failure as shown. `text` is whole when `headline` is empty (a known failure
    says what happened itself); otherwise `headline` - what did not happen, from what
    was being done - goes first (`full`). `details` is the one technical line, for Show
    Details and the log; `fault` marks Afterglow's doing: offer the problem report."""

    text: str
    details: str = ""
    fault: bool = False
    headline: str = ""

    @property
    def full(self) -> str:
        if not self.headline:
            return self.text
        return f"{self.headline} {self.text}" if self.fault else \
            f"{self.headline}\n\n{self.text}"


def quoted(text) -> str:
    """A name as the person reads it: in single quotes, as it is - never repr(), which
    turns a name with an apostrophe into one in double quotes."""
    return f"'{text}'"


def sentence_start(text: str) -> str:
    """`text` as the start of a sentence: its first letter a capital."""
    return text[:1].upper() + text[1:]


def _name(file) -> str:
    return f"'{Path(file).name}'" if file else tr("The file")


def _sentence(text: str) -> str:
    text = " ".join(str(text).split()) if "\n" not in str(text) else str(text).strip()
    if not text:
        return ""
    text = text[0].upper() + text[1:]
    return text if text[-1] in ".!?:)'\"" else text + "."


def _technical(exc: BaseException) -> str:
    return f"{type(exc).__name__}: {exc}"


def damaged_project(path) -> str:
    """A project file that is cut short or garbled - JSON that starts as a project but
    does not parse - said with where its earlier versions are, if any were kept."""
    from . import project_backups
    kept = project_backups.history(path)
    if not kept:
        return say("file.damaged_project_no_copy", file=_name(path))
    return say("file.damaged_project", file=_name(path), newest=f"'{kept[-1].name}'",
               folder=kept[-1].parent)


def looks_like_a_project(data: bytes) -> bool:
    """Whether a file that did not parse began as a project does: a JSON object. A
    damaged project is said as damaged, anything else as not a project."""
    return data.lstrip(b"\xef\xbb\xbf \t\r\n").startswith(b"{")


def unsupported(exc, doing: str, file=None) -> str:
    """A configuration from a remote no profile knows, said for what was being done."""
    model = getattr(exc, "model", None)
    identity = getattr(exc, "identity", None)
    if identity is None:
        remote = getattr(exc, "remote", None)
        if remote:
            return say("unsupported.project")        # the id is in the details
        return say("unsupported.unknown")
    if "skin" not in identity:
        return say("unsupported.no_model", file=_name(file))
    if doing in ("write", "flash_file"):
        # tr: put into "... is a configuration for the {model}, which Afterglow cannot write yet"
        return say("unsupported.write", file=_name(file), model=model or tr(
            "remote with Logitech model number {number}", number=identity["skin"]))
    if doing == "read":
        return say("unsupported.read", model=model) if model else \
            say("unsupported.read_unknown")
    if model:
        return say("unsupported.import", model=model)
    return say("unsupported.import_unknown", skin=identity["skin"])


def why_not_written(exc: OSError) -> str:
    """Why a file could not be written to its folder, in a short sentence - for a save,
    where the folder is named already and the file's own temporary name means nothing."""
    if exc.errno in (errno.EACCES, errno.EPERM, errno.EROFS):
        return tr("Afterglow is not allowed to write in that folder.")
    if exc.errno == errno.ENOSPC:
        return tr("The disk is full.")
    if exc.errno == errno.ENOENT:
        return tr("That folder is not there any more.")
    return _sentence((exc.strerror or str(exc)))


def _os_error(exc: OSError, file) -> str:
    named = _name(exc.filename or file)
    if exc.errno == errno.ENOENT:
        return say("file.gone", file=named)
    if exc.errno in (errno.EACCES, errno.EPERM, errno.EROFS):
        return say("file.no_permission", file=named)
    if exc.errno == errno.ENOSPC:
        return say("file.disk_full", file=named)
    if not (exc.filename or file):
        named = tr("the file")
    return say("file.os", file=named, reason=(exc.strerror or str(exc)).lower())


def explain(exc: BaseException, doing: str = "other", file=None) -> Said:
    """`exc` as the person reads it, while `doing` (a `doing.*` key: build, import,
    open, read, write...) `file` (a path, or None)."""
    from . import limits, remotes, space
    headline = say(f"doing.{doing}" if f"doing.{doing}" in TEXT else "doing.other",
                   file=_name(file))
    technical = _technical(exc)
    if isinstance(exc, Problem):
        return Said(str(exc), exc.details or technical, exc.fault)
    if isinstance(exc, limits.TooMuch | space.TooBig):    # said whole: what, and what to do
        return Said(str(exc), technical)
    if isinstance(exc, remotes.NotBuildable | remotes.NotWritable):
        return Said(str(exc), technical)
    if isinstance(exc, remotes.UnknownRemote):
        details = technical
        if getattr(exc, "identity", None) and doing in ("import", "open"):
            details = say("unsupported.keep") + "\n\n" + technical
        return Said(unsupported(exc, doing, file), details)
    from . import concord
    if isinstance(exc, concord.RemoteError | concord.NotAvailable):
        return Said(str(exc), getattr(exc, "details", "") or technical,
                    bool(getattr(exc, "fault", False)))
    if doing in ("lookup", "use_model") and isinstance(exc, OSError):   # the network
        return Said(say("lookup.offline"), technical)
    if isinstance(exc, FileNotFoundError | PermissionError) or (
            isinstance(exc, OSError) and exc.errno in (errno.ENOSPC, errno.EROFS)):
        return Said(_os_error(exc, file), technical)
    if isinstance(exc, zipfile.BadZipFile | zlib.error) and doing in ("import", "open"):
        return Said(say("file.damaged", file=_name(file)), technical)
    if isinstance(exc, json.JSONDecodeError | UnicodeDecodeError) and doing == "open":
        return Said(say("file.not_project", file=_name(file)), technical)
    if isinstance(exc, OSError) and exc.errno is None and not exc.filename:
        reason = _sentence(exc)         # raised with a sentence of its own, not by the OS
        if reason:
            return Said(f"{reason}\n\n{say('maybe_fault')}", technical, headline=headline)
    if isinstance(exc, OSError):
        return Said(_os_error(exc, file), technical)
    if type(exc) is ValueError or (isinstance(exc, ValueError)
                                   and not isinstance(exc, UnicodeError)):
        reason = _sentence(exc)
        if reason:
            return Said(f"{reason}\n\n{say('maybe_fault')}", technical, headline=headline)
    return Said(say("fault"), technical, fault=True, headline=headline)
