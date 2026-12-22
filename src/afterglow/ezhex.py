#!/usr/bin/env python3
"""The `.ezhex` container: an XML header and a configuration payload.

Format reference: docs/harmony_pk/ezhex.md

This module handles the envelope and delegates the payload to the backend named by the
remote's profile (see afterglow.payloads).

    python -m afterglow.ezhex unpack configs/mine/dump.ezhex  out_dir
    python -m afterglow.ezhex pack   src_dir     out.ezhex
    python -m afterglow.ezhex verify out.ezhex
"""
import argparse
import os
import re

from . import payloads

CLOSE = b"</INFORMATION>"

class NotAnEzhex(ValueError):
    """The file has no <INFORMATION> header, so it is not a configuration container."""


def _split(raw):
    """(header, payload offset, declared payload size, declared checksum).

    The payload starts immediately after `</INFORMATION>` and its line ending. This used
    to search for the ZIP local-file magic instead, which quietly made the container
    ZIP-only: a Harmony One config, whose payload begins ``GSPM``, was reported as "not
    an ezhex". The envelope must not care what is inside it.
    """
    end = raw.find(CLOSE)
    if end < 0:
        raise NotAnEzhex("no <INFORMATION> header: not an ezhex")
    start = end + len(CLOSE)
    while start < len(raw) and raw[start] in (13, 10):     # skip the header's line ending
        start += 1
    size = re.search(rb"<BINARYDATASIZE>(\d+)", raw[:start])
    cks = re.search(rb"<CHECKSUM>(\d+)", raw[:start])
    return (raw[:start], start,
            int(size.group(1)) if size else len(raw) - start,
            int(cks.group(1)) if cks else None)

# Concordance's other configuration file: for a remote that speaks its MH protocol (the
# Harmony 800), a zip of `Description.xml` - which file goes where, its checksum, and the
# skin it is intended for - and that file, the remote's image (libconcord/xml_headers.h).
MH_DESCRIPTION = "Description.xml"
# What a header made for an MH configuration says, so it can be told from an `.ezhex`'s:
# it states the skin and nothing else (`stated`).
MH_MARK = b"<MHCONFIGURATION/>"
IDENTITY_FIELDS = ("arch", "skin", "flash", "board", "software_type")


class Contents(tuple):
    """A configuration file's (header, payload, declared checksum, bytes outside the
    payload - negative for a file short of the payload it declares): what every reader of
    a file wants, whichever kind of file it is."""
    __slots__ = ()

    def __new__(cls, header, payload, declared, outside):
        return super().__new__(cls, (header, payload, declared, outside))

    header = property(lambda self: self[0])
    payload = property(lambda self: self[1])
    declared = property(lambda self: self[2])
    outside = property(lambda self: self[3])


def read(raw: bytes) -> Contents:
    """The header and payload of a configuration file: an `.ezhex`, or the zip Concordance
    writes to an MH remote. An MH file's header is made from its `Description.xml`, and its
    declared checksum is the `.ezhex` one of the image when the description's own checksum
    holds, None when it does not - so one check serves both kinds."""
    if raw[:4] == b"PK\x03\x04":
        mh = _mh(raw)
        if mh is not None:
            return mh
    header, start, size, declared = _split(raw)
    payload = raw[start:start + size]
    # bytes past the declared payload, or how many it is short of it, negative
    return Contents(header, payload, declared, len(raw) - (start + size))


def stated(header: bytes) -> tuple[str, ...]:
    """The identity fields a file of this header can say: an MH configuration's
    description names only the skin; an `.ezhex` header all of them but one it leaves
    empty - a build for a remote whose profile names no board or flash (the 650's, whose
    boards differ remote to remote) says nothing of it rather than something false."""
    if MH_MARK in header:
        return ("skin",)
    intended = header.split(b"<INTENDEDVERSION>", 1)[-1].split(b"</INTENDEDVERSION>", 1)[0]
    blank = {field for field, tag in (("flash", b"FLASH"), ("board", b"BOARD"))
             if re.search(rb"<%s>\s*</%s>" % (tag, tag), intended)}
    # a short header (`wrap`) leaves a field out of its <INTENDEDVERSION> altogether: it
    # says nothing of it either. Only inside a block that is there: a file with none (a
    # firmware update) states what it always did, so its pre-write check stays as loud.
    if b"<INTENDEDVERSION>" in header:
        blank |= {field for field, tag in (("board", b"BOARD"),
                                           ("software_type", b"SOFTWARETYPE"))
                  if b"<%s>" % tag not in intended}
    return tuple(field for field in IDENTITY_FIELDS if field not in blank)


# The most an MH file's entries may unpack to. The 800's whole flash is a few megabytes,
# so these leave room for any real file while keeping a hostile one (a small zip that
# unpacks to gigabytes) from filling the memory.
MH_DESCRIPTION_LIMIT = 1 << 20
MH_PAYLOAD_LIMIT = 64 << 20


def _mh_entry(archive, name: str, limit: int) -> bytes:
    """One entry of an MH zip, refused by name when it is too large or damaged. zipfile
    reads no more than an entry's stated size, so checking that size bounds the read."""
    import zipfile
    import zlib
    size = archive.getinfo(name).file_size
    if size > limit:
        raise NotAnEzhex(f"{name} in this file unpacks to {size} bytes, more than any "
                         f"Harmony configuration ({limit} at most)")
    try:
        return archive.read(name)
    except (zipfile.BadZipFile, zlib.error, EOFError, NotImplementedError,
            RuntimeError) as exc:
        raise NotAnEzhex(f"{name} in this file is damaged: {exc}") from exc


def _mh(raw: bytes) -> Contents | None:
    import io
    import zipfile
    try:
        archive = zipfile.ZipFile(io.BytesIO(raw))
        archive.getinfo(MH_DESCRIPTION)
    except (zipfile.BadZipFile, KeyError):
        return None
    description = _mh_entry(archive, MH_DESCRIPTION, MH_DESCRIPTION_LIMIT)
    entry = re.search(rb'<FILE NAME="([^"]+)"', description)     # the one file it sends
    if entry is None:
        raise NotAnEzhex(f"{MH_DESCRIPTION} names no configuration in it")
    name = entry.group(1).decode("utf-8", "replace")
    try:
        archive.getinfo(name)
    except KeyError:
        raise NotAnEzhex(f"{MH_DESCRIPTION} names {name}, which is not in the file") from None
    payload = _mh_entry(archive, name, MH_PAYLOAD_LIMIT)
    skin = re.search(rb"<INTENDED>\s*<SKIN>(\d+)</SKIN>", description)
    header = (b"<INFORMATION>" + MH_MARK + b"<INTENDEDVERSION>"
              + (b"<SKIN>" + skin.group(1) + b"</SKIN>" if skin else b"")
              + b"</INTENDEDVERSION></INFORMATION>")
    return Contents(header, payload, checksum(payload) if _mh_checksum_holds(
        description, payload) else None, 0)


def _mh_checksum_holds(description: bytes, payload: bytes) -> bool:
    """The description's XOR checksum: a two-byte seed, little end first, XORed with the
    image's bytes in pairs over LENGTH bytes, against EXPECTEDVALUE."""
    found = re.search(rb'<CHECKSUM SEED="0x([0-9a-fA-F]+)" OFFSET="0x([0-9a-fA-F]+)" '
                      rb'LENGTH="0x([0-9a-fA-F]+)" EXPECTEDVALUE="0x([0-9a-fA-F]+)" '
                      rb'TYPE="XOR"', description)
    if found is None:
        return False
    seed, offset, length, expected = (int(value, 16) for value in found.groups())
    if offset + length > len(payload):
        return False
    lanes = [seed & 0xFF, seed >> 8]
    for index, byte in enumerate(payload[offset:offset + length]):
        lanes[index % 2] ^= byte
    return (lanes[1] << 8 | lanes[0]) == expected


def checksum(payload: bytes) -> int:
    c = 0x69
    for b in payload:
        c ^= b
    return c


def backend_for(header: bytes, payload: bytes | None = None):
    """The payload type this config needs, from the remote it declares.

    When the header names no remote we ask the *bytes* what they are rather than
    assuming one architecture. Defaulting used to mean an unrecognised config was
    silently opened as a Harmony 900 payload.
    """
    from . import remotes
    try:
        return payloads.get(remotes.identify(header).payload)
    except remotes.UnknownRemote:
        if payload is None:
            raise
        return payloads.identify(payload)


def profile_of(path):
    """The remote profile a config on disk is for."""
    from . import remotes
    with open(path, "rb") as handle:
        return remotes.identify(read(handle.read()).header)


def _read_bytes(path):
    with open(path, "rb") as handle:
        return handle.read()


def _header_beside(path):
    """The `.ezhex_header` written next to an unpacked tree, or empty if there is none."""
    return _read_bytes(path) if os.path.isfile(path) else b""


def quiet(*_args) -> None:
    """A `log` for callers that want none."""


def unpack(ezhex, out_dir, log=print):
    """``log`` is told what was found; pass `quiet` - or any callable - rather than
    redirecting stdout, which is process-wide and swallows other threads' output too."""
    raw = _read_bytes(ezhex)
    header, payload, cks, _outside = read(raw)
    calc = checksum(payload)
    log(f"payload {len(payload)} bytes | declared checksum {cks} | computed {calc} | "
          + ("OK" if calc == cks else "MISMATCH"))
    count = backend_for(header, payload).unpack(payload, out_dir)
    # Keep the original header verbatim: it identifies the remote and carries fields we
    # must not invent. pack_standalone reuses it and only refreshes size and checksum.
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, ".ezhex_header"), "wb") as handle:
        handle.write(header)
    log(f"extracted {count} entries -> {out_dir}")



# The header Logitech's own files carry, for a configuration built from scratch. What
# reads which part:
#   <INTENDEDVERSION>        the remote the file is for. Afterglow's write checks compare
#                            it with the attached remote (concord.file_mismatches,
#                            Remote._verify_intended_for), and identify() picks the
#                            profile by its <SKIN>. A field left empty says nothing.
#   <BINARYDATASIZE>         where the payload ends; libconcord finds the payload by it.
#   <CHECKSUM>               what the payload sums to (`checksum`), checked on reading.
#   <USERMESSAGES>           Logitech's desktop software's messages for a mismatched
#                            remote; nothing Afterglow or libconcord acts on.
#   <POSTOPTIONS>, <COMPLETEPOSTOPTIONS>, <SERVER> ...
#                            where Logitech's software reported a write. The service is gone
#                            and Afterglow binds none of libconcord's web calls (concord.py);
#                            kept so a built file looks like Logitech's, inert.
_EZHEX_HEADER = (
    '<?xml version="1.0"?>\r\n'
    '<INFORMATION>\r\n'
    '    <USERMESSAGES>\r\n'
    '        <USERMESSAGE>\r\n'
    '            <VERSIONS>\r\n'
    '                <VERSION>\r\n'
    '                    <PROTOCOL>{arch}</PROTOCOL>\r\n'
    '                    <SKIN>{skin}</SKIN>\r\n'
    '                    <FLASH>{flash}</FLASH>\r\n'
    '                    <BOARD>{board}</BOARD>\r\n'
    '                    <SOFTWARETYPE>{software_type}</SOFTWARETYPE>\r\n'
    '                </VERSION>\r\n'
    '            </VERSIONS>\r\n'
    '            <TYPE>DoNothing</TYPE>\r\n'
    '            <ABORTPROCESSING>True</ABORTPROCESSING>\r\n'
    '        </USERMESSAGE>\r\n'
    '        <USERMESSAGE>\r\n'
    '            <VERSIONS>\r\n'
    '                <VERSION></VERSION>\r\n'
    '            </VERSIONS>\r\n'
    '            <TYPE>Warning</TYPE>\r\n'
    '            <TEXT>This configuration file is not compatible with your Harmony Remote.</TEXT>\r\n'
    '        </USERMESSAGE>\r\n'
    '        <USERMESSAGE>\r\n'
    '            <VERSIONS>\r\n'
    '                <VERSION></VERSION>\r\n'
    '            </VERSIONS>\r\n'
    '            <TYPE>Abort</TYPE>\r\n'
    '        </USERMESSAGE>\r\n'
    '    </USERMESSAGES>\r\n'
    '    <INTENDEDVERSION>\r\n'
    '        <PROTOCOL>{arch}</PROTOCOL>\r\n'
    '        <SKIN>{skin}</SKIN>\r\n'
    '        <FLASH>{flash}</FLASH>\r\n'
    '        <BOARD>{board}</BOARD>\r\n'
    '        <SOFTWARETYPE>{software_type}</SOFTWARETYPE>\r\n'
    '    </INTENDEDVERSION>\r\n'
    '    <TRANSFERTYPE>Winsock</TRANSFERTYPE>\r\n'
    '    <CONFIGURATION>\r\n'
    '        <CONFIGOPTION>\r\n'
    '            <KEY>InstructionNoHarmony</KEY>\r\n'
    '            <TITLE>No Harmony Detected</TITLE>\r\n'
    '            <IMAGE>0</IMAGE>\r\n'
    '            <VALUE>Plug the USB cable into your Harmony, or press any button on your Harmony to wake it up.</VALUE>\r\n'
    '        </CONFIGOPTION>\r\n'
    '    </CONFIGURATION>\r\n'
    '    <POSTOPTIONS>\r\n'
    '        <SERVER>members.harmonyremote.com</SERVER>\r\n'
    '        <PATH>EasyZapper/New/ProcUpdate/Receive_Zaps.asp</PATH>\r\n'
    '        <TIMEOUT>60000</TIMEOUT>\r\n'
    '        <HEADERS>\r\n'
    '            <HEADER>\r\n'
    '                <KEY>Cookie</KEY>\r\n'
    '                <VALUE>Monster</VALUE>\r\n'
    '            </HEADER>\r\n'
    '        </HEADERS>\r\n'
    '        <PARAMETERS>\r\n'
    '            <PARAMETER>\r\n'
    '                <KEY>UserId</KEY>\r\n'
    '                <VALUE>0</VALUE>\r\n'
    '            </PARAMETER>\r\n'
    '        </PARAMETERS>\r\n'
    '    </POSTOPTIONS>\r\n'
    '    <TIPPOSTOPTIONS>\r\n'
    '        <SERVER>members.harmonyremote.com</SERVER>\r\n'
    '        <TIMEOUT>60000</TIMEOUT>\r\n'
    '        <HEADERS>\r\n'
    '            <HEADER>\r\n'
    '                <KEY>Cookie</KEY>\r\n'
    '                <VALUE>Monster</VALUE>\r\n'
    '            </HEADER>\r\n'
    '        </HEADERS>\r\n'
    '    </TIPPOSTOPTIONS>\r\n'
    '    <TIMEPOSTOPTIONS>\r\n'
    '        <SERVER>members.harmonyremote.com</SERVER>\r\n'
    '        <PATH>EasyZapper/GetTime.asp</PATH>\r\n'
    '        <TIMEOUT>60000</TIMEOUT>\r\n'
    '    </TIMEPOSTOPTIONS>\r\n'
    '    <COMPLETEPOSTOPTIONS>\r\n'
    '        <SERVER>members.harmonyremote.com</SERVER>\r\n'
    '        <PATH>EasyZapper/New/ProcUpdate/Receive_Complete.asp</PATH>\r\n'
    '        <TIMEOUT>60000</TIMEOUT>\r\n'
    '        <HEADERS>\r\n'
    '            <HEADER>\r\n'
    '                <KEY>Cookie</KEY>\r\n'
    '                <VALUE>Monster</VALUE>\r\n'
    '            </HEADER>\r\n'
    '        </HEADERS>\r\n'
    '        <PARAMETERS>\r\n'
    '            <PARAMETER>\r\n'
    '                <KEY>UserId</KEY>\r\n'
    '                <VALUE>0</VALUE>\r\n'
    '            </PARAMETER>\r\n'
    '        </PARAMETERS>\r\n'
    '    </COMPLETEPOSTOPTIONS>\r\n'
    '    <BINARYDATASIZE>{bds}</BINARYDATASIZE>\r\n'
    '    <CHECKSUM>{cks}</CHECKSUM>\r\n'
    '</INFORMATION>\r\n'
)


def header_for_profile(profile, bds=0, cks=0):
    """Generate a header that declares `profile`'s remote."""
    # a field the profile does not name is left empty - the file cannot say it - never
    # written as "None", which every check then reads as a board or flash called None
    return _EZHEX_HEADER.format(bds=bds, cks=cks, arch=profile.arch, skin=profile.skin,
                                flash=profile.flash or "", board=profile.board or "",
                                software_type=profile.software_type or 0).encode("utf-8")


# The short header of Logitech's Update.EZHex: the remote the file is for, the payload's
# size and checksum, nothing else. A Harmony 1000's configuration jar written with
# `concordance -C` in this envelope was taken by the remote (WriteRegion(4)) and read
# back byte for byte; the bare jar crashed libconcord's reader. It names no board or
# software type: a 1000's board differs remote to remote, and the remote never asks.
_SHORT_HEADER = (
    '<?xml version="1.0"?>\r\n'
    '<INFORMATION>\r\n'
    '    <INTENDEDVERSION>\r\n'
    '        <PROTOCOL>{arch}</PROTOCOL>\r\n'
    '        <SKIN>{skin}</SKIN>\r\n'
    '        <FLASH>{flash}</FLASH>\r\n'
    '    </INTENDEDVERSION>\r\n'
    '    <BINARYDATASIZE>{bds}</BINARYDATASIZE>\r\n'
    '    <CHECKSUM>{cks}</CHECKSUM>\r\n'
    '</INFORMATION>\r\n'
)


def wrap(payload: bytes, profile, *, skin=None) -> bytes:
    """`payload` in Logitech's short Update.EZHex envelope for `profile`'s remote
    (`skin`, one of the profile's, when the build is for another of its numbers): the
    header, then the payload untouched."""
    if skin is None:
        skin = profile.skin
    header = _SHORT_HEADER.format(arch=profile.arch, skin=skin, flash=profile.flash or "",
                                  bds=len(payload), cks=checksum(payload))
    return header.encode("ascii") + bytes(payload)


def _header_for(src_dir, payload, profile=None):
    """The header for this config.

    A tree unpacked from an existing config keeps that config's header verbatim, so
    repacking is byte-exact. A config built from scratch gets one generated from the
    remote profile - the identity comes from the profile, not from someone else's file.
    """
    path = os.path.join(src_dir, ".ezhex_header")
    if os.path.isfile(path) and profile is None:
        header = _read_bytes(path)
    else:
        if profile is None:
            from . import remotes
            profile = remotes.default()
        header = header_for_profile(profile)
    header = re.sub(rb"<BINARYDATASIZE>\d+</BINARYDATASIZE>",
                    ("<BINARYDATASIZE>%d</BINARYDATASIZE>" % len(payload)).encode(), header)
    return re.sub(rb"<CHECKSUM>\d+</CHECKSUM>",
                  ("<CHECKSUM>%d</CHECKSUM>" % checksum(payload)).encode(), header)


def pack_standalone(src_dir, out_path, do_rehash=True, profile=None, log=print):
    """Pack a directory into an ezhex without needing a template."""
    header_path = os.path.join(src_dir, ".ezhex_header")
    header = _header_beside(header_path)
    # No header means this tree was not unpacked from a config, so the tree itself has
    # to say what it is. `ezhex.py` must not guess a format, and must not know which
    # files any format keeps - both are the payload type's business.
    backend = backend_for(header) if header else payloads.identify_tree(src_dir)
    if do_rehash and hasattr(backend, "rehash"):
        backend.rehash(src_dir)
    payload = backend.build(src_dir)
    header = _header_for(src_dir, payload, profile)
    with open(out_path, "wb") as handle:
        handle.write(header)
        handle.write(payload)
    log(f"wrote {out_path}: header {len(header)} + payload {len(payload)} bytes | "
          f"checksum {checksum(payload)}")


def verify(ezhex):
    raw = _read_bytes(ezhex)
    header, payload, cks, trailing = read(raw)
    calc = checksum(payload)
    print(f"BINARYDATASIZE={len(payload)}  trailing_bytes={trailing}")
    print(f"CHECKSUM declared={cks}  computed={calc}  -> {'OK' if calc==cks else 'MISMATCH'}")
    try:
        from . import remotes
        print("remote:", remotes.describe(remotes.identify(header)).splitlines()[0])
    except Exception as exc:
        print("remote: unidentified -", exc)
    print("payload:", backend_for(header, payload).describe(payload))


def rehash(work_dir):
    """Re-sync whatever internal digests this tree's payload type keeps.

    Which digests those are is the payload type's knowledge, not this module's; a tree
    whose type has none, or has nothing to sync, is a no-op rather than an error.
    """
    header_path = os.path.join(work_dir, ".ezhex_header")
    header = _header_beside(header_path)
    backend = backend_for(header) if header else payloads.identify_tree(work_dir)
    return backend.rehash(work_dir) if hasattr(backend, "rehash") else None


def main(argv=None):
    parser = argparse.ArgumentParser(description="Read and write .ezhex configuration files.")
    sub = parser.add_subparsers(dest="cmd", required=True)
    up = sub.add_parser("unpack"); up.add_argument("ezhex"); up.add_argument("out_dir")
    pk = sub.add_parser("pack"); pk.add_argument("src_dir"); pk.add_argument("out")
    vf = sub.add_parser("verify"); vf.add_argument("ezhex")
    args = parser.parse_args(argv)
    if args.cmd == "unpack":
        unpack(args.ezhex, args.out_dir)
    elif args.cmd == "pack":
        pack_standalone(args.src_dir, args.out)
    else:
        verify(args.ezhex)


if __name__ == "__main__":
    main()
