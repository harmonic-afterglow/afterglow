"""`donors_of` picks the real configurations a test walks. It swallowed every exception,
so a fault in reading or identifying a configuration made those tests skip, not fail."""
from __future__ import annotations

import pytest

from conftest import donors_of


def test_a_fault_while_identifying_is_raised_not_skipped(tmp_path, monkeypatch):
    from afterglow import ezhex, remotes
    (tmp_path / "x").mkdir()
    (tmp_path / "x" / "a.ezhex").write_bytes(b"anything")
    monkeypatch.setattr(ezhex, "_split", lambda raw: (b"<header/>", 0, 0, 0))

    def broken(header):
        raise RuntimeError("identify broke")

    monkeypatch.setattr(remotes, "identify", broken)
    with pytest.raises(RuntimeError, match="identify broke"):
        donors_of("harmony-900", tmp_path)


def test_a_file_that_is_not_a_configuration_is_passed_over(tmp_path):
    (tmp_path / "x").mkdir()
    (tmp_path / "x" / "a.ezhex").write_bytes(b"not a configuration")
    assert donors_of("harmony-900", tmp_path) == []
