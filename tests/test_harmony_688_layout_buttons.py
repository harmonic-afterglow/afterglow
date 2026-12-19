"""An activity's Sound and Picture pages on the 688 family take every button its own page
takes: the editor stores a button as a dict, a command or a macro, and a build once
stopped on one there with KeyError 0 (a 659, 2026-12-19)."""
from datetime import datetime

from afterglow.backends.harmony_688 import activities, bmbm, generate, keys
from test_harmony_688_generate import receiver, television

BUILT = datetime(2026, 12, 19, 1, 24)

SOUND_PAGE = [
    {"label": "Loud", "macro": [["command", "3", "VolumeUp"], ["delay", "3", 300],
                                ["command", "3", "VolumeUp"]]},
    {"label": "Quiet", "device": "3", "command": "VolumeDown"},
    None,
    ["Mute", "3", "Mute"],
    {"label": "Nothing", "macro": []},
]


def watching():
    return {"label": "Watch", "type": "VirtualTelevisionN", "display": "1", "control": "1",
            "volume": "3", "power_on_devices": ["1", "3"],
            "layouts": {"sound": {"device": "3", "soft_buttons": SOUND_PAGE}}}


def planned(keypad=keys.H659):
    devices = [television(), receiver()]
    plan = [generate._device_plan(device, keypad=keypad) for device in devices]
    return activities.plan({"devices": devices, "activities": [watching()]}, plan, keypad)


def test_a_sound_page_takes_a_macro_a_command_and_a_list_button_as_the_activity_does():
    out = planned()
    page = out["activities"][0]["layouts"]["sound"]["page"]
    assert page == [("Loud", [("send", 1, "VolumeUp"), ("wait", 1, 300),
                              ("send", 1, "VolumeUp")]),
                    ("Quiet", [("send", 1, "VolumeDown")]),
                    ("Mute", [("send", 1, "Mute")])]
    # a button with nothing to send is left off, with a note, as on the activity's page
    assert any("sound layout button 'Nothing'" in note and "left off" in note
               for note in out["skipped"])


def test_a_659_builds_with_a_sequence_on_its_sound_page():
    skipped = []
    payload = generate.platform(BUILT, [television(), receiver()], activities=[watching()],
                                skipped=skipped, keypad=keys.H659)
    layout = bmbm.read(payload)
    assert bmbm.write(layout) == payload
    assert b"Loud" in layout.payload and b"Quiet" in layout.payload
