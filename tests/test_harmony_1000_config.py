"""The Harmony 1000's configuration file: Java serialisation and the jar around it.

The reader and writer are checked against a stream real Java wrote
(tests/fixtures/java-serialisation, its source beside it) and, when the maintainer has one,
against a real configuration Logitech's server built (`configs/1000/`): every serialised
file in it must come back byte for byte.
"""
from pathlib import Path

import pytest

from afterglow.backends.harmony_1000 import config, jser

FIXTURES = Path(__file__).parent / "fixtures" / "java-serialisation"
CONFIGS = sorted((Path(__file__).resolve().parent.parent / "configs" / "1000")
                 .glob("*/Config.EzHex"))
needs_config = pytest.mark.skipif(not CONFIGS,
                                  reason="no Harmony 1000 configuration in configs/1000")


def java_stream() -> bytes:
    return bytes.fromhex((FIXTURES / "fixture.hex").read_text().strip())


# -- Java serialisation ------------------------------------------------------------------------

def test_a_stream_java_wrote_reads_and_writes_back_byte_for_byte():
    raw = java_stream()
    assert jser.write(jser.read(raw)) == raw


def test_the_stream_reads_as_the_objects_java_wrote():
    ext, names, custom, trailing = jser.read(java_stream())

    # an Externalizable: its writeExternal output, raw bytes joined across 1024-byte chunks
    assert ext.classname == "Fixture$Ext" and ext.desc.externalizable
    raw, mapping = ext.external
    assert raw[:4] == (-1).to_bytes(4, "big", signed=True) and len(raw) == 4 + 2 + 26 + 3000
    assert mapping.classname == "java.util.HashMap"

    # a String[] with a string holding NUL and a character outside the BMP (modified UTF-8)
    assert names.desc.name == "[Ljava.lang.String;"
    assert names.items[1] == "shared \x00 nul \U0001F600 café" and names.items[2] is None

    # a class with writeObject over a plain superclass: both classes' fields, then its data
    values = custom.values()
    assert values["a"] == 5 and values["label"] == "base"
    assert (values["d"], values["f"], values["j"], values["z"]) == (1.5, -0.25, -2, True)
    assert values["ints"].items == [1, -2, 3]
    assert custom.data[1].annotation == [b"\x00\x09", "after"]

    # what was written once and referred to after is one object
    listed = next(item for item in mapping.custom()
                  if isinstance(item, jser.JObject) and item.classname == "java.util.ArrayList")
    assert listed.custom()[1] is names.items[1] and listed.custom()[3] is custom
    assert values["shared"] is names.items[1]

    assert trailing == (77).to_bytes(4, "big")


def test_one_object_written_twice_is_written_once_and_referred_to():
    desc = jser.ClassDesc("[Ljava.lang.String;", 1, jser.SC_SERIALIZABLE)
    text = jser.JString("same")
    stream = jser.write([jser.JArray(desc, [text, text, jser.JString("same")])])
    items = jser.read(stream)[0].items
    assert items[0] is items[1] and items[2] is not items[0] and items[2] == "same"
    assert stream.count(b"same") == 2


def test_raw_data_over_1024_bytes_is_written_in_chunks_java_would_write():
    stream = jser.write([bytes(range(256)) * 9])          # 2304 bytes: 1024 + 1024 + 256
    assert stream[4] == jser.TC_BLOCKDATALONG and stream[5:9] == (1024).to_bytes(4, "big")
    assert jser.read(stream) == [bytes(range(256)) * 9]


def test_bytes_that_are_not_a_java_stream_are_refused():
    with pytest.raises(jser.JavaStreamError):
        jser.read(b"PK\x03\x04")
    with pytest.raises(jser.JavaStreamError):
        jser.read(java_stream()[:-40])
    # an array claiming more elements than the stream has left
    corrupt = bytes.fromhex("aced0005") + bytes((jser.TC_ARRAY, jser.TC_CLASSDESC)) + \
        b"\x00\x02[I" + bytes(8) + b"\x02\x00\x00" + bytes((jser.TC_ENDBLOCKDATA,
                                                           jser.TC_NULL)) + b"\x7f\xff\xff\xff"
    with pytest.raises(jser.JavaStreamError, match="overruns"):
        jser.read(corrupt)


# -- the jar ---------------------------------------------------------------------------------

def tiny() -> config.Configuration:
    out = config.Configuration()
    out.put("META-INF/MANIFEST.MF", b"Manifest-Version: 1.0\r\nSkin: 49\r\nArchitecture: 11\r\n")
    out.put(config.CONTEXT_MAIN, b"\xca\xfe\xba\xbe")
    out.put(config.USER_CONFIGURATION, jser.write([b"\x00"]))
    out.put("data/SsIr.bin", b"\x00" * 6)
    out.put("data/SsRf.bin", b"\x00" * 19)
    out.put("sound/DeleteMe", b"")
    return out


def test_a_configuration_writes_and_reads_back_with_its_manifest_and_no_folders():
    built = tiny()
    again = config.read(config.write(built))
    assert again.names() == built.names()
    # the remote takes every entry under data/menu/ for a screen, a folder too
    assert not any(name.endswith("/") for name in again.names())
    assert again.manifest()["Skin"] == "49" and again.manifest()["Architecture"] == "11"
    assert again.problems() == []


def test_what_the_remote_needs_is_checked():
    built = tiny()
    built.remove("sound/DeleteMe")
    built.remove("data/SsRf.bin")
    problems = " ".join(built.problems())
    assert "data/SsRf.bin" in problems and "sound/" in problems


# -- a real configuration -----------------------------------------------------------------------

@needs_config
@pytest.mark.parametrize("path", CONFIGS, ids=lambda p: p.parent.name)
def test_every_serialised_file_of_a_real_configuration_comes_back_byte_for_byte(path):
    configuration = config.read(path)
    streams = [entry for entry in configuration.entries
               if entry.data[:2] == b"\xac\xed"]
    assert len(streams) > 1
    for entry in streams:
        assert jser.write(jser.read(entry.data)) == entry.data, entry.name


@needs_config
@pytest.mark.parametrize("path", CONFIGS, ids=lambda p: p.parent.name)
def test_a_real_configuration_rewritten_keeps_every_entry(path):
    configuration = config.read(path)
    again = config.read(config.write(configuration))
    assert again.names() == configuration.names()
    assert all(a.data == b.data and a.date_time == b.date_time
               for a, b in zip(configuration.entries, again.entries))
    assert again.problems() == []
    assert configuration.user_configuration().classname.endswith("context.Context")
    assert configuration.menus() and configuration.menu(configuration.menus()[0])
