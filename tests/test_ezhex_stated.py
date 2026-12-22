"""What a configuration header states (ezhex.stated), which every remote's pre-write check
compares with the attached remote. A Harmony 1000 build's short header leaves BOARD and
SOFTWARETYPE out of its <INTENDEDVERSION> and so states neither; nothing else may get
quieter: arch and skin are always stated, and a file with no <INTENDEDVERSION> at all (a
firmware update) states what it always did."""
from __future__ import annotations

import re

import pytest

from afterglow import ezhex, remotes

ALL = ("arch", "skin", "flash", "board", "software_type")


@pytest.mark.parametrize("remote", ["harmony-900", "harmony-one"])
def test_a_full_header_states_every_field(remote):
    profile = remotes.get(remote)
    assert ezhex.stated(ezhex.header_for_profile(profile, 10, 1)) == ALL


def test_the_1000_s_short_header_states_no_board_or_software_type():
    header = ezhex.read(ezhex.wrap(b"PK\x03\x04", remotes.get("harmony-1000"))).header
    assert ezhex.stated(header) == ("arch", "skin", "flash")


def test_leaving_out_protocol_or_skin_never_unstates_them():
    """A header missing PROTOCOL and SKIN still states both, so the checks refuse it for
    not saying them rather than letting it pass."""
    header = ezhex.read(ezhex.wrap(b"PK\x03\x04", remotes.get("harmony-1000"))).header
    bare = re.sub(rb"\s*<(PROTOCOL|SKIN)>[^<]*</\1>", b"", header)
    assert b"<SKIN>" not in bare and b"<PROTOCOL>" not in bare
    assert {"arch", "skin"} <= set(ezhex.stated(bare))
    assert "skin" not in remotes.identity_of(bare)
    with pytest.raises(remotes.UnknownRemote):
        remotes.identify(bare)


def test_a_header_with_no_intended_version_states_everything_as_before():
    """A missing tag counts as unstated only inside an <INTENDEDVERSION> that is there;
    a header without one keeps every field, so its pre-write check is no quieter."""
    header = (b'<?xml version="1.0"?>\r\n<INFORMATION>\r\n'
              b"    <TYPE>Firmware_Main</TYPE>\r\n"
              b"    <BINARYDATASIZE>4</BINARYDATASIZE>\r\n"
              b"    <CHECKSUM>0</CHECKSUM>\r\n</INFORMATION>\r\n")
    assert ezhex.stated(header) == ALL
