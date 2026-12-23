"""The owner's own background and slideshow on Remote Settings (gui/remote_pictures.py),
for a remote whose profile offers them."""
import shutil

import pytest

from afterglow import backends, build_service, imaging, remotes, themes

Image = pytest.importorskip("PIL.Image")


@pytest.fixture
def tab(qapp_or_skip, monkeypatch, tmp_path):
    from afterglow import paths
    from afterglow.gui.tabs import SettingsTab
    monkeypatch.setattr(paths, "logos_dir", lambda: tmp_path / "Logos")
    (tmp_path / "Logos").mkdir()

    def made(remote="harmony-1000", **settings):
        return SettingsTab({"settings": {"remote": remote, **settings}, "devices": [],
                            "activities": [], "assets": []})
    return made


@pytest.fixture
def pick(monkeypatch, tmp_path):
    """Answers the file dialog with pictures of these colours, wider than the remote."""
    from afterglow.gui import remote_pictures

    def answer(*colours):
        files = []
        for at, colour in enumerate(colours):
            path = tmp_path / f"holiday {at}.png"
            Image.new("RGB", (900, 300), colour).save(path)
            files.append(str(path))
        monkeypatch.setattr(remote_pictures.QFileDialog, "getOpenFileNames",
                            lambda *a: (files, ""))
        monkeypatch.setattr(remote_pictures.QFileDialog, "getOpenFileName",
                            lambda *a: (files[0] if files else "", ""))
    return answer


@pytest.mark.parametrize(("remote", "size"), [("harmony-1000", (320, 240)),
                                              ("harmony-880", (128, 160))])
def test_a_chosen_background_is_made_the_remote_s_size_and_kept_in_the_project(
        tab, pick, tmp_path, remote, size):
    settings = tab(remote)
    pick("red")
    settings.background.choose_btn.click()
    settings.save()
    name = settings.project["settings"]["background_picture"]
    with Image.open(tmp_path / "Logos" / name) as kept:
        assert kept.size == size
        assert kept.getpixel((0, 0))[:3] == (255, 0, 0)      # filled, no bars
    settings.background.reset_btn.click()
    settings.save()
    assert "background_picture" not in settings.project["settings"]


@pytest.mark.parametrize("remote", ["harmony-1000", "harmony-880"])
def test_the_slideshow_takes_as_many_pictures_as_the_remote_shows(
        tab, pick, monkeypatch, remote):
    from afterglow.gui import remote_pictures
    said = []
    monkeypatch.setattr(remote_pictures.QMessageBox, "information",
                        lambda *a: said.append(a[2]))
    settings = tab(remote)
    most = remotes.get(remote).pictures_most("slideshow")
    pick(*[(at * 20, 0, 0) for at in range(most + 1)])
    settings.slideshow.add_btn.click()
    settings.save()
    assert len(settings.project["settings"]["slideshow_pictures"]) == most
    assert not settings.slideshow.add_btn.isEnabled()
    assert len(said) == 1 and f"{most + 1} you chose" in said[0]


def test_the_slideshow_s_order_can_be_changed_and_a_picture_taken_out(tab):
    settings = tab(slideshow_pictures=["a.png", "b.png", "c.png"])
    show = settings.slideshow
    show.list.setCurrentRow(0)
    assert not show.earlier_btn.isEnabled()
    show.later_btn.click()
    assert show.names() == ["b.png", "a.png", "c.png"]
    show.remove_btn.click()
    assert show.names() == ["b.png", "c.png"]
    settings.save()
    assert settings.project["settings"]["slideshow_pictures"] == ["b.png", "c.png"]


def test_how_long_each_picture_shows_is_kept_only_when_it_is_not_the_remote_s_own(tab):
    settings = tab(slideshow_seconds=12)
    least, most, default = remotes.get("harmony-1000").picture_seconds("slideshow")
    assert (settings.slideshow.spin.value(), default) == (12, 3)
    assert (settings.slideshow.spin.minimum(), settings.slideshow.spin.maximum()) == (
        least, most)
    settings.slideshow.spin.setValue(20)
    settings.save()
    assert settings.project["settings"]["slideshow_seconds"] == 20
    settings.slideshow.spin.setValue(default)
    settings.save()
    assert "slideshow_seconds" not in settings.project["settings"]


def test_a_picture_that_is_gone_is_said(tab):
    settings = tab(background_picture="gone.png", slideshow_pictures=["lost.png"])
    assert settings.background.said.text() == "gone.png (missing)"
    assert settings.slideshow.list.item(0).text() == "lost.png (missing)"


def test_a_file_that_is_no_picture_is_said_and_left_out(tab, monkeypatch, tmp_path):
    from afterglow.gui import remote_pictures
    (tmp_path / "notes.png").write_text("not a picture")
    monkeypatch.setattr(remote_pictures.QFileDialog, "getOpenFileName",
                        lambda *a: (str(tmp_path / "notes.png"), ""))
    said = []
    monkeypatch.setattr(remote_pictures.QMessageBox, "warning",
                        lambda *a: said.append(a[2]))
    settings = tab()
    settings.background.choose_btn.click()
    assert settings.background.name is None
    assert len(said) == 1 and said[0].startswith("notes.png could not be used")


@pytest.mark.parametrize("remote", [r.id for r in remotes.load_all()])
def test_the_rows_show_only_where_the_remote_has_them(tab, remote):
    settings = tab(remote)
    offered = remotes.get(remote).settings_fields
    assert settings.form.isRowVisible(settings.background) == ("background" in offered)
    assert settings.form.isRowVisible(settings.slideshow) == ("slideshow" in offered)


BOTH = [r.id for r in remotes.load_all() if {"theme", "background"} <= set(r.settings_fields)]
FILES = {"harmony-1000": "jar/image/themes/HarmonyDefault/Images/DefaultBackground (320x240).png"}


@pytest.fixture
def theme(monkeypatch, tmp_path):
    """Puts a theme among the owner's, holding this picture and else nothing."""
    from afterglow import paths
    monkeypatch.setattr(paths, "user_folder", lambda kind: tmp_path / "home" / kind)

    def made(remote, name, picture=None, manifest="{}", file=None):
        folder = themes.folder(remote) / name
        folder.mkdir(parents=True)
        (folder / "assets.json").write_text(manifest)
        if picture is not None:
            path = folder / (file or FILES.get(remote, "images/background.png"))
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(picture)
        return folder
    return made


def _red(remote):
    wide, high = remotes.get(remote).picture_size("background")
    return imaging.encode([[(200, 30, 30, 255)] * wide] * high)


def _choose(settings, name):
    settings.theme.setCurrentIndex(settings.theme.findData(name))
    settings.theme.activated.emit(settings.theme.currentIndex())


def test_every_remote_with_themes_and_pictures_of_the_owner_s_says_which_files_they_are():
    assert {"harmony-1000", "harmony-880", "harmony-885", "harmony-880-pro"} <= set(BOTH)
    assert {"harmony-785", "harmony-720"} <= set(BOTH)
    for profile in remotes.load_all():
        if "theme" in profile.settings_fields:
            assert ("background" in profile.settings_fields) == (
                "slideshow" in profile.settings_fields) == (profile.id in BOTH)
    for remote in BOTH:
        assert hasattr(backends.for_profile(remotes.get(remote)), "theme_pictures"), remote


@pytest.mark.parametrize("remote", BOTH)
def test_the_background_row_says_the_theme_s_picture_as_soon_as_the_theme_is_chosen(
        tab, theme, remote):
    theme(remote, "Red", _red(remote))
    settings = tab(remote)
    row = settings.background
    assert (row.said.text(), row.shown.pixmap().isNull()) == ("The remote's own", True)
    _choose(settings, "Red")
    assert row.said.text() == "The theme's picture"
    assert row.shown.pixmap().toImage().pixelColor(5, 5).red() == 200
    assert not row.reset_btn.isVisibleTo(row)
    settings.save()
    assert "background_picture" not in settings.project["settings"]
    _choose(settings, "")
    assert (row.said.text(), row.shown.pixmap().isNull()) == ("The remote's own", True)
    # and in a project opened with it
    assert tab(remote, theme_folder="Red").background.said.text() == "The theme's picture"


@pytest.mark.parametrize("remote", BOTH)
def test_a_theme_without_a_background_of_its_own_leaves_the_remote_s(tab, theme, remote):
    """None, the example's copied and left as it was, or a theme that is gone."""
    theme(remote, "Icons only")
    standing = build_service.find_scaffold(remote)
    if remote != "harmony-1000":                 # the family shares the 880's
        standing = standing.parent / "harmony-880"
    theme(remote, "Copied",
          (standing / FILES.get(remote, "images/background.png")).read_bytes())
    for name in ("Icons only", "Copied", "Gone"):
        assert tab(remote, theme_folder=name).background.said.text() == "The remote's own"


@pytest.mark.parametrize("remote", BOTH)
def test_the_owner_s_picture_is_named_over_the_theme_s(tab, theme, pick, remote):
    theme(remote, "Red", _red(remote))
    settings = tab(remote, theme_folder="Red")
    row = settings.background
    pick("blue")
    row.choose_btn.click()
    assert row.said.text() == row.name and row.name.startswith("holiday")
    assert row.shown.pixmap().toImage().pixelColor(5, 5).blue() == 255
    assert row.reset_btn.isVisibleTo(row) and row.reset_btn.text() == "Use the theme's"
    _choose(settings, "")
    assert row.said.text() == row.name and row.reset_btn.text() == "Use the remote's own"
    _choose(settings, "Red")
    row.reset_btn.click()
    assert row.said.text() == "The theme's picture"


def test_an_880_theme_that_names_its_background_itself_is_shown_with_it(tab, theme):
    theme("harmony-880", "Named", _red("harmony-880"), file="sky.png",
          manifest='{"pictures": {"background": {"file": "sky.png"}}}')
    settings = tab("harmony-880", theme_folder="Named")
    assert settings.background.said.text() == "The theme's picture"


@pytest.mark.parametrize("manifest", ["not json", "[]", '{"pictures": []}'])
def test_a_theme_that_cannot_be_read_does_not_stop_remote_settings(tab, theme, manifest):
    theme("harmony-880", "Broken", _red("harmony-880"), manifest=manifest)
    assert tab("harmony-880", theme_folder="Broken").background.said.text() == \
        "The remote's own"


def _slides(remote) -> list[str]:
    """What a theme's slides are called."""
    if remote == "harmony-1000":
        return [FILES[remote].replace("Background", f"SlideShow{number}") for number in (1, 2, 3)]
    return [f"images/slide-{number}.png" for number in (1, 2, 3)]


def _put(folder, files, data):
    for name in files:
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(data)


@pytest.mark.parametrize("remote", BOTH)
def test_the_slideshow_row_says_whose_pictures_show_and_what_removing_yours_leaves(
        tab, theme, pick, remote):
    _put(theme(remote, "Red"), _slides(remote), _red(remote))
    _put(theme(remote, "One slide"), _slides(remote)[1:2], _red(remote))
    settings = tab(remote)
    said = settings.slideshow.said
    assert said.text().startswith("The remote's own pictures. Add up to ")
    _choose(settings, "Red")
    assert said.text().startswith("The theme's pictures. Add up to ")
    _choose(settings, "One slide")
    assert said.text().startswith("The theme's and the remote's own pictures. ")
    settings.save()
    assert "slideshow_pictures" not in settings.project["settings"]
    # the owner's stand over them, and the row says what is under
    pick("blue")
    settings.slideshow.add_btn.click()
    _choose(settings, "Red")
    assert said.text() == "1 of at most 8 pictures. Remove them all to show the theme's."
    _choose(settings, "")
    assert said.text().endswith("Remove them all to show the remote's own.")
    _choose(settings, "Red")
    settings.slideshow.remove_btn.click()
    assert said.text().startswith("The theme's pictures. ")


@pytest.mark.parametrize("remote", BOTH)
def test_a_theme_with_the_example_s_slides_or_none_leaves_the_remote_s(tab, theme, remote):
    themes.seed_examples()
    theme(remote, "Icons only")
    shutil.copytree(themes.folder(remote) / "Example", themes.folder(remote) / "Copied")
    assert themes.path(remote, "Copied")
    for name in ("Icons only", "Copied", "Gone"):
        settings = tab(remote, theme_folder=name)
        assert settings.slideshow.said.text().startswith("The remote's own pictures. "), name
        assert settings.background.said.text() == "The remote's own", name
