"""A 5xx has no device types: the Type box is hidden and empty. A device added there from
the catalogue was saved with type "", erasing its catalogue type, so after Change Remote
to a 900 or 1100 the device had none."""
from __future__ import annotations


def test_a_device_added_on_a_remote_without_types_keeps_its_catalogue_type(qapp_or_skip):
    from afterglow.gui.device_identity import IdentityPage
    page = IdentityPage({}, project={"settings": {"remote": "harmony-555"}})
    assert not page._types
    page.apply_template({"label": "Living Room TV", "type": "Television", "mfr": "Sony"})
    assert page.chosen_type() == "Television"


def test_a_remote_with_types_saves_the_one_chosen(qapp_or_skip):
    from afterglow.gui.device_identity import IdentityPage
    page = IdentityPage({"type": "Television"}, project={"settings": {"remote": "harmony-900"}})
    assert page.chosen_type() == "Television"
