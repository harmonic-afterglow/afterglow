"""Importing a configuration copies its pictures to Logos/Imported/<name>/. A second
import from a file of the same name must not overwrite the first one's pictures, which a
saved project still names."""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from afterglow import ezhex, importer, paths


def _import(monkeypatch, tmp_path, picture: bytes):
    def unpack(_path, tree, log=None):
        Path(tree).mkdir(parents=True)
        (Path(tree) / "logo.png").write_bytes(picture)

    def result(tree, name=None):
        return SimpleNamespace(project={"assets": [
            {"name": "logo.png", "source": str(Path(tree) / "logo.png")}]})

    monkeypatch.setattr(ezhex, "unpack", unpack)
    monkeypatch.setattr(importer, "import_result", result)
    monkeypatch.setattr(paths, "logos_dir", lambda: tmp_path / "Logos")
    return importer.import_file(tmp_path / "home.ezhex").project["assets"][0]["source"]


def test_a_second_import_of_the_same_name_keeps_the_first_ones_pictures(monkeypatch,
                                                                       tmp_path):
    first = _import(monkeypatch, tmp_path, b"first remote's logo")
    second = _import(monkeypatch, tmp_path, b"second remote's logo")
    assert first != second
    assert Path(first).read_bytes() == b"first remote's logo"
    assert Path(second).read_bytes() == b"second remote's logo"


def test_the_same_pictures_imported_again_share_the_folder(monkeypatch, tmp_path):
    assert _import(monkeypatch, tmp_path, b"logo") == _import(monkeypatch, tmp_path, b"logo")
