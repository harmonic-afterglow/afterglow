"""The owner's own background and slideshow on Remote Settings (gui/remote_pictures.py),
for a remote whose profile offers them."""
import pytest

from afterglow import remotes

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
    assert settings.background.shown.text() == "gone.png (missing)"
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
