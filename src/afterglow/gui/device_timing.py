"""The Timing page of the wizard and the editor: how long the remote waits for a device."""
from ..i18n import later, tr, translated
from ..qt.QtWidgets import QCheckBox, QFormLayout, QLabel, QSpinBox, QWizardPage

from .. import project_devices
from .widgets import sep

# Each timing field: when to change it. The values come from the device
# database or an imported configuration, so the help says what going wrong looks like
# rather than what the number is - that is the only reason to touch one. Each field's
# name is project_devices.FIELD_NAMES's, the one the build's refusals use.
TIMING_HELP = {
    "power_delay": later("Raise it if the device misses its input or first command after switching "
                         "on."),
    "press_presilence": later("Raise it if the first command after another device's is missed."),
    "press_interkey": later("Raise it if the device misses digits or repeated presses."),
    "hold_presilence": later("Raise it if holding a key does nothing at first."),
    "hold_interkey": later("Lower it for faster volume while a key is held; raise it if the device "
                           "skips."),
    "input_delay": later("Raise it if the command after an input switch is missed."),
    "app_power_delay": later("For smart TVs: how long after switching on its apps, such as "
                             "Netflix, answer. Used only for inputs marked App."),
    "inter_device_delay": later("Raise it if the next device in an activity misses its command "
                                "after this one's."),
}


class TimingPage(QWizardPage):
    def __init__(self, existing, parent=None, fields=None, defaults=None):
        super().__init__(parent)
        self.setTitle(tr("Timing"))
        # What is handed back: the fields this remote's builder uses, and whatever the
        # device had already. A save used to add every field at its default, which a
        # later move to another remote would take for the owner's own values.
        self._kept = None if fields is None else set(fields) | set(existing)
        self.setSubTitle(
            tr("These come from the device database or your imported configuration and are right "
               "for most devices. Change one only when the device misses commands or is not ready "
               "in time."))
        layout = QFormLayout(self)
        self._help = {}

        self.always_on = QCheckBox(
            tr("Always on: activities never switch this device off"))
        # None is an imported device with no AlwaysOn at all, which the remote treats
        # unlike false; it stays None unless the box is actually changed.
        self._always_on_absent = "always_on" in existing and existing["always_on"] is None
        self.always_on.setChecked(bool(existing.get("always_on", False)))
        self.always_on.toggled.connect(lambda _on: setattr(self, "_always_on_absent", False))
        layout.addRow(self.always_on)
        self._help["always_on"] = self._explain(
            layout, tr("For something that stays on, such as a receiver that is never switched off "
                       "at the wall."))
        layout.addRow(sep())

        def spin(key, top, step, value):
            box = QSpinBox()
            # never below what the device has: an imported wait longer than the box
            # offers (a projector's 45 s warm-up) must survive a save made for another reason
            box.setRange(0, max(top, int(value or 0)))
            box.setSingleStep(step)
            box.setSuffix(" ms")
            box.setValue(value)
            label = translated(project_devices.FIELD_NAMES[key]) + ":"
            help_text = translated(TIMING_HELP[key])
            layout.addRow(label, box)
            self._help[key] = self._explain(layout, help_text)
            return box

        self.pwr_delay = spin("power_delay", 30000, 500, existing.get("power_delay", 1500))
        self.pre_sil = spin("press_presilence", 5000, 50,
                            existing.get("press_presilence", 1000))
        # what the remote's builder uses for a device with none: 500 ms on most, the
        # send's own 100 ms gate on the 650 and 700 (their interface.timing_defaults)
        self._interkey_default = (defaults or {}).get("press_interkey", 500)
        # only where the remote says what its builder uses: elsewhere a save writes the
        # 500 shown, as it always has
        self._interkey_own_default = "press_interkey" in (defaults or {})
        # None is a device that names no pause, which the builder fills with its own
        # default; it stays None unless the box is set to something else.
        self._interkey_absent = existing.get("press_interkey") is None
        self.inter_key = spin("press_interkey", 2000, 50, self._interkey_default
                              if self._interkey_absent else existing["press_interkey"])
        # The press-and-HOLD pair, which governs how fast volume and channel ramp when
        # a key is held down. Every dump agrees on 50/100, but they are per-device
        # values in the format, and they were previously written as constants.
        self.hold_sil = spin("hold_presilence", 2000, 10,
                             existing.get("hold_presilence", 50))
        self.hold_key = spin("hold_interkey", 2000, 10, existing.get("hold_interkey", 100))
        # How long the device needs after switching inputs before the next command, and
        # after switching on before its online apps (Netflix) answer - Logitech's own
        # figures for a catalogue device; 0 waits for nothing.
        self.input_delay = spin("input_delay", 30000, 100, existing.get("input_delay") or 0)
        self.app_delay = spin("app_power_delay", 120000, 1000,
                              existing.get("app_power_delay") or 0)
        # How long an activity waits after this device's commands before the next
        # device's - Logitech's InterDeviceDelay, which a remote keeping it per device has.
        self.inter_device = spin("inter_device_delay", 30000, 100,
                                 existing.get("inter_device_delay", 500))

        self._boxes = {"power_delay": self.pwr_delay, "press_presilence": self.pre_sil,
                       "press_interkey": self.inter_key, "hold_presilence": self.hold_sil,
                       "hold_interkey": self.hold_key, "input_delay": self.input_delay,
                       "app_power_delay": self.app_delay,
                       "inter_device_delay": self.inter_device}
        # what the page opened with, for a model picked after another (load_template)
        self._opened = ({key: box.value() for key, box in self._boxes.items()},
                        self._always_on_absent)

        # Only the fields this remote's builder uses (its profile's `interface.timing`);
        # the rest keep their values, so collecting hands back what was there.
        if fields is not None:
            for key, widget in (("always_on", self.always_on), ("power_delay", self.pwr_delay),
                                ("press_presilence", self.pre_sil),
                                ("press_interkey", self.inter_key),
                                ("hold_presilence", self.hold_sil),
                                ("hold_interkey", self.hold_key),
                                ("input_delay", self.input_delay),
                                ("app_power_delay", self.app_delay),
                                ("inter_device_delay", self.inter_device)):
                layout.setRowVisible(widget, key in fields)
                layout.setRowVisible(self._help[key], key in fields)

    @staticmethod
    def _explain(layout, text):
        note = QLabel(text)
        note.setWordWrap(True)
        note.setStyleSheet("color: gray;")
        layout.addRow(note)
        return note

    def values(self) -> dict:
        """The timing fields as a project device keeps them."""
        values = {
            "always_on": None if self._always_on_absent else self.always_on.isChecked(),
            "power_delay": self.pwr_delay.value(),
            "press_presilence": self.pre_sil.value(),
            "press_interkey": None if (
                self._interkey_own_default and self._interkey_absent
                and self.inter_key.value() == self._interkey_default)
                else self.inter_key.value(),
            "hold_presilence": self.hold_sil.value(),
            "hold_interkey": self.hold_key.value(),
            "input_delay": self.input_delay.value(),
            "app_power_delay": self.app_delay.value(),
            "inter_device_delay": self.inter_device.value(),
        }
        if values["press_interkey"] is None:
            del values["press_interkey"]          # left out, as the device had it
        if self._kept is None:
            return values
        return {key: value for key, value in values.items() if key in self._kept}

    def load_template(self, t):
        """A device that is always on, or needs a long warm-up, says so itself - and
        every other timing the model brings: the database's inter-key delay was left at
        the box's 500 ms, so digits a slower device needs 800 ms between were missed.
        One it does not bring is what the page opened with, not what a model picked
        before it brought."""
        opened, always_on_absent = self._opened
        self.always_on.setChecked(bool(t.get("always_on")))
        if t.get("always_on") is None:
            self._always_on_absent = always_on_absent
        for key, box in self._boxes.items():
            box.setValue(int(opened[key] if t.get(key) is None else t[key]))
