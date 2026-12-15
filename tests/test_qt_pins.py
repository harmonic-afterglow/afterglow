"""CI tests each bundle's PyQt where it ships (#39): the Linux, macOS and Windows bundles
pin their Qt, and the CI legs of that platform install the same pins - so a Qt bug no
test ran against cannot reach a release, and moving a pin moves the test with it."""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CI = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
BUNDLE = (ROOT / ".github" / "workflows" / "bundle.yml").read_text(encoding="utf-8")
LINUX = (ROOT / "packaging" / "linux" / "build-bundle.sh").read_text(encoding="utf-8")


def _pins(text: str) -> set[str]:
    return set(re.findall(r"PyQt6(?:-Qt6)?==[0-9.]+", text))


def _ci_pin(condition: str) -> set[str]:
    found = re.search(re.escape(condition) + r"\s*&&\s*'([^']*)'", CI)
    assert found, f"ci.yml has no Qt pin for {condition}"
    return _pins(found.group(1))


def test_the_linux_bundle_pins_are_tested():
    shipped = _pins(next(line for line in LINUX.splitlines() if "pip install" in line
                         and "PyQt6" in line))
    assert shipped and _ci_pin("matrix.python-version != '3.11'") == shipped


def test_the_macos_bundle_pins_are_tested():
    lines = [line for line in BUNDLE.splitlines() if "install: '" in line and "PyQt6" in line]
    assert lines
    for line in lines:
        assert _pins(line) == _ci_pin("runner.os == 'macOS'"), line


def test_the_windows_bundle_pins_are_tested():
    line = next(line for line in BUNDLE.splitlines()
                if 'pip install -e ".[gui]"' in line and "PyQt6" in line)
    assert _pins(line) and _pins(line) == _ci_pin("runner.os == 'Windows'")


def test_one_leg_tests_the_newest_pyqt6():
    """The Linux floor leg installs no pin: the newest release, ahead of any bundle."""
    assert re.search(r"\|\|\s*''\s*\}\}", CI)
