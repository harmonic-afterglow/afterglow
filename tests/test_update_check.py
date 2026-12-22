"""The update check: whether a newer Afterglow is out, asked of GitHub at most once a
day and said without getting in the way. No test here goes online: every fetch is a
stand-in, or a `file://` answer."""
from __future__ import annotations

import io
import json

import pytest

from afterglow import updates

# every tag Afterglow has published, oldest first
TAGS = ["v0.1.0", "v0.1.1", "v0.2.0-beta.1", "v0.2.0-beta.2", "v0.2.0-beta.3",
        "v0.2.0-beta.4", "v0.2.0", "v0.3.0-beta.1", "v0.3.0-beta.2", "v0.3.0-beta.2.1",
        "v0.3.0-beta.3", "v0.3.0-beta.4", "v0.3.0-beta.5", "v0.3.0-beta.6",
        "v0.3.0-beta.7", "v0.3.0-beta.7.1", "v0.3.0-beta.8"]


# the order of versions
def test_every_published_tag_is_newer_than_the_one_before():
    keys = [updates.version_key(tag) for tag in TAGS]
    assert None not in keys
    assert keys == sorted(keys) and len(set(keys)) == len(keys)


def test_a_release_is_newer_than_its_betas_and_older_than_the_next_one():
    assert updates.is_newer("v0.3.0", "v0.3.0-beta.8")
    assert updates.is_newer("v0.3.0-beta.8", "0.3.0-beta.7.1")
    assert updates.is_newer("v0.4.0-beta.1", "0.3.0")
    assert not updates.is_newer("v0.3.0-beta.8", "0.3.0")
    assert updates.is_newer("v0.3.0-rc1", "0.3.0b8") and updates.is_newer("v0.3.0", "0.3.0rc1")


@pytest.mark.parametrize("running", ["0.3.0b8", "0.3.0b8+g1a2b3c4", "v0.3.0-beta.8",
                                     "0.3.0b9+g1a2b3c4", "0.3.1"])
def test_a_build_is_never_told_to_update_to_its_own_version_or_an_older_one(running):
    # the project's own version (PEP 440), a bundle's with its commit, a tag's
    assert not updates.is_newer("v0.3.0-beta.8", running)


@pytest.mark.parametrize("text", ["unknown", "", "latest", "v0.3.0-gamma.1", None])
def test_what_is_not_a_version_is_never_newer(text):
    assert updates.version_key(text) is None
    assert not updates.is_newer(text, "0.3.0b8") and not updates.is_newer("v9.0.0", text)


# once a day
def test_the_automatic_check_asks_once_a_day():
    day = updates.DAY_S
    assert updates.due(None, 1000.0)
    assert not updates.due(1000.0, 1000.0 + day - 1)
    assert updates.due(1000.0, 1000.0 + day)
    assert updates.due(1000.0, 500.0)               # the clock set back


# asking
class _Answer(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False


def _opener(body, seen=None):
    def opener(request, timeout):
        if seen is not None:
            seen.append((request, timeout))
        if isinstance(body, Exception):
            raise body
        return _Answer(body if isinstance(body, bytes) else json.dumps(body).encode())
    return opener


def test_the_request_says_only_that_it_is_afterglow():
    seen = []
    release = updates.fetch("0.3.0b8", opener=_opener(
        {"tag_name": "v0.3.0", "html_url": "https://github.com/harmonic-afterglow/"
         "afterglow/releases/tag/v0.3.0", "body": "..."}, seen))
    assert release == updates.Release(
        "v0.3.0", "https://github.com/harmonic-afterglow/afterglow/releases/tag/v0.3.0")
    assert release.version == "0.3.0"
    request, timeout = seen[0]
    assert request.full_url == updates.LATEST_URL and "?" not in request.full_url
    assert request.get_method() == "GET" and request.data is None
    assert request.get_header("User-agent") == "Afterglow/0.3.0b8"
    assert set(dict(request.header_items())) == {"User-agent", "Accept"}
    assert timeout == updates.TIMEOUT_S


def test_an_answer_never_sends_the_browser_elsewhere():
    release = updates.fetch("0.3.0b8", opener=_opener(
        {"tag_name": "v0.3.0", "html_url": "https://example.com/afterglow"}))
    assert release.page == "https://github.com/harmonic-afterglow/afterglow/releases/tag/v0.3.0"


@pytest.mark.parametrize("body", [OSError("offline"), b"<html>rate limited</html>",
                                  {"message": "API rate limit exceeded"},
                                  {"tag_name": "nightly"}, ["v0.3.0"]])
def test_anything_but_a_release_is_a_failed_check(body):
    with pytest.raises(updates.CheckFailed):
        updates.fetch("0.3.0b8", opener=_opener(body))


def test_the_answer_may_come_from_elsewhere(tmp_path, monkeypatch):
    answer = tmp_path / "latest.json"
    answer.write_text(json.dumps({"tag_name": "v0.4.0"}))
    monkeypatch.setenv(updates.URL_VARIABLE, answer.as_uri())
    assert updates.fetch("0.3.0b8").tag == "v0.4.0"


def test_the_tests_never_check_by_themselves():
    assert not updates.automatic_allowed()


# the window's side
@pytest.fixture
def check(qapp_or_skip, monkeypatch):
    from afterglow.qt.QtCore import QSettings
    from afterglow.qt.QtWidgets import QStatusBar
    from afterglow.gui import update_check
    monkeypatch.delenv(updates.OFF_VARIABLE, raising=False)
    monkeypatch.setattr(update_check, "_running", lambda: "0.3.0b8")
    settings = QSettings("Afterglow", "Afterglow")
    for key in (update_check.AUTOMATIC_KEY, update_check.CHECKED_KEY,
                update_check.SEEN_KEY, update_check.SKIPPED_KEY):
        settings.remove(key)
    asked, clock = [], [1_000_000.0]

    def make(answer):
        def fetch(version):
            asked.append(version)
            if isinstance(answer, Exception):
                raise answer
            return answer
        bar = QStatusBar()
        made = update_check.UpdateCheck(bar, fetch=fetch, clock=lambda: clock[0],
                                        settings=settings)
        made.bar = bar
        return made
    return make, asked, clock, settings


def _run(check_):
    from afterglow.qt.QtWidgets import QApplication
    check_.wait()
    for _ in range(5):
        QApplication.processEvents()


NEWER = updates.Release("v0.4.0", "https://github.com/harmonic-afterglow/afterglow/"
                                  "releases/tag/v0.4.0")


def test_a_newer_release_shows_in_the_status_bar(check):
    make, asked, _clock, _settings = check
    found = make(NEWER)
    assert found.start()
    _run(found)
    assert asked == ["0.3.0b8"]
    assert not found.field.isHidden()
    assert found.field.text() == "Afterglow 0.4.0 is available"
    assert [a.text() for a in found.field.menu().actions()] == [
        "Open the release page", "Skip this version"]


@pytest.mark.parametrize("answer", [updates.Release("v0.3.0-beta.8", "x"),
                                    updates.CheckFailed("offline"), OSError("refused"),
                                    ValueError("garbled")])
def test_the_same_version_or_a_failure_says_nothing(check, answer):
    make, asked, _clock, _settings = check
    quiet = make(answer)
    assert quiet.start()
    _run(quiet)
    assert asked and quiet.field.isHidden()


def test_it_asks_again_only_after_a_day(check):
    make, asked, clock, _settings = check
    first = make(NEWER)
    first.start()
    _run(first)
    assert not make(NEWER).start()
    clock[0] += updates.DAY_S
    assert make(NEWER).start()
    assert len(asked) == 1        # the third was not run here; it asked to


def test_a_skipped_version_is_not_shown_again_but_the_next_one_is(check):
    make, _asked, clock, settings = check
    found = make(NEWER)
    found.start()
    _run(found)
    found.skip.trigger()
    assert found.field.isHidden()
    clock[0] += updates.DAY_S
    again = make(NEWER)
    again.start()
    _run(again)
    assert again.field.isHidden()
    clock[0] += updates.DAY_S
    later = make(updates.Release("v0.4.1", "x"))
    later.start()
    _run(later)
    assert not later.field.isHidden()


def test_the_setting_turns_the_automatic_check_off(check):
    from afterglow.gui import update_check
    make, asked, _clock, settings = check
    update_check.set_automatic(False, settings)
    assert not make(NEWER).start() and asked == []


def test_check_for_updates_always_answers_and_holds_the_setting(check, monkeypatch):
    from afterglow.gui import background, update_check
    _make, _asked, _clock, settings = check
    monkeypatch.setattr(background, "call", lambda _parent, _message, work, **_kw: work())

    def answered(answer):
        def fetch(_version):
            if isinstance(answer, Exception):
                raise answer
            return answer
        return update_check.check_now(None, fetch=fetch, settings=settings)
    newer = answered(NEWER)
    assert newer.answer.text() == "Afterglow 0.4.0 is available. You have 0.3.0b8."
    assert newer.page is not None
    same = answered(updates.Release("v0.3.0-beta.8", "x"))
    assert same.answer.text() == "You have the latest Afterglow (0.3.0b8)." and same.page is None
    failed = answered(updates.CheckFailed("offline"))
    assert failed.answer.text().startswith("Could not check for updates")
    assert "github.com" in failed.findChildren(type(failed.answer))[-1].text()
    # the setting, there whatever the answer
    assert failed.automatic.isChecked()
    failed.automatic.setChecked(False)
    assert not update_check.automatic_on(settings)
    for dialog in (newer, same, failed):
        dialog.close()


def test_the_help_menu_has_check_for_updates(qapp_or_skip, capfd):
    from afterglow.gui.app import MainWindow
    window = MainWindow()
    menus = {action.text(): action.menu() for action in window.menuBar().actions()}
    assert "Check for Updates..." in [a.text() for a in menus["Help"].actions()]
    assert window.update_check.field.isHidden()
    assert "QStatusBar::insertPermanentWidget" not in capfd.readouterr().err
    window.close()
