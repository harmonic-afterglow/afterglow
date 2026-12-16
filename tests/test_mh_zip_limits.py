"""A file that looks like an MH (Harmony 800) configuration is a zip, read before anything
knows whether it is one. A hostile or damaged zip must be refused by name: never read into
memory whole whatever it unpacks to, and never crash with a raw zip or zlib error."""
from __future__ import annotations

import io
import zipfile

import pytest

from afterglow import ezhex

DESCRIPTION = (b'<DESCRIPTION><INTENDED><SKIN>48</SKIN></INTENDED>'
               b'<FILE NAME="config.bin"/></DESCRIPTION>')


def _mh(write_payload) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(ezhex.MH_DESCRIPTION, DESCRIPTION)
        write_payload(archive)
    return buffer.getvalue()


def test_a_small_zip_that_unpacks_to_too_much_is_refused_by_name():
    def huge(archive):
        with archive.open("config.bin", "w", force_zip64=True) as entry:
            chunk = bytes(1 << 20)
            for _ in range((ezhex.MH_PAYLOAD_LIMIT >> 20) + 1):
                entry.write(chunk)

    raw = _mh(huge)
    assert len(raw) < 1 << 20, "the zip itself is small"
    with pytest.raises(ezhex.NotAnEzhex, match="more than any Harmony configuration"):
        ezhex.read(raw)


def test_a_damaged_configuration_entry_is_refused_by_name():
    raw = bytearray(_mh(lambda archive: archive.writestr("config.bin", bytes(range(256)) * 64)))
    # Corrupt the compressed bytes of the second entry, past its local header.
    start = raw.index(b"config.bin") + len("config.bin")
    for index in range(start + 20, start + 60):
        raw[index] ^= 0xFF
    with pytest.raises(ezhex.NotAnEzhex, match="damaged"):
        ezhex.read(bytes(raw))


def test_a_description_naming_a_missing_entry_is_refused_by_name():
    raw = _mh(lambda archive: None)
    with pytest.raises(ezhex.NotAnEzhex, match="not in the file"):
        ezhex.read(raw)


def test_a_sound_mh_file_still_reads():
    raw = _mh(lambda archive: archive.writestr("config.bin", b"\x01\x02" * 100))
    contents = ezhex.read(raw)
    assert contents.payload == b"\x01\x02" * 100
    assert b"<SKIN>48</SKIN>" in contents.header
