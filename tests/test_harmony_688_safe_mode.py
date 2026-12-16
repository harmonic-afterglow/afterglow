"""A 688-family remote in Safe Mode is still that remote.

Held Off (or OK, or Left) while the batteries go in, a 688 stays in its boot block, which
answers USB as "Harmony Bootloader" and says software type 3 instead of 0, firmware 3.0, and
skin 10 whatever the remote's own skin is - both are constants in the boot block (688 boot
block 0x0028CE; read on hardware 2026-12-16). It must be taken for the remote it is, so a
configuration that does not start can be replaced from Safe Mode, and a backup read there
(software type 3 in its header) must go back on, in Safe Mode or out of it.
"""
from __future__ import annotations

from afterglow import concord, remotes

NORMAL = {"arch": 7, "skin": 10, "software_type": 0, "flash": "0x01:0x4c",
          "board": "0.6.0", "firmware": "3.0", "model": "Harmony 688", "can_write": True}
SAFE = {**NORMAL, "software_type": 3}


def _file(tmp_path, skin=10, software_type=0, name="b.ezhex"):
    header = ("<INFORMATION><INTENDEDVERSION><PROTOCOL>7</PROTOCOL>"
              f"<SKIN>{skin}</SKIN><FLASH>0x01:0x4C</FLASH><BOARD>0.5.0</BOARD>"
              f"<SOFTWARETYPE>{software_type}</SOFTWARETYPE></INTENDEDVERSION>"
              "</INFORMATION>\r\n").encode()
    path = tmp_path / name
    path.write_bytes(header + bytes(64))
    return path


def test_the_688_in_safe_mode_is_the_688():
    profile = remotes.get("harmony-688")
    assert profile.matches(SAFE) and profile.in_safe_mode(SAFE)
    assert not profile.in_safe_mode(NORMAL)
    assert profile.identity_mismatches(SAFE, require_all=True) == []
    assert concord._in_safe_mode(SAFE)


def test_a_configuration_goes_onto_a_remote_in_safe_mode(tmp_path):
    assert concord.file_mismatches(_file(tmp_path), SAFE) == []


def test_another_skin_of_the_family_goes_on_though_the_boot_block_says_10(tmp_path):
    """A 676 (skin 12) or 670 (skin 50) in Safe Mode reports the boot block's 10."""
    for skin in (9, 12, 50, 58):
        assert concord.file_mismatches(_file(tmp_path, skin=skin), SAFE) == []


def test_a_backup_read_in_safe_mode_goes_back_on(tmp_path):
    backup = _file(tmp_path, software_type=3)
    assert remotes.identify(backup.read_bytes()[:400]).id == "harmony-688"
    assert concord.file_mismatches(backup, SAFE) == []
    assert concord.file_mismatches(backup, NORMAL) == []
