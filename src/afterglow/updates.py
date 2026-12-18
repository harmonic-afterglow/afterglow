"""Whether a newer Afterglow has been released.

The application asks GitHub for the newest release of its own repository - the API's
``releases/latest``, which leaves pre-releases out - and says so when it is newer than
the running version. It never downloads or installs anything: it points at the release
page. The request carries nothing but itself: a plain ``Afterglow/<version>`` agent, no
identifiers, no parameters. Nothing here imports Qt; the window's side is
``gui/update_check.py``.

A failed check (offline, rate-limited, an answer that is not a release) is said only when
someone asked for it; the automatic one stays silent.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass

REPOSITORY = "harmonic-afterglow/afterglow"
LATEST_URL = f"https://api.github.com/repos/{REPOSITORY}/releases/latest"
RELEASES_PAGE = f"https://github.com/{REPOSITORY}/releases"
TIMEOUT_S = 10
DAY_S = 24 * 60 * 60

# `AFTERGLOW_UPDATE_URL` asks elsewhere (a `file://` answer, for looking at the window);
# `AFTERGLOW_NO_UPDATE_CHECK` turns the automatic check off, as the tests do.
URL_VARIABLE = "AFTERGLOW_UPDATE_URL"
OFF_VARIABLE = "AFTERGLOW_NO_UPDATE_CHECK"


class CheckFailed(Exception):
    """GitHub could not be asked, or did not answer with a release."""


@dataclass(frozen=True)
class Release:
    tag: str            # as published: v0.3.0-beta.8
    page: str           # the release's page on GitHub

    @property
    def version(self) -> str:
        return self.tag[1:] if self.tag[:1] in "vV" else self.tag


# 0.3.0, 0.3.0-beta.7.1 (a tag), 0.3.0b8 (the project's own, PEP 440), each perhaps
# with a build's "+g<commit>"
_VERSION = re.compile(
    r"^[vV]?(?P<release>\d+(?:\.\d+)*)"
    r"(?:[-.]?(?P<kind>alpha|beta|rc|a|b|c)[-.]?(?P<number>\d+(?:\.\d+)*)?)?"
    r"(?:\+[0-9A-Za-z.]+)?$")
_KINDS = {"alpha": 0, "a": 0, "beta": 1, "b": 1, "rc": 2, "c": 2}


def version_key(text: str) -> tuple | None:
    """A version in an order to compare by: a release after its own pre-releases, those
    in their own order (0.3.0-beta.7 < 0.3.0-beta.7.1 < 0.3.0-beta.8 < 0.3.0), a build's
    "+g<commit>" by its version alone. None for what is not a version."""
    match = _VERSION.match((text or "").strip())
    if match is None:
        return None
    release = [int(part) for part in match["release"].split(".")]
    while len(release) > 1 and release[-1] == 0:
        release.pop()                               # 0.3 and 0.3.0 are the same
    if match["kind"] is None:
        stage: tuple = (1,)
    else:
        numbers = [int(part) for part in (match["number"] or "0").split(".")]
        stage = (0, _KINDS[match["kind"]], *numbers)
    return (tuple(release), stage)


def is_newer(tag: str, running: str) -> bool:
    """Whether release ``tag`` is newer than the ``running`` version. Either one not a
    version: not newer - nothing is said rather than something wrong."""
    new, now = version_key(tag), version_key(running)
    return new is not None and now is not None and new > now


def due(last_checked: float | None, now: float) -> bool:
    """Whether the automatic check may ask again: once a day, and at once after a clock
    set back."""
    return last_checked is None or not 0 <= now - last_checked < DAY_S


def automatic_allowed() -> bool:
    return not os.environ.get(OFF_VARIABLE)


def _page(tag: str, given) -> str:
    """The release's page: GitHub's own link when it is one of this repository's, else
    made from the tag - an answer never sends the browser anywhere else."""
    if isinstance(given, str) and given.startswith(f"https://github.com/{REPOSITORY}/"):
        return given
    return f"{RELEASES_PAGE}/tag/{tag}"


def fetch(version: str, *, url: str | None = None, timeout: float = TIMEOUT_S,
          opener=None) -> Release:
    """The newest release, asked of GitHub. Raises `CheckFailed` for anything that is not
    an answer with a tag."""
    import urllib.request
    target = url or os.environ.get(URL_VARIABLE) or LATEST_URL
    request = urllib.request.Request(target, headers={
        "User-Agent": f"Afterglow/{version}",
        "Accept": "application/vnd.github+json"})
    try:
        with (opener or urllib.request.urlopen)(request, timeout=timeout) as answer:
            data = json.loads(answer.read(256 * 1024).decode("utf-8"))
    except Exception as exc:                        # offline, refused, not JSON
        raise CheckFailed(str(exc)) from exc
    tag = data.get("tag_name") if isinstance(data, dict) else None
    if not isinstance(tag, str) or version_key(tag) is None:
        raise CheckFailed("the answer names no release")
    return Release(tag, _page(tag, data.get("html_url")))
