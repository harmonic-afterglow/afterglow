"""Every build of libconcord that ships in a bundle must have the direct USB link
(libusb): without it a 900, 1000 or 1100 needs Logitech's network driver or the Linux
helper. Each build asks for it outright (configure then fails without libusb rather than
leaving it out) and checks configure's own summary line. Only macOS and the Windows 7
build did; the Linux bundle and the Windows one built whatever configure detected."""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SUMMARY = 'grep -q "over USB (libusb-1.0): yes"'


def _libconcord_builds():
    files = [*sorted((ROOT / "packaging").rglob("*.sh")),
             *sorted((ROOT / ".github" / "workflows").glob("*.yml"))]
    for path in files:
        lines = path.read_text(encoding="utf-8").splitlines()
        for at, line in enumerate(lines):
            if "./configure" in line and "libconcord-install" in " ".join(lines[at:at + 2]):
                yield path, at, lines


def test_every_shipped_libconcord_build_requires_and_checks_the_usb_link():
    found = list(_libconcord_builds())
    assert {path.name for path, _at, _lines in found} >= {
        "build-bundle.sh", "bundle.yml", "build-libconcord.sh",
        "build-libconcord-legacy.sh"}
    for path, at, lines in found:
        where = f"{path.relative_to(ROOT)}:{at + 1}"
        assert "--with-usbnet-link=yes" in " ".join(lines[at:at + 3]), where
        assert any(SUMMARY in line for line in lines[at:at + 6]), where
