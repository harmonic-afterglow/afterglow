"""What the owner did to a device in its dialog, and the question before it is replaced.

A model picked fills every page of the wizard or the editor. Codes learned from a remote
can be an hour's work, and a second model picked took them away without a word. So each
dialog keeps how its pages were when they were last filled (``state``), and another
choice asks first when they are not like that any more (``may_replace``). The name is not
asked about: one typed by hand is kept whatever is picked.
"""
from __future__ import annotations

from ..i18n import later, tr, translated, trn
from ..qt.QtWidgets import QMessageBox

from .device_layout_page import apply_pages

# the pages' parts, as the question names them
PARTS = {"commands": later("its commands, keys or power"),
         "inputs": later("its inputs or channel numbers"),
         "timing": later("its timing"), "properties": later("its advanced settings"),
         "screen": later("its page on the screen"), "layouts": later("its Sound or Picture page"),
         "identity": later("its type, manufacturer or model")}


def state(dialog) -> dict:
    """What the pages of a DeviceWizard or DeviceEditor say now, part by part."""
    identity, commands = dialog.page_identity, dialog.page_cmds
    own = commands.brought_in()
    inputs: dict = {}
    dialog.page_inputs.apply(inputs)
    out = {"codes": own,
           "commands": ([row for row in commands.get_commands() if row[0] not in own],
                        commands.power_fields()),
           "inputs": inputs, "timing": dialog.page_timing.values(),
           "properties": dialog.page_props.values(),
           "identity": (identity.chosen_type(), identity.mfr_edit.text(),
                        identity.model_edit.text())}
    screen = getattr(dialog, "page_screen", None)
    if screen is not None:
        out["screen"] = {}
        screen.apply(out["screen"])
    layouts = getattr(dialog, "layout_pages", None)
    if layouts:
        kept = {"type": identity.chosen_type(), "commands": commands.get_commands()}
        apply_pages(layouts, kept)
        out["layouts"] = {key: kept.get(key) for key in ("layouts", "layout_buttons")}
    return out


def changed(before: dict, now: dict) -> list[str]:
    """What the owner changed between two states, in words."""
    codes, said = now["codes"], []
    if codes:
        names = ", ".join(codes[:5]) + (", ..." if len(codes) > 5 else "")
        said.append(trn("{n} code you brought in ({names})", "{n} codes you brought in ({names})",
                        len(codes), names=names))
        # a code put on a command the model had leaves that row out of the rest
        rows, power = before["commands"]
        before = {**before, "commands": ([row for row in rows if row[0] not in codes], power)}
    return said + [translated(words) for part, words in PARTS.items()
                   if now.get(part) != before.get(part)]


def may_replace(dialog, before: dict, lost_by: str, button: str) -> bool:
    """Whether the pages may be filled anew: at once when the owner changed nothing on
    them, else as answered. Keeping is the default, and what closing the box means.
    `lost_by` says that going on loses them, `button` goes on."""
    lost = changed(before, state(dialog))
    if not lost:
        return True
    box = QMessageBox(dialog)
    box.setIcon(QMessageBox.Icon.Question)
    box.setWindowTitle(tr("Keep your changes?"))
    box.setText(tr("You changed this device yourself:") + "\n\n"
                + "\n".join(f"- {what}" for what in lost))
    box.setInformativeText(lost_by)
    keep = box.addButton(tr("Keep my changes"), QMessageBox.ButtonRole.RejectRole)
    replace = box.addButton(button, QMessageBox.ButtonRole.DestructiveRole)
    box.setDefaultButton(keep)
    box.setEscapeButton(keep)
    box.exec()
    return box.clickedButton() is replace
