"""A Harmony 1000 theme: the toolkit's pictures and the texts' looks, all of them or a few,
put into a build in place of the scaffold's, refused by the file's name when the remote
could not show them, and known again by an import. The theme is made here
(demo_themes.py); its builds were looked at in the emulators."""
import json
import shutil
from pathlib import Path

import pytest

import demo_themes
from afterglow import imaging, paths, remotes, space, themes
from afterglow.backends.contracts import BuildContext
from afterglow.backends.harmony_1000 import backend, config, generate, theming
from afterglow.backends.harmony_1000 import model as M
from afterglow.build_service import find_scaffold
from test_harmony_1000_generate import SCAFFOLD, project

IMAGES = "jar/" + theming.FOLDER
BACKGROUND = "DefaultBackground (320x240).png"


@pytest.fixture(scope="module")
def dusk(tmp_path_factory):
    return demo_themes.harmony_1000(tmp_path_factory.mktemp("dusk") / "Dusk")


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "user_folder", lambda kind: tmp_path / kind)
    monkeypatch.setattr(paths, "logos_dir", lambda: tmp_path / "logos")
    return tmp_path


def built(theme=None, **settings) -> tuple[config.Configuration, list[str], bytes]:
    made = project()
    made["settings"].update(settings)
    data, skipped = generate.build(made, directory=SCAFFOLD, theme=theme)
    return config.read(data), skipped, data


def partial(tmp_path, manifest: dict | None = None, name="Mine", **files) -> Path:
    folder = tmp_path / name
    folder.mkdir()
    (folder / "assets.json").write_text(json.dumps(manifest or {}), "utf-8")
    for path, rows in files.items():
        put(folder, path, rows)
    return folder


def put(folder: Path, name: str, rows) -> None:
    path = folder / IMAGES / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(rows if isinstance(rows, bytes) else imaging.encode(rows))


def plain(width, height, colour=(200, 40, 40, 255)):
    return [[colour] * width for _ in range(height)]


def entries(configuration) -> dict[str, bytes]:
    return {entry.name: entry.data for entry in configuration.entries}


def look_of(menu, words: str) -> dict:
    """How a screen's label with these words is drawn."""
    for value in M.walk(menu):
        if value.classname.endswith("FontRenderImp") and \
                str(value.values().get("m_wholeText")) == words:
            values = value.values()
            font = values["m_font"].items[0].values()
            return {"colour": values["m_foreground"].values()["value"] & 0xFFFFFF,
                    "shadow": values["m_shadowColor"].values()["value"] & 0xFFFFFF
                    if any(values["m_shadowOffset"].values().values()) else None,
                    "size": font["size"], "bold": bool(font["style"] & 1)}
    raise LookupError(words)


def fixed_time(monkeypatch):
    import datetime

    class Then(datetime.datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 12, 1, 12, 0)
    monkeypatch.setattr(generate, "datetime", type("module", (), {"datetime": Then}))


def test_the_example_builds_what_the_default_builds(home, monkeypatch):
    fixed_time(monkeypatch)
    themes.seed_examples()
    example = themes.folder("harmony-1000") / "Example"
    assert (example / "THEME.md").is_file()
    assert not (example / "templates").exists() and not (example / "jar" / "com").exists()
    names = [path.relative_to(example).as_posix().casefold()
             for path in example.rglob("*") if path.is_file()]
    assert len(names) == len(set(names))           # the same on Windows and macOS
    assert built(example)[1:] == built()[1:]


def test_the_manifest_says_the_looks_the_screens_have():
    """`assets.json` names each kind of text and says how it looks: what the scaffold's
    screens hold, each kind on at least one of them."""
    said = json.loads((SCAFFOLD / "assets.json").read_text("utf-8"))["text"]
    scaffold = generate.Scaffold(SCAFFOLD)
    names = scaffold.context.values()["m_imageStrings"].values()["m_fileNames"].items
    images, found = [str(name) for name in names], set()
    for menu in scaffold.menus.values():
        for item in M.walk(menu):
            render = item.values().get("m_FontRender") if item.data else None
            if render is None or render.values().get("m_font") is None:
                continue
            role = theming.role_of(item, images)
            values, font = render.values(), render.values()["m_font"].items[0].values()
            assert [values[name].values()["value"] & 0xFFFFFF
                    for name in ("m_foreground", "m_shadowColor")] == [
                        int.from_bytes(bytes(said[role][key]), "big")
                        for key in ("colour", "shadow")], role
            assert (font["size"], bool(font["style"] & 1)) == (said[role]["size"],
                                                             said[role]["bold"]), role
            found.add(role)
    assert found == set(said)


def test_a_theme_puts_its_pictures_and_texts_in_place_of_the_scaffolds(dusk):
    configuration, skipped, _data = built(dusk)
    held = entries(configuration)
    for path in (dusk / "jar").rglob("*.png"):
        name = path.relative_to(dusk / "jar").as_posix()
        assert imaging.decode(held[name])["rows"] == imaging.decode(path.read_bytes())["rows"]
    assert not configuration.problems()
    assert not any("theme" in note for note in skipped)
    amber, ink = 0xFFB454, 0x211228
    volume = look_of(configuration.menu("SetVolume"), "Volume")
    assert volume == {"colour": amber, "shadow": ink, "size": 15, "bold": True}
    assert look_of(configuration.menu("SetVolume"), "OK")["shadow"] is None
    tile = look_of(configuration.menu(generate.LIST_SCREEN), "Watch TV")
    assert tile["colour"] == 0xFFF1DC


def test_a_slide_of_the_themes_takes_the_place_of_the_scaffolds_gif(tmp_path):
    slide = "DefaultSlideShow2 (320x240).png"
    configuration, _skipped, _data = built(partial(tmp_path, **{slide: plain(320, 240)}))
    held = entries(configuration)
    assert theming.FOLDER + slide in held
    assert theming.FOLDER + slide.replace(".png", ".gif") not in held
    names = [str(name) for name in configuration.user_configuration().values()[
        "m_imageStrings"].values()["m_fileNames"].items]
    assert any(name.endswith(slide) for name in names)
    assert not any(name.endswith("ShowS2 (320x240).gif") for name in names)
    assert theming.FOLDER + "DefaultSlideShow1 (320x240).gif" in held


def test_a_theme_with_one_picture_changes_that_one_picture(tmp_path):
    before, after = entries(built()[0]), entries(built(partial(
        tmp_path, **{BACKGROUND: plain(320, 240)}))[0])
    changed = {name for name in before if before[name] != after.get(name)}
    assert {name for name in changed if name.startswith("image/")} == {
        theming.FOLDER + BACKGROUND}


def test_the_owners_own_background_wins_over_the_themes(dusk, tmp_path):
    mine = tmp_path / "mine.png"
    mine.write_bytes(imaging.encode(plain(320, 240)))
    configuration, _skipped, _data = built(dusk, background_picture=str(mine),
                                           slideshow_pictures=[str(mine)])
    names = configuration.user_configuration().values()["m_imageStrings"].values()[
        "m_fileNames"].items
    for menu in (generate.LIST_SCREEN, "SlideShow_Docked0"):
        shown = configuration.menu(menu).external[6].external[0]
        assert not str(names[int.from_bytes(shown[1:5], "big")]).startswith("themes/")


def test_everything_wrong_with_a_theme_is_said_by_its_files_names(tmp_path):
    theme = partial(tmp_path, {"text": {
        "title": {"size": 40}, "tile": {"colour": "red"}, "titel": {}, "slot": {"bold": 1}}},
        **{BACKGROUND: plain(100, 100), "help/help_pane (320x240).png": b"no picture",
           "DefaultSlideShow1 (320x240).gif": b"GIF89a other"})
    (theme / "jar" / "launch.png").write_bytes(imaging.encode(plain(320, 240, (0, 0, 0, 0))))
    with pytest.raises(ValueError) as said:
        built(theme)
    for part in ("'Mine'", f"{BACKGROUND} is 100x100 pixels, and has to be 320x240",
                 "help_pane (320x240).png cannot be read", "save a slide of your own as a PNG",
                 "launch.png has transparent pixels", "size of the text 'title'",
                 "colour of the text 'tile'", "no text 'titel'"):
        assert part in str(said.value), part


def test_a_file_nothing_is_drawn_with_is_said_and_the_build_goes_on(tmp_path):
    mask = "activities/transport/pause_mask (84x84).png"
    theme = partial(tmp_path, **{"Background.png": plain(320, 240), mask: plain(84, 84)})
    configuration, skipped, _data = built(theme)
    assert sum("not one of the files" in note for note in skipped) == 2
    assert entries(configuration)[theming.FOLDER + mask] == \
        (SCAFFOLD / IMAGES / mask).read_bytes()


def test_the_space_a_theme_takes_is_counted(home):
    """Noise does not compress, so it takes the most a theme of its size can."""
    import random
    noise = random.Random(1)
    rows = [[(*noise.randbytes(3), 255) for _ in range(320)] for _ in range(240)]
    slides = {f"DefaultSlideShow{n} (320x240).png": rows for n in (1, 2, 3)}
    theme = partial(home, name="Noise", **{BACKGROUND: rows, **slides})
    profile = remotes.get("harmony-1000")
    before, after = (space.judge(profile, built(folder)[2]) for folder in (None, theme))

    def unpacked(report):
        return next(row.used for row in report.readings if row.kind == "unpacked")
    assert unpacked(after) > unpacked(before) + 1_000_000


def test_a_theme_that_is_not_there_stops_the_build_by_its_name(home):
    made = project()
    made["settings"].update(theme_folder="Gone", out_file=str(home / "out.ezhex"))
    context = BuildContext(home, lambda _line: None, find_scaffold, themes.path)
    with pytest.raises(ValueError, match="The theme 'Gone' chosen in Remote Settings is no longer"):
        backend.build_project(made, remotes.get("harmony-1000"), context)


def back(data: bytes) -> dict:
    return backend.import_project(data, remotes.get("harmony-1000"), {"name": "read"}).project


def test_a_themed_build_comes_back_naming_its_theme_and_with_no_pictures_of_the_owners(
        dusk, home):
    shutil.copytree(dusk, themes.folder("harmony-1000") / "Dusk")
    read = back(built(dusk)[2])
    assert read["settings"]["theme_folder"] == "Dusk"
    assert not {"background_picture", "slideshow_pictures"} & read["settings"].keys()
    assert "theme_folder" not in back(built()[2])["settings"]


def test_a_theme_of_texts_alone_is_known_again_from_another(home):
    root = themes.folder("harmony-1000")
    root.mkdir(parents=True)
    for name, colour in (("Green", [80, 220, 80]), ("Pink", [250, 120, 200])):
        partial(root, {"text": {"title": {"colour": colour}, "slot": {
            "disabled": colour}}}, name)
    for name in ("Green", "Pink"):
        assert back(built(root / name)[2])["settings"]["theme_folder"] == name
    assert "theme_folder" not in back(built()[2])["settings"]
