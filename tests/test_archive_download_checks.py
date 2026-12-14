"""The IR archive's downloads are checked before they are kept, and the server's data
does not choose where in the cache they go (#28, #29)."""
from __future__ import annotations

import gzip
import http.client
import json

import pytest

from afterglow import harmony_archive
from afterglow.logitech_archive import ArchiveError


def _api(tmp_path, manifest=None):
    """A local archive checkout: `docs/api/...`."""
    root = tmp_path / "site"
    api = root / harmony_archive.API
    api.mkdir(parents=True)
    (api / "manifest.json").write_text(json.dumps(manifest or {
        "api": 1, "build": "b1", "counts": {}, "codeset_prefix": 2}))
    (api / "manufacturers.json").write_text(json.dumps(
        [{"name": "Sony", "slug": "sony", "devices": 1}]))
    return root, api


def test_a_cut_off_download_is_not_kept(tmp_path):
    root, api = _api(tmp_path)
    whole = gzip.compress(json.dumps({"a": 1}).encode())
    (api / "codesets").mkdir()
    (api / "codesets" / "ab.json.gz").write_bytes(whole[:len(whole) // 2])
    archive = harmony_archive.ApiArchive(root, tmp_path / "cache")
    with pytest.raises(ArchiveError):
        archive._json("codesets/ab.json.gz")
    assert not (archive.cache_root / "codesets" / "ab.json.gz").exists()
    (api / "codesets" / "ab.json.gz").write_bytes(whole)      # the next try reads it
    assert archive._json("codesets/ab.json.gz") == {"a": 1}


def test_a_damaged_file_in_the_cache_is_read_again(tmp_path):
    root, _api_dir = _api(tmp_path)
    archive = harmony_archive.ApiArchive(root, tmp_path / "cache")
    kept = archive.cache_root / "manufacturers.json"
    kept.parent.mkdir(parents=True, exist_ok=True)
    kept.write_bytes(b"[{\"name\": ")
    assert archive._json("manufacturers.json")[0]["slug"] == "sony"


def test_a_dropped_connection_is_an_archive_error(tmp_path, monkeypatch):
    root, _api_dir = _api(tmp_path)
    archive = harmony_archive.ApiArchive(root, tmp_path / "cache")
    archive.local, archive.base = False, "https://example.invalid"

    def urlopen(*_args, **_kwargs):
        raise http.client.IncompleteRead(b"partial", 100)
    monkeypatch.setattr(harmony_archive, "urlopen", urlopen)
    with pytest.raises(ArchiveError):
        archive._download("manufacturers/sony.json")


def test_a_public_source_dropped_mid_file_is_said(monkeypatch):
    from afterglow import public_ir_sources

    def urlopen(*_args, **_kwargs):
        raise http.client.IncompleteRead(b"partial", 100)
    monkeypatch.setattr(public_ir_sources, "urlopen", urlopen)
    with pytest.raises(ValueError, match="could not reach the online IR database"):
        public_ir_sources._fetch_text("https://example.invalid/x.csv")


@pytest.mark.parametrize("name", ["../../outside.json", "/etc/outside.json",
                                  "manufacturers/../../../outside.json"])
def test_a_path_from_the_server_stays_in_the_cache(tmp_path, name):
    root, _api_dir = _api(tmp_path)
    archive = harmony_archive.ApiArchive(root, tmp_path / "cache")
    with pytest.raises(ArchiveError, match="escapes"):
        archive._json(name)
    assert not (tmp_path / "outside.json").exists()


@pytest.mark.parametrize("build", ["../x", "a/b", ".."])
def test_a_build_that_is_not_a_plain_name_is_refused(tmp_path, build):
    root, _api_dir = _api(tmp_path, {"api": 1, "build": build, "counts": {}})
    with pytest.raises(ArchiveError, match="plain name"):
        harmony_archive.ApiArchive(root, tmp_path / "cache")
