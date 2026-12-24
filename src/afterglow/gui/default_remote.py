"""The remote the user has: each startup and each new project are for it.

Asked once, on the first start, after the connection questions. Settings > Default
Remote changes it, and moving a project to another remote offers to make that one the
default.
"""
from __future__ import annotations

from ..i18n import tr
from ..qt.QtCore import QSettings
from ..qt.QtWidgets import QCheckBox, QMessageBox

from .remote_bar import ChooseRemoteDialog
from .tabs import remote_profiles

DEFAULT_REMOTE_KEY = "ui/default_remote"
DEFAULT_SKIN_KEY = "ui/default_remote_skin"     # which of the remote's models it is
ASKED_KEY = "ui/default_remote_asked"
OFFER_NEVER_KEY = "ui/default_remote_never_offer"


def _settings(settings=None) -> QSettings:
    return settings if settings is not None else QSettings("Afterglow", "Afterglow")


def default_remote_id(settings=None) -> str | None:
    """The chosen remote, if it is still one configurations can be built for."""
    chosen = _settings(settings).value(DEFAULT_REMOTE_KEY, "", type=str)
    return chosen if chosen in {profile.id for profile in remote_profiles()} else None


def default_remote_skin(settings=None) -> int | None:
    """Which model of the default remote it is - a 600 rather than a 650 - when one was
    picked and is still the default's."""
    store = _settings(settings)
    remote_id = default_remote_id(store)
    skin = store.value(DEFAULT_SKIN_KEY, 0, type=int)
    profile = next((p for p in remote_profiles() if p.id == remote_id), None)
    return skin if profile is not None and skin in getattr(profile, "skins", ()) else None


def set_default_remote(remote_id: str, settings=None, skin: int | None = None) -> None:
    store = _settings(settings)
    store.setValue(DEFAULT_REMOTE_KEY, remote_id)
    if skin is None:
        store.remove(DEFAULT_SKIN_KEY)
    else:
        store.setValue(DEFAULT_SKIN_KEY, int(skin))
    store.setValue(ASKED_KEY, True)
    store.sync()


def choose_default_remote(parent, settings=None) -> str | None:
    """Ask which remote the user has. The chosen id, or None if they cancelled."""
    store = _settings(settings)
    dialog = ChooseRemoteDialog(
        remote_profiles(), tr("Your remote"),
        tr("Which Harmony do you have? Each new project is made for this remote, unless you choose "
           "another. Settings > Default Remote changes it later."), parent,
        selected=default_remote_id(store),
        selected_skin=default_remote_skin(store))
    chosen = dialog.chosen() if dialog.exec() else None
    if chosen:
        set_default_remote(chosen, store, dialog.chosen_skin())
    return chosen


def ask_at_first_start(parent, settings=None) -> str | None:
    """Ask once, when there is a choice to make. The chosen id, or None."""
    store = _settings(settings)
    if store.value(ASKED_KEY, False, type=bool) or len(remote_profiles()) < 2:
        return None
    chosen = choose_default_remote(parent, store)
    store.setValue(ASKED_KEY, True)             # a cancel is an answer too
    store.sync()
    return chosen


def offer_after_change(parent, profile, settings=None, skin=None) -> bool:
    """After a project moved to `profile` - the model `skin` names - offer to make it
    the default. True if made. The skin goes with it: a 600 owner's default stays a 600."""
    from .. import remotes
    store = _settings(settings)
    if (profile.id == default_remote_id(store) and skin == default_remote_skin(store)) or \
            store.value(OFFER_NEVER_KEY, False, type=bool):
        return False
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Icon.Question)
    box.setWindowTitle(tr("Default remote"))
    name = remotes.model_name(profile, skin)
    # said as part of the move just saved: asked on its own, after a save, it read as a
    # question from nowhere
    box.setText(tr("The project is saved for the {model}. Make the {model} your default remote as "
                   "well?", model=name))
    box.setInformativeText(tr("New projects are then made for it. Settings > Default Remote "
                              "changes it later."))
    box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
    never = QCheckBox(tr("Don't ask again"))
    box.setCheckBox(never)
    answer = box.exec()
    if never.isChecked():
        store.setValue(OFFER_NEVER_KEY, True)
        store.sync()
    if answer == QMessageBox.StandardButton.Yes:
        set_default_remote(profile.id, store, skin if skin in profile.skins else None)
        return True
    return False
