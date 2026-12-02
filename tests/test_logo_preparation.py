"""A favourite's logo has to fit the cell the touchscreen draws it into.

The remote resizes nothing. It copies the file out of the configuration and paints it,
so whatever is put in is what appears - and a picture straight off a website is twenty
times too big in each direction.

This was written after finding that the fitting step existed but nothing called it: the
favourites dialog had been rewritten to copy the chosen file through untouched. It went
unnoticed because the logos to hand were already exactly 90x54, so every test and every
real config looked right.
"""
import pytest

pytest.importorskip("PIL")

from PIL import Image                                            # noqa: E402


@pytest.fixture
def prepare(qapp_or_skip):
    from afterglow.gui.activity_buttons import prepare_logo
    return prepare_logo


def source(tmp_path, size, name="Some Channel.png", colour=(255, 0, 0, 255)):
    path = tmp_path / name
    Image.new("RGBA", size, colour).save(path)
    return path


def test_an_oversized_picture_comes_back_the_size_of_the_cell(prepare, tmp_path):
    from afterglow.gui.activity_buttons import LOGO_H, LOGO_W
    out = prepare(source(tmp_path, (2000, 1500)))
    assert Image.open(out).size == (LOGO_W, LOGO_H)


def test_a_tiny_picture_is_not_left_tiny(prepare, tmp_path):
    """Scaling has to work in both directions; a 16-pixel favicon is a real thing to
    pick, and left alone it is a speck in the corner of the cell."""
    out = prepare(source(tmp_path, (16, 16)))
    image = Image.open(out)
    assert image.size == (90, 54)
    assert image.split()[3].getbbox()[2] > 20, "artwork was not scaled up to fill"


def test_the_artwork_is_centred_with_its_breathing_room(prepare, tmp_path):
    from afterglow.gui.activity_buttons import DEFAULT_ROOM, LOGO_H, LOGO_W
    left, top, right, bottom = Image.open(
        prepare(source(tmp_path, (400, 400), colour=(255, 0, 0, 128)))).split()[3].getbbox()
    assert bottom - top == round(LOGO_H * (100 - DEFAULT_ROOM) / 100)
    assert abs(left - (LOGO_W - right)) <= 1, "not centred horizontally"
    assert abs(top - (LOGO_H - bottom)) <= 1, "not centred vertically"


def test_whatever_went_in_comes_out_as_a_png(prepare, tmp_path):
    """Every logo in every real configuration is a PNG, and the name is settled here so
    that the <Image> the config names and the file the build copies cannot disagree."""
    jpeg = tmp_path / "Logo Off A Website.jpg"
    Image.new("RGB", (800, 600), (0, 128, 255)).save(jpeg)
    out = prepare(jpeg)
    assert out.suffix == ".png"
    assert out.name == "logooffawebsite.png"
    assert out.read_bytes()[:4] == b"\x89PNG"


def test_a_prepared_logo_is_small_enough_to_ship(prepare, tmp_path):
    """Logos in real dumps run 1.5-4 kB. The whole configuration goes onto the remote's
    flash, so a megabyte of favourite is not free."""
    out = prepare(source(tmp_path, (3000, 3000)))
    assert out.stat().st_size < 8000, out.stat().st_size


def test_a_prepared_logo_can_be_found_again(prepare, tmp_path):
    """The table previews a favourite by looking its filename up, so wherever prepared
    logos are written has to be one of the places that search covers."""
    from afterglow.gui.activity_buttons import _find_image
    out = prepare(source(tmp_path, (200, 200)))
    assert _find_image(out.name) == out


def test_two_pictures_of_one_name_do_not_replace_each_other(prepare, tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    red = prepare(source(tmp_path / "a", (90, 54), "logo.png", (255, 0, 0, 255)))
    blue = prepare(source(tmp_path / "b", (90, 54), "logo.png", (0, 0, 255, 255)))
    assert red != blue
    assert Image.open(red).getpixel((45, 27))[:3] == (255, 0, 0)
    assert Image.open(blue).getpixel((45, 27))[:3] == (0, 0, 255)
    # the same picture again is the same file
    assert prepare(source(tmp_path / "a", (90, 54), "logo.png", (255, 0, 0, 255))) == red


# The 900: Logitech's logos for it are 89x55 and fill the button edge to edge (all 103
# distinct ones in the testers' configurations). A tester's own logos came out a third
# of the button, the blue showing round them, even one taken from such a configuration.

def test_the_900_says_its_logo_size():
    from afterglow import remotes
    assert remotes.get("harmony-900").favourite_logo_size == (89, 55)
    # the One's and the 800's are drawn in their button's 73x42 box (pictures.LOGO_BOX)
    assert remotes.get("harmony-one").favourite_logo_size == (73, 42)
    assert remotes.get("harmony-800").favourite_logo_size == (73, 42)
    assert remotes.get("harmony-1100").favourite_logo_size is None   # none measured


def test_a_logo_already_the_remotes_size_is_kept_as_it_is(prepare, tmp_path):
    path = tmp_path / "Sozcu TV.png"
    original = Image.new("RGBA", (89, 55), (200, 0, 0, 255))
    original.putpixel((3, 3), (255, 255, 255, 255))
    original.save(path)
    out = Image.open(prepare(path, size=(89, 55))).convert("RGBA")
    assert out.size == (89, 55)
    assert list(out.getdata()) == list(original.getdata())


def test_an_opaque_picture_fills_the_whole_button(prepare, tmp_path):
    """A square picture on a wide button: scaled to its height, and the sides painted in
    its own background, so no button shows round it."""
    path = tmp_path / "square.png"
    picture = Image.new("RGBA", (300, 300), (0, 60, 200, 255))
    for x in range(100, 200):
        for y in range(100, 200):
            picture.putpixel((x, y), (255, 255, 255, 255))
    picture.save(path)
    out = Image.open(prepare(path, size=(89, 55))).convert("RGBA")
    assert out.size == (89, 55)
    assert out.split()[3].getextrema() == (255, 255)            # opaque edge to edge
    assert out.getpixel((1, 1))[:3] == (0, 60, 200)              # the margin is its colour
    assert out.getpixel((44, 27))[:3] == (255, 255, 255)


def test_a_transparent_wordmark_is_as_big_as_the_button_allows(prepare, tmp_path):
    path = tmp_path / "wordmark.png"
    picture = Image.new("RGBA", (400, 200), (0, 0, 0, 0))
    for x in range(50, 350):
        for y in range(50, 150):
            picture.putpixel((x, y), (255, 0, 0, 255))
    picture.save(path)
    left, top, right, bottom = Image.open(
        prepare(path, size=(89, 55), room=0)).split()[3].getbbox()
    assert (left, right) == (0, 89)                              # its width fills the cell
    assert bottom - top >= 28


# Breathing room: how much of the button is left round a logo, chosen in the favourite's
# dialog and seen there as it changes. A logo the remote's own size starts at none.

def test_a_logo_the_remotes_size_starts_with_no_room_and_another_with_some(tmp_path):
    from afterglow.gui.activity_buttons import DEFAULT_ROOM, default_room
    assert default_room(source(tmp_path, (89, 55), "exact.png"), (89, 55)) == 0
    assert default_room(source(tmp_path, (150, 88), "rai1.jpg.png"), (89, 55)) == DEFAULT_ROOM
    assert default_room(source(tmp_path, (73, 42), "one.png"), (73, 42)) == 0
    assert default_room(source(tmp_path, (90, 54), "cell.png")) == 0


def test_room_shrinks_the_artwork_and_keeps_an_opaque_logo_s_background(prepare, tmp_path):
    path = tmp_path / "badge.png"
    picture = Image.new("RGBA", (89, 55), (0, 60, 200, 255))
    for x in range(20, 69):
        for y in range(10, 45):
            picture.putpixel((x, y), (255, 255, 255, 255))
    picture.save(path)
    kept = Image.open(prepare(path, size=(89, 55))).convert("RGBA")
    roomy = Image.open(prepare(path, size=(89, 55), room=40)).convert("RGBA")
    assert roomy.size == kept.size == (89, 55)
    assert roomy.split()[3].getextrema() == (255, 255)          # still no button showing
    white = [sum(1 for x in range(89) for y in range(55)
                 if image.getpixel((x, y))[:3] == (255, 255, 255)) for image in (kept, roomy)]
    assert white[1] < white[0] * 0.5


def test_room_on_a_transparent_logo_leaves_the_button_round_it(prepare, tmp_path):
    path = tmp_path / "wordmark.png"
    picture = Image.new("RGBA", (400, 200), (0, 0, 0, 0))
    picture.paste(Image.new("RGBA", (300, 100), (255, 0, 0, 255)), (50, 50))
    picture.save(path)
    left, top, right, bottom = Image.open(
        prepare(path, size=(89, 55), room=20)).split()[3].getbbox()
    assert right - left == round(89 * 0.8)
    assert left > 0


def test_the_favourite_dialog_shows_the_room_as_it_changes(qapp_or_skip, tmp_path,
                                                           monkeypatch):
    from afterglow import paths
    from afterglow.gui.activity_buttons import DEFAULT_ROOM, LOGO_ZOOM, FavouriteDialog
    monkeypatch.setattr(paths, "logos_dir", lambda: tmp_path / "Logos")
    devices = [{"id": "1", "label": "TV", "commands": []}]
    dialog = FavouriteDialog(devices, logos=True, logo_size=(89, 55))
    assert not dialog.room.isEnabled()                         # nothing to fit yet
    assert dialog._take(source(tmp_path, (150, 88), "Rai1_it.png",
                                        (255, 0, 0, 200)), picked=True)
    assert dialog.room.isEnabled() and dialog.room.value() == DEFAULT_ROOM
    shown = dialog.preview.pixmap()
    assert (shown.width(), shown.height()) == (89 * LOGO_ZOOM, 55 * LOGO_ZOOM)
    assert dialog.room_value.text() == f"{DEFAULT_ROOM} %"
    dialog.room.setValue(0)
    assert dialog._fitted.split()[3].getbbox()[::2] == (0, 89)  # edge to edge
    assert dialog._fitted.info["artwork"][::2] == (0, 89)
    dialog.room.setValue(30)
    left, top, right, bottom = dialog._fitted.info["artwork"]
    assert left > 0 and dialog.room_value.text() == "30 %"
    # the room is hatched in the preview, the artwork is not
    hatched = dialog.preview.pixmap().toImage()
    corner = [hatched.pixelColor(x, y).getRgb()[:3] for x in range(8) for y in range(8)]
    assert len(set(corner)) > 1
    middle = dialog._fitted.getpixel((44, 27))[:3]
    assert hatched.pixelColor(44 * LOGO_ZOOM, 27 * LOGO_ZOOM).getRgb()[:3] == middle
    assert dialog._fitted.split()[3].getbbox()[2] - dialog._fitted.split()[3].getbbox()[0] \
        < 89 * 0.75
    dialog.label_edit.setText("Rai 1")
    dialog.action.value = lambda: ("channel", "1")
    dialog.action.problem = lambda: None
    dialog.accept()
    label, _kind, _payload, image = dialog.result_data
    saved = Image.open(tmp_path / "Logos" / image)
    assert saved.size == (89, 55) and image == "rai1_it.png"
