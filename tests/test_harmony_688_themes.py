"""A Harmony 688 theme: a folder laid out like the scaffold - its Harmony logo and its
typeface - built with, told apart from Logitech's, and read back."""
from datetime import datetime
from pathlib import Path
import shutil

import pytest

from afterglow import imaging, paths, themes
from afterglow.backends.contracts import BuildContext
from afterglow.backends.harmony_688 import backend, bmbm, catalogue, drawing, generate, importing
from test_harmony_688_generate import television

BUILT = datetime(2026, 11, 20, 12, 0, 0)
SQUARE_A = """STARTFONT 2.1
FONT -theme-square
SIZE 8 75 75
FONTBOUNDINGBOX 5 7 0 0
STARTPROPERTIES 2
FONT_ASCENT 7
FONT_DESCENT 1
ENDPROPERTIES
CHARS 2
STARTCHAR A
ENCODING 65
DWIDTH 6 0
BBX 5 7 0 0
BITMAP
F8
F8
F8
F8
F8
F8
F8
ENDCHAR
STARTCHAR tall
ENCODING 66
DWIDTH 6 0
BBX 5 12 0 0
BITMAP
F8
F8
F8
F8
F8
F8
F8
F8
F8
F8
F8
F8
ENDCHAR
ENDFONT
"""


def _theme(root: Path, logo: bytes | None = None, face: str | None = None) -> Path:
    """The scaffold copied, as an owner starts a theme, with its logo and face changed."""
    folder = root / "Square"
    shutil.copytree(paths.scaffolds(generate.SCAFFOLD), folder)
    if logo is not None:
        (folder / generate.LOGO).write_bytes(logo)
    if face is not None:
        (folder / "fonts" / "square.bdf").write_text(face)
        manifest = (folder / generate.MANIFEST).read_text()
        (folder / generate.MANIFEST).write_text(
            manifest.replace(generate.FACE, "fonts/square.bdf"))
    return folder


def _big_logo() -> bytes:
    """A red disc on transparency, 200x100: bigger than the room, in colour."""
    rows = [[(220, 30, 30, 255) if (x - 100) ** 2 + (y - 50) ** 2 < 45 ** 2
             else (0, 0, 0, 0) for x in range(200)] for y in range(100)]
    return imaging.encode(rows)


def _off(payload: bytes) -> list[list[int]]:
    return drawing.decode_bitmap(generate.platform_pictures(bmbm.read(payload))[0], 0)


def test_the_scaffold_is_a_look_and_the_688_offers_themes(tmp_path):
    assert generate.manifest(paths.scaffolds(generate.SCAFFOLD))["pictures"]["harmony"] \
        == {"file": generate.LOGO, "size": [84, generate.LOGO_ROWS]}
    assert "harmony-688" in [profile.id for profile in themes.themed_remotes()]
    with pytest.raises(FileNotFoundError):
        generate.look(tmp_path)


def test_a_themes_logo_is_any_picture_fitted_over_the_words(tmp_path):
    plain = _off(generate.platform(BUILT))
    themed = _off(generate.platform(BUILT, scaffold=_theme(tmp_path, logo=_big_logo())))
    logo = themed[:4]
    assert logo != plain[:4] and any(any(page) for page in logo)
    # shrunk to 64x32 and centred: nothing drawn in the ten columns either side
    assert not any(page[x] for page in logo for x in [*range(10), *range(74, 84)])
    assert themed[4:] == plain[4:]


def test_a_themes_face_draws_its_own_letters_and_the_scaffolds_the_rest(tmp_path):
    look = generate.look(_theme(tmp_path, face=SQUARE_A))
    assert bytes(drawing.glyph_columns(look.face.glyph("A"))) == bytes([0x7F] * 5)
    default = generate.default_face()
    for char in "BЖ":                    # too tall in the theme's; not in it at all
        assert look.face.glyph(char) == default.glyph(char)


def test_a_themed_build_is_still_ours_and_reads_back(tmp_path, monkeypatch):
    theme = _theme(tmp_path, logo=_big_logo(), face=SQUARE_A)
    tv = {**television(), "label": "Телевизор"}
    built = generate.platform(BUILT, [tv], scaffold=theme, words=catalogue.load("bg"))
    assert backend.afterglow_built(built) is True
    monkeypatch.setattr(themes, "folder", lambda _remote: tmp_path)
    read, _notes = importing.read_project(built)
    assert read["devices"][0]["label"] == "Телевизор"


def test_a_project_names_its_theme_and_a_missing_one_is_an_error(tmp_path, monkeypatch):
    from afterglow import remotes
    profile = next(p for p in remotes.load_all() if p.id == "harmony-688")
    theme = _theme(tmp_path, logo=_big_logo())
    project = {"devices": [television()], "activities": [],
               "settings": {"theme_folder": "Square", "out_file": str(tmp_path / "out.ezhex")}}
    context = BuildContext(root=tmp_path, log=lambda _m: None, find_scaffold=lambda *_a: None,
                           find_theme=lambda _remote, name:
                           theme if name == "Square" else None)
    result = backend.build_project(project, profile, context)
    payload = result.artifact.read_bytes()
    layout_payload = payload[payload.index(bmbm.MAGIC):]
    assert _off(layout_payload)[:4] == _off(generate.platform(BUILT, scaffold=theme))[:4]
    project["settings"]["theme_folder"] = "Gone"
    with pytest.raises(ValueError, match="The theme 'Gone' chosen in Remote Settings is no longer"):
        backend.build_project(project, profile, context)


def test_a_theme_of_a_logo_alone_draws_the_rest_from_the_scaffold(tmp_path):
    folder = tmp_path / "Logo only"
    (folder / "images").mkdir(parents=True)
    (folder / generate.MANIFEST).write_text(
        '{"schema": "afterglow-688-theme/1", "pictures": {"harmony": '
        '{"file": "images/harmony.png", "size": [84, 32]}}}')
    (folder / generate.LOGO).write_bytes(_big_logo())
    themed = _off(generate.platform(BUILT, scaffold=folder))
    assert themed[:4] == _off(generate.platform(BUILT, scaffold=_theme(tmp_path, logo=_big_logo())))[:4]
    assert themed[4:] == _off(generate.platform(BUILT))[4:]
