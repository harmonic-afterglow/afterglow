"""An imported 900/1100 configuration's favourite logos are copied to
Logos/Imported/<file>/ and named in the project's assets; the favourites editor looked
only in Logos/ by the bare name, so each row showed its file name and the preview its
label instead of the logo."""
from __future__ import annotations


def test_a_logo_the_project_carries_is_found_where_the_project_says(qapp_or_skip, tmp_path,
                                                                     monkeypatch):
    from afterglow.gui import activity_buttons
    kept = tmp_path / "Logos" / "Imported" / "living-room"
    kept.mkdir(parents=True)
    (kept / "bbc1.png").write_bytes(b"png")
    monkeypatch.setattr(activity_buttons, "prepared_dir", lambda: tmp_path / "Logos")
    assert activity_buttons._find_image("bbc1.png") is None
    activity_buttons.know_project_pictures(
        [{"name": "bbc1.png", "source": str(kept / "bbc1.png")}])
    try:
        assert activity_buttons._find_image("bbc1.png") == kept / "bbc1.png"
    finally:
        activity_buttons.know_project_pictures([])


def test_the_activities_tab_tells_the_finder_before_an_editor_opens():
    """Each place the tab opens an activity editor or wizard names the project's
    pictures first."""
    import inspect

    from afterglow.gui import tabs
    for method in ("add_activity", "edit_activity", "duplicate_activity"):
        source = inspect.getsource(getattr(tabs.ActivitiesTab, method))
        assert "know_project_pictures(" in source, method
