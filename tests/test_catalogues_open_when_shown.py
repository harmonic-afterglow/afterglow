"""Every Add, Edit and Duplicate Device built the Change model section's search page, and
its "All sources" opened the online catalogues there and then - a download on every edit,
even a rename, and on a slow or no network a wait and an error nobody asked for. They
open when the page is first shown, and a source that fails says so."""
from __future__ import annotations


def _counting(monkeypatch, fail=False):
    from afterglow import corpus_provider
    opened = []

    class Catalogue:
        def manufacturers(self, limit=0):
            return []

        def manufacturer(self, name):
            return None

        def models(self, manufacturer, query, limit=0):
            return []

    def opener(**_kwargs):
        opened.append(1)
        if fail:
            raise OSError("the network is unreachable")
        return Catalogue()

    monkeypatch.setattr(corpus_provider, "online_logitech_catalog", opener)
    return opened


def _page():
    from afterglow.gui.device_search import SearchPage
    from afterglow.gui.source_settings import SourcePreferences
    prefs = SourcePreferences(local_devices=True, logitech_online=True,
                              flipper_irdb_online=False, irdb_online=False)
    return SearchPage([], {"mfr": "Sony", "model": "X"}, source_preferences=prefs,
                      replacing=True)


def test_building_the_page_opens_no_online_catalogue(qapp_or_skip, monkeypatch):
    opened = _counting(monkeypatch)
    page = _page()
    assert opened == []
    page.show()
    assert opened == [1], "opened when it is first shown"
    page.hide()
    page.show()
    assert opened == [1], "and only once"


def test_a_catalogue_that_cannot_open_is_said_on_all_sources(qapp_or_skip, monkeypatch):
    _counting(monkeypatch, fail=True)
    page = _page()
    page.show()
    assert not page._status_lbl.isHidden()
    assert page._status_lbl.text()
