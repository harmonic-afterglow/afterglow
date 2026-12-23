"""A theme of a remote of the Harmony 880's family: a folder of the scaffold's files, or of a few of
them, that a build draws instead, that is refused by the file's name when it cannot be
drawn, and that an import knows again. The theme is made here (demo_themes.py)."""
import gzip
import json
import shutil
from pathlib import Path

import pytest

import demo_themes
from afterglow import backends, imaging, limits, paths, remotes, themes
from afterglow.backends.contracts import BuildContext
from afterglow.backends.harmony_880 import artwork, backend, container, generate, theming
from afterglow.build_service import find_scaffold
from test_harmony_880_build import household

REMOTES = ("harmony-880", "harmony-885", "harmony-880-pro", "harmony-785", "harmony-720",
           "harmony-890", "harmony-895")
SIX_CELLS = ("harmony-785", "harmony-720")
TEN = ("harmony-890", "harmony-895")
SQUARE = """STARTFONT 2.1
FONT -theme-square
FONTBOUNDINGBOX 6 9 0 0
CHARS {count}
{letters}ENDFONT
"""


@pytest.fixture(scope="module")
def dusk(tmp_path_factory):
    return demo_themes.harmony_880(tmp_path_factory.mktemp("dusk") / "Dusk")


@pytest.fixture(scope="module")
def tall_dusk(tmp_path_factory):
    """The same look for the 785 and the 720, whose cells are taller."""
    return demo_themes.harmony_785(tmp_path_factory.mktemp("tall") / "Dusk")


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "user_folder", lambda kind: tmp_path / kind)
    monkeypatch.setattr(paths, "logos_dir", lambda: tmp_path / "logos")
    return tmp_path


def installed(home, theme: Path, name="Dusk", remote="harmony-880") -> Path:
    target = themes.folder(remote) / name
    shutil.copytree(theme, target)
    return target


def built(project, remote="harmony-880", theme=None) -> dict:
    return generate.build(project, find_scaffold(remote), remotes.get(remote).skin,
                          theme=theme)


def drawn(image: bytes) -> set[str]:
    image = backend.in_arch8(image)
    return {theming.digest(body) for body in theming._pictures(image, container.read(image))}


def own(folder: Path, role: str, remote="harmony-880") -> str:
    source, manifest, _notes = artwork.look(paths.scaffolds() / remote, folder)
    return theming.digest(artwork.Pictures(source, manifest["pictures"]).body(role))


def back(image: bytes, home, remote="harmony-880"):
    """The image as an import reads it, off a folder as Read from Remote leaves one."""
    source = home / "read"
    shutil.rmtree(source, ignore_errors=True)
    source.mkdir()
    from afterglow import payloads
    profile = remotes.get(remote)
    payloads.get(profile.payload).unpack(image, str(source))
    return backend.import_project(source, profile, {"name": "read"})


def partial(tmp_path, manifest: dict | None = None, **files) -> Path:
    folder = tmp_path / "Mine"
    folder.mkdir()
    (folder / "assets.json").write_text(json.dumps(manifest or {}), "utf-8")
    for name, rows in files.items():
        path = folder / "images" / f"{name.replace('_', '-')}.png"
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(imaging.encode(rows))
    return folder


def plain(width, height, colour=(200, 40, 40, 255)):
    return [[colour] * width for _ in range(height)]


def fixed_time(monkeypatch):
    import datetime

    class Then(datetime.datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 12, 1, 12, 0)
    monkeypatch.setattr(generate, "datetime", type("module", (), {"datetime": Then}))


@pytest.mark.parametrize("remote", REMOTES)
def test_the_example_draws_what_the_default_draws(remote, home, monkeypatch):
    fixed_time(monkeypatch)
    themes.seed_examples()
    example = themes.folder(remote) / "Example"
    assert not (example / "platform").exists()
    assert (example / "THEME.md").is_file()
    assert themes.names(remote) == []                      # nothing to choose yet
    plain_build = built(household(remote), remote)
    assert built(household(remote), remote, example) == plain_build


def test_a_785s_example_has_every_picture_in_its_own_folder_at_its_own_size(home):
    themes.seed_examples()
    for remote in SIX_CELLS:
        example = themes.folder(remote) / "Example"
        manifest = json.loads((example / "assets.json").read_text("utf-8"))
        for entry in manifest["pictures"].values():
            image = imaging.decode((example / entry["file"]).read_bytes())
            assert [image["width"], image["height"]] == entry["size"], entry["file"]
        assert all((example / name).is_file() for name in manifest["typeface"].values())
        assert manifest["pictures"]["frame-left"]["size"] == [64, 42]
        assert "64x42" in (example / "THEME.md").read_text("utf-8")


@pytest.mark.parametrize("remote", SIX_CELLS)
def test_a_785s_theme_draws_its_taller_cells_and_nothing_of_the_defaults(
        remote, tall_dusk, home):
    installed(home, tall_dusk, remote=remote)
    image = built(household(remote), remote, tall_dusk)
    shown = drawn(image["image"])
    for role in ("background", "status-bar", "note", "help", "slide-2", "frame-left",
                 "frame-right", "icons/devices/Television"):
        assert own(tall_dusk, role, remote) in shown, role
    assert not drawn(built(household(remote), remote)["image"]) & shown
    assert not any("theme" in note for note in image["skipped"])
    result = back(image["image"], home, remote)
    assert result.project["settings"]["theme_folder"] == "Dusk"
    assert "background_picture" not in result.project["settings"]
    assert result.project["devices"][0]["type"] == household(remote)["devices"][0]["type"]


def test_an_880s_theme_works_on_a_785_without_its_frames(dusk, tmp_path):
    mine = tmp_path / "Mine"
    shutil.copytree(dusk, mine)
    with pytest.raises(ValueError, match="images/frame-left.png is 64x32 pixels, and has to "
                                         "be 64x42"):
        built(household("harmony-785"), "harmony-785", mine)
    for frame in (mine / "images").glob("frame-*.png"):
        frame.unlink()
    shown = drawn(built(household("harmony-785"), "harmony-785", mine)["image"])
    assert own(mine, "background", "harmony-785") in shown


@pytest.mark.parametrize("remote", TEN)
def test_an_890s_theme_draws_its_own_marks_and_nothing_of_the_defaults(remote, tmp_path, home):
    theme = demo_themes.harmony_890(tmp_path / "Dusk")
    installed(home, theme, remote=remote)
    image = built(household(remote), remote, theme)
    shown = drawn(image["image"])
    for role in ("background", "status/radio-sending", "status/signal-sending", "frame-left"):
        assert own(theme, role, remote) in shown, role
    assert not drawn(built(household(remote), remote)["image"]) & shown
    assert not any("theme" in note for note in image["skipped"])
    assert back(image["image"], home, remote).project["settings"]["theme_folder"] == "Dusk"


def test_an_880s_theme_works_on_an_890(dusk):
    shown = drawn(built(household("harmony-890"), "harmony-890", dusk)["image"])
    assert own(dusk, "background", "harmony-890") in shown
    assert own(dusk, "note", "harmony-880") not in shown       # it has no assistant


def test_a_theme_draws_its_pictures_and_colours_and_nothing_of_the_defaults(dusk):
    image = built(household(), theme=dusk)
    shown = drawn(image["image"])
    for role in ("background", "status-bar", "note", "help", "help-yes", "slide-2",
                 "frame-left", "icons/devices/Television", "status/battery-full"):
        assert own(dusk, role) in shown, role
    default = drawn(built(household())["image"])
    assert not default & shown
    assert not image["skipped"] or all("theme" not in note for note in image["skipped"])


def test_a_theme_with_one_picture_changes_that_one_picture(tmp_path):
    theme = partial(tmp_path, background=plain(128, 160))
    before, after = drawn(built(household())["image"]), drawn(built(household(),
                                                                   theme=theme)["image"])
    assert after - before == {own(theme, "background")}
    assert len(before - after) == 1


def test_the_owners_own_background_and_slides_win_over_the_themes(dusk, tmp_path):
    mine = tmp_path / "mine.png"
    mine.write_bytes(imaging.encode(plain(128, 160)))
    project = household(background_picture=str(mine), slideshow_pictures=[str(mine)])
    shown = drawn(built(project, theme=dusk)["image"])
    assert not {own(dusk, "background"), own(dusk, "slide-1")} & shown
    assert own(dusk, "status-bar") in shown


def test_everything_wrong_with_a_theme_is_said_by_its_files_names(tmp_path):
    theme = partial(tmp_path, {
        "pictures": {"note": {"file": "images/gone.png"}},
        "fonts": {"title": {"look": {"colour": [300, 0, 0]}}},
        "layout": {"message": {"notice_colour": "blue"}}},
        background=plain(100, 100), status_bar=plain(128, 24, (0, 0, 0, 0)))
    (theme / "images" / "help.png").write_bytes(b"not a picture")
    with pytest.raises(ValueError) as said:
        built(household(), theme=theme)
    for part in ("'Mine'", "images/background.png is 100x100 pixels, and has to be 128x160",
                 "images/status-bar.png has transparent pixels", "images/help.png cannot be read",
                 "images/gone.png is not there", "colour of the text 'title'",
                 "notice_colour"):
        assert part in str(said.value), part


@pytest.mark.parametrize("text", ["{", "[]", '{"pictures": []}',
                                  '{"schema": "afterglow-arch9-theme/1"}'])
def test_a_manifest_that_is_none_is_refused_in_words(text, tmp_path):
    theme = partial(tmp_path)
    (theme / "assets.json").write_text(text, "utf-8")
    with pytest.raises(ValueError, match="The theme 'Mine' cannot be used: .*assets.json"):
        built(household(), theme=theme)


def test_a_file_nothing_is_drawn_with_is_said_and_the_build_goes_on(tmp_path):
    theme = partial(tmp_path, {"fonts": {"heading": {"look": {"bold": False}}, "titel": {}}},
                    backgruond=plain(128, 160))
    notes = built(household(), theme=theme)["skipped"]
    assert any("images/backgruond.png" in note for note in notes)
    assert any("'titel'" in note for note in notes)


def test_a_theme_made_where_capitals_do_not_matter_works_where_they_do(tmp_path):
    theme = partial(tmp_path)
    (theme / "Images").mkdir()
    (theme / "Images" / "Background.PNG").write_bytes(imaging.encode(plain(128, 160)))
    assert own(theme, "background") in drawn(built(household(), theme=theme)["image"])


def test_a_theme_that_is_not_there_stops_the_build_by_its_name(home):
    project = household(theme_folder="Gone", out_file=str(home / "out.ezhex"))
    context = BuildContext(home, lambda _line: None, find_scaffold, themes.path)
    with pytest.raises(ValueError, match="The theme 'Gone' chosen in Remote Settings is no longer"):
        backend.build_project(project, remotes.get("harmony-880"), context)


def test_the_counts_and_the_marks_in_the_editor_are_the_themes(home, tmp_path):
    folder = installed(home, partial(tmp_path), "Wide")
    face(folder, "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ", 14)
    profile, project = remotes.get("harmony-880"), household()
    names = ["Evening News"]
    [default] = backends.drawn_labels(profile, project, "favourites", names)
    project["settings"]["theme_folder"] = "Wide"
    [themed] = backends.drawn_labels(profile, project, "favourites", names)
    assert themed["cut"] and not default["cut"]
    assert isinstance(backends.limits(profile, project)[0], limits.Limit)
    (folder / "images").mkdir()
    (folder / "images" / "note.png").write_bytes(b"")
    with pytest.raises(ValueError, match="images/note.png"):
        backends.limits(profile, project)


def test_a_themed_build_comes_back_naming_its_theme_and_with_no_pictures_of_the_owners(
        dusk, home):
    installed(home, dusk)
    result = back(built(household(), theme=dusk)["image"], home)
    settings = result.project["settings"]
    assert settings["theme_folder"] == "Dusk"
    assert "background_picture" not in settings and "slideshow_pictures" not in settings
    types = [device["type"] for device in result.project["devices"]]
    assert types == [device["type"] for device in back(
        built(household())["image"], home).project["devices"]]
    assert result.project["devices"][0]["label"] == "Living Room TV"


def test_a_default_build_and_one_of_another_theme_name_no_theme(dusk, home, tmp_path):
    installed(home, dusk)
    assert "theme_folder" not in back(built(household())["image"], home).project["settings"]
    other = partial(tmp_path, background=plain(128, 160))
    settings = back(built(household(), theme=other)["image"], home).project["settings"]
    assert "theme_folder" not in settings
    assert settings["background_picture"]              # all that is known of it: a picture


def test_a_theme_of_colours_alone_is_known_again(home, tmp_path):
    folder = installed(home, partial(tmp_path, {"fonts": {"label": {"look": {
        "colour": [80, 220, 80], "shadow": None}}}}), "Green")
    settings = back(built(household(), theme=folder)["image"], home).project["settings"]
    assert settings["theme_folder"] == "Green"


def face(folder: Path, letters: str, width: int) -> None:
    """A typeface of its own for every weight: a box with the letter's number in it."""
    glyphs = ""
    for number, char in enumerate(letters, 1):
        rows = ["F" * 2] + [f"{0x81 | (number >> bit & 1) * 0x3C:02X}" for bit in range(7)]
        glyphs += (f"STARTCHAR {char}\nENCODING {ord(char)}\nDWIDTH {width} 0\nBBX 8 8 0 0\n"
                   "BITMAP\n" + "\n".join(rows) + "\nENDCHAR\n")
    path = folder / "mine.bdf.gz"
    path.write_bytes(gzip.compress(SQUARE.format(count=len(letters), letters=glyphs).encode()))
    (folder / "assets.json").write_text(json.dumps({"typeface": {
        kind: "mine.bdf.gz" for kind in ("regular", "bold", "large", "small")}}), "utf-8")


def test_a_typeface_of_the_themes_is_drawn_and_read_and_the_defaults_fills_its_gaps(
        home, tmp_path):
    folder = installed(home, partial(tmp_path), "Boxes")
    # no digits or signs of its own: those are the default's
    face(folder, "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ", 9)
    image = built(household(), theme=folder)["image"]
    assert backend.afterglow_built(image)
    project = back(image, home).project
    assert project["devices"][0]["label"] == "Living Room TV"
    assert project["settings"]["theme_folder"] == "Boxes"


def test_a_typeface_that_is_none_or_too_tall_is_refused(tmp_path):
    theme = partial(tmp_path, {"typeface": {"bold": "mine.bdf"}})
    (theme / "mine.bdf").write_text("hello", "utf-8")
    with pytest.raises(ValueError, match="mine.bdf cannot be read as a BDF font"):
        built(household(), theme=theme)
    (theme / "mine.bdf").write_text(
        "STARTFONT 2.1\nSTARTCHAR A\nENCODING 65\nDWIDTH 9 0\nBBX 8 20 0 0\nBITMAP\n"
        + "FF\n" * 20 + "ENDCHAR\nENDFONT\n", "utf-8")
    with pytest.raises(ValueError, match="mine.bdf is 20 pixels tall"):
        built(household(), theme=theme)
