"""packaging/macos/minos.py: which macOS each program file in a Mac bundle needs."""
import importlib.util
import struct
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "packaging" / "macos" / "minos.py"
X86_64, ARM64 = 0x01000007, 0x0100000C


@pytest.fixture(scope="module")
def minos():
    if not SCRIPT.exists():
        pytest.skip("not a source checkout")
    spec = importlib.util.spec_from_file_location("minos", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def thin(cpu, major, minor=0):
    """A Mach-O of one LC_BUILD_VERSION command."""
    command = struct.pack("<6I", 0x32, 24, 1, major << 16 | minor << 8, 0, 0)
    return struct.pack("<IiiIIIII", 0xFEEDFACF, cpu, 0, 2, 1, len(command), 0, 0) + command


def universal(*parts):
    head = struct.pack(">II", 0xCAFEBABE, len(parts))
    at, body = 8 + 20 * len(parts), b""
    for cpu, data in parts:
        head += struct.pack(">iiIII", cpu, 0, at + len(body), len(data), 0)
        body += data
    return head + body


def test_a_universal_file_too_new_is_still_refused(minos, tmp_path, capsys):
    (tmp_path / "lib.dylib").write_bytes(
        universal((X86_64, thin(X86_64, 10, 13)), (ARM64, thin(ARM64, 14))))
    assert minos.main([str(tmp_path), "--max", "13.0", "--arch", "x86_64"]) == 0
    assert minos.main([str(tmp_path), "--max", "13.0", "--arch", "arm64"]) == 1
    assert "TOO NEW" in capsys.readouterr().out


def test_java_class_files_are_no_mac_programs(minos):
    """They begin with the same four bytes as a universal Mach-O."""
    classes = sorted((ROOT / "src/afterglow/scaffolds/harmony-1000").rglob("*.class"))
    assert classes
    for path in classes:
        assert minos.minimums(path.read_bytes()) == [], path.name
