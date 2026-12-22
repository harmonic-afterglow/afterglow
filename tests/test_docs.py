"""The format documentation exists and is reachable from the code.

Documentation that nothing links to goes stale unnoticed. These are cheap checks that the
files are present and that every `Format reference:` line in the package names one that
exists.
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
PACKAGE = ROOT / "src" / "afterglow"

EXPECTED = (
    "README.md",
    "harmony_pk/README.md",
    "harmony_pk/ezhex.md",
    "harmony_pk/configuration.md",
    "harmony_pk/irproto.md",
    "harmony_pk/ssir.md",
    "harmony_pk/remote-identities.md",
    "harmony_one/README.md",
    "harmony_one/image.md",
    "harmony_one/firmware.md",
    "harmony_one/commands.md",
    "harmony_one/screens.md",
    "harmony_one/drawing.md",
    "harmony_one/activity-engine.md",
    "harmony_one/harmony-800-firmware.md",
    "harmony_one/generating.md",
    "harmony_one/options.md",
    "harmony_one/idle.md",
    "harmony_one/activities.md",
    "harmony_one/reading.md",
    "harmony_800/README.md",
    "harmony_800/image.md",
    "harmony_800/lists-and-instructions.md",
    "harmony_800/hardware.md",
    "harmony_800/drawing.md",
    "harmony_650_700/gspm.md",
    "harmony_688/README.md",
    "harmony_688/configuration.md",
    "harmony_688/program.md",
    "harmony_688/platform.md",
    "harmony_688/screens.md",
    "harmony_1000/configuration.md",
    "harmony_1000/generating.md",
    "harmony_1000/text.md",
    "harmony_1000/help.md",
    "harmony_1000/importing.md",
)


def test_the_format_documents_are_present():
    missing = [name for name in EXPECTED if not (DOCS / name).is_file()]
    assert not missing, f"missing format documentation: {missing}"


def test_every_format_reference_points_at_a_real_document():
    """Modules cite the docs instead of restating the format. A citation that has gone
    stale is worse than no citation, because it reads as authoritative."""
    broken = []
    for source in PACKAGE.rglob("*.py"):
        for line in source.read_text(encoding="utf-8").splitlines():
            for target in re.findall(r"docs/([\w/.-]+\.md)", line):
                if not (DOCS / target).is_file():
                    broken.append(f"{source.relative_to(ROOT)} -> docs/{target}")
    assert not broken, f"references to documents that do not exist: {broken}"


def test_the_readme_and_icon_set_are_present():
    """The mark is referenced from the README and the icon set is complete.

    The window icon, the About dialog and the Windows executable all read from
    `branding/`, and each small size is a separate drawing rather than a downscale, so a
    missing one degrades quietly rather than failing.
    """
    branding = PACKAGE / "branding"
    for name in ("afterglow-icon-16.svg", "afterglow-icon-24.svg",
                 "afterglow-icon-32.svg", "afterglow-icon.svg",
                 "afterglow.ico"):
        assert (branding / name).is_file(), f"missing branding asset: {name}"

    # The README uses the flat mark from `branding/`, not a rendered PNG: it is the same
    # geometry, it scales, and it is the copy the application already ships.
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    mark = "src/afterglow/branding/afterglow-icon.svg"
    assert mark in readme, "the README does not show the mark"
    assert (ROOT / mark).is_file()


def test_the_windows_icon_carries_every_size():
    """A single-size .ico makes Windows scale one drawing to all of them, which is what
    the size-specific SVGs exist to avoid."""
    import struct

    data = (PACKAGE / "branding" / "afterglow.ico").read_bytes()
    reserved, kind, count = struct.unpack("<HHH", data[:6])
    assert (reserved, kind) == (0, 1), "not an icon file"
    sizes = {data[6 + 16 * i] or 256 for i in range(count)}
    assert sizes == {16, 24, 32, 48, 64, 128, 256}, sizes


def test_the_index_links_every_document():
    index = (DOCS / "README.md").read_text(encoding="utf-8")
    unlinked = [name for name in EXPECTED
                if name != "README.md" and f"]({name})" not in index]
    assert not unlinked, f"not linked from docs/README.md: {unlinked}"


def test_ci_does_not_skip_a_path_the_suite_reads():
    """`paths-ignore` names files no code build depends on."""
    import re

    workflow = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    ignored = set(re.findall(r'^\s*-\s*"([^"]+)"\s*$', workflow, re.M))

    read_by_tests = {"assets", "pyproject.toml", "README.md", "docs", ".gitignore",
                     "src", "tests", "packaging", "afterglow.py"}
    overlap = {path for path in ignored
               if path.split("/")[0].rstrip("*").rstrip("/") in read_by_tests}
    assert not overlap, f"CI ignores paths the suite depends on: {overlap}"
