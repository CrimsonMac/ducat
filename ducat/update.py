"""Finds new versions on GitHub and installs them.

Only a copy that was installed the usual way replaces itself: with install.sh on
Linux, with the setup on Windows. Any other gets a link to the download page.
A download is used only if it matches the SHA-256 that GitHub publishes for it.
"""

import hashlib
import json
import re
import shutil
from dataclasses import dataclass

from PyQt6.QtCore import QObject, QTimer, pyqtSignal

from . import REPOSITORY, __version__, system
from .data.fetch import Offline, download
from .paths import CACHE_DIR, write_file

LATEST = f"https://api.github.com/repos/{REPOSITORY}/releases/latest"
PAGE = f"https://github.com/{REPOSITORY}/releases/latest"
FIRST = 20 * 1000  # after the start, when the item data is there
EVERY = 24 * 3600 * 1000
FOLDER = CACHE_DIR / "update"


class UpdateError(Exception):
    """Has a sentence for the user."""


@dataclass
class Release:
    version: str
    notes: str = ""
    file: str = ""  # address of the file for this system
    name: str = ""
    sha256: str = ""


def numbers(version):
    """(0, 4, 1) for "v0.4.1"."""
    found = re.match(r"v?(\d+(?:\.\d+)*)", version)
    return tuple(map(int, found[1].split("."))) if found else ()


def latest():
    """The newest Release, or None when there is none yet."""
    try:
        status, body, _ = download(LATEST, {"Accept": "application/vnd.github+json"})
        if status == 404:
            return None
        data = json.loads(body)
        release = Release(data["tag_name"].removeprefix("v"), data.get("body") or "")
        for asset in data.get("assets") or ():
            if asset["name"].endswith(system.UPDATE_FILE):
                release.file, release.name = asset["browser_download_url"], asset["name"]
                release.sha256 = str(asset.get("digest") or "").removeprefix("sha256:")
        return release
    except Offline:
        raise UpdateError("GitHub could not be reached.") from None
    except (ValueError, KeyError, TypeError, AttributeError):
        raise UpdateError("GitHub gave an unexpected answer.") from None


def fetch(release):
    """Download the file of a release and return its path."""
    if not re.fullmatch(r"[0-9a-f]{64}", release.sha256):
        raise UpdateError("The release has no checksum, so it was not downloaded.")
    try:
        status, body, _ = download(release.file)
    except Offline:
        raise UpdateError("The download failed.") from None
    if status != 200 or hashlib.sha256(body).hexdigest() != release.sha256:
        raise UpdateError("The download is damaged, so it was not used.")
    path = FOLDER / re.sub(r"[^\w.-]", "_", release.name)
    write_file(path, body)
    return path


class Updater(QObject):
    changed = pyqtSignal()
    leaving = pyqtSignal()  # the new version is ready, so this one has to close

    def __init__(self, controller):
        super().__init__(controller)
        self.controller = controller
        self.release = None  # a newer one
        self.busy = ""  # what is going on
        self.problem = ""
        self.checked = False
        self.restart = False  # start again after closing
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._look)

    def start(self):
        shutil.rmtree(FOLDER, ignore_errors=True)  # left by the last update
        self.follow()

    def follow(self):
        """Look once a day, if that is wanted."""
        if self.controller.config["check_updates"]:
            self._timer.start(FIRST)
        else:
            self._timer.stop()

    def _look(self):
        self._timer.setInterval(EVERY)
        self.check()

    @property
    def can_install(self):
        return bool(self.release and self.release.file) and system.installed()

    def check(self):
        if not self.busy:
            self._run("Looking for a new version…", latest, self._found)

    def _found(self, release):
        self.checked = True
        self.release = release if release and numbers(release.version) > numbers(__version__) else None

    def install(self):
        release = self.release
        if self.busy or not self.can_install:
            return

        def ready(restart):
            self.restart = restart
            self.leaving.emit()

        self._run(f"Installing Ducat {release.version}…", lambda: system.install_update(fetch(release)), ready)

    def _run(self, what, work, then):
        def finished(result, error):
            self.busy = ""
            self.problem = str(error) if isinstance(error, UpdateError) else \
                f"The update failed: {error}" if error else ""
            if not error:
                then(result)
            self.changed.emit()

        self.busy, self.problem = what, ""
        self.changed.emit()
        self.controller.jobs.run(work, finished)

