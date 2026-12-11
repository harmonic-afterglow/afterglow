"""What a 900 or 1100 import meets - a protocol table, a macro file or recorded codes it
cannot read, a block it cannot convert - is said in Import Complete, not only printed:
in a windowed application the printed line reached nobody (first sweep #21)."""
from __future__ import annotations

import contextlib
import io

import projects
from conftest import ROOT


def _tree(tmp_path):
    from afterglow import ezhex
    from afterglow.build_service import ConfigBuildService
    project = projects.project_for("harmony-900")
    out = tmp_path / "built.ezhex"
    project["settings"]["out_file"] = str(out)
    tree = tmp_path / "tree"
    with contextlib.redirect_stdout(io.StringIO()):
        ConfigBuildService(ROOT, lambda _m: None).build(project)
        ezhex.unpack(str(out), str(tree))
    return tree


def _import(tree):
    from afterglow import importer
    with contextlib.redirect_stdout(io.StringIO()):
        return importer.import_result(str(tree))


def test_an_unreadable_macro_file_is_said(tmp_path):
    tree = _tree(tmp_path)
    (tree / "userconfig" / "ActionLists.xml").write_text("<ActionLists><Broken")
    notes = _import(tree).warnings
    assert any(note.startswith("the macros (ActionLists.xml) could not be read")
               for note in notes), notes


def test_an_unreadable_protocol_table_is_said(tmp_path):
    tree = _tree(tmp_path)
    (tree / "userconfig" / "IrProto.bin").write_bytes(b"\x00\x01")
    notes = _import(tree).warnings
    assert any(note.startswith("the protocol table (IrProto.bin) could not be read")
               for note in notes), notes


def test_a_clean_import_says_nothing(tmp_path):
    assert _import(_tree(tmp_path)).warnings == ()
