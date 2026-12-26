import hashlib
import io
import json
import os
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QObject
from PyQt6.QtWidgets import QApplication

from ducat import system, update
from ducat.data.fetch import Offline
from ducat.ui.update import UpdateDialog

app = QApplication.instance() or QApplication(["test"])
ROOT = Path(__file__).parents[1]
FILE = b"the new version"


def answer(tag="v9.1.0", data=FILE, digest=None):
    asset = {"name": "ducat-9.1.0" + system.UPDATE_FILE, "browser_download_url": "https://x/file",
             "digest": "sha256:" + (digest or hashlib.sha256(data).hexdigest())}
    return {"tag_name": tag, "body": "- **More** things", "assets": [{"name": "other.txt"}, asset]}


class Stand(QObject):
    """As much of the controller as the updater uses. Jobs run at once."""

    def __init__(self):
        super().__init__()
        self.config, self.jobs = {"check_updates": True}, self

    def run(self, work, then):
        try:
            result, error = work(), None
        except Exception as caught:
            result, error = None, caught
        then(result, error)


class UpdateTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.latest, self.file = answer(), FILE
        for name, value in (("FOLDER", self.folder / "update"), ("download", self.download)):
            patch = mock.patch.object(update, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.updater = update.Updater(Stand())
        self.addCleanup(self.updater._timer.stop)

    def download(self, address, headers=None):
        if self.latest is None:
            raise Offline("no network")
        if address == update.LATEST:
            return 200, json.dumps(self.latest).encode(), {}
        return 200, self.file, {}

    def test_versions(self):
        self.assertGreater(update.numbers("v0.10.0"), update.numbers("0.9.3"))
        self.assertEqual((update.numbers("0.4"), update.numbers("soon")), ((0, 4), ()))
        for tag, newer in (("v99.0", True), ("v0.0.1", False), ("nightly", False), (f"v{update.__version__}", False)):
            self.latest = answer(tag)
            self.updater.check()
            self.assertEqual(bool(self.updater.release), newer, tag)

    def test_only_what_matches_its_checksum_is_used(self):
        self.updater.check()
        path = update.fetch(self.updater.release)
        self.assertEqual((path.read_bytes(), path.parent), (FILE, self.folder / "update"))
        self.file = b"something else"
        with mock.patch.object(system, "installed", lambda: True), \
                mock.patch.object(system, "install_update") as install:
            self.updater.install()
            self.assertIn("damaged", self.updater.problem)
            self.latest = answer(digest="missing")
            self.updater.check()
            self.updater.install()
            self.assertIn("no checksum", self.updater.problem)
            install.assert_not_called()

    def test_installing(self):
        left = []
        self.updater.leaving.connect(lambda: left.append(1))
        self.updater.check()
        self.updater.install()  # not installed the usual way: runs from source
        self.assertEqual(left, [])
        with mock.patch.object(system, "installed", lambda: True), \
                mock.patch.object(system, "install_update", return_value=True) as install:
            self.updater.install()
        self.assertEqual(install.call_args[0][0].read_bytes(), FILE)
        self.assertEqual((left, self.updater.restart, self.updater.busy), ([1], True, ""))

    def test_dialog(self):
        dialog = UpdateDialog(self.updater)
        self.assertIn("9.1.0", dialog.title.text())
        self.assertIn("More things", dialog.notes.toPlainText())
        self.assertTrue(dialog.update_button.isHidden() and not dialog.page_button.isHidden())
        with mock.patch.object(system, "installed", lambda: True):
            self.updater.changed.emit()
            self.assertTrue(not dialog.update_button.isHidden() and dialog.page_button.isHidden())
        self.latest = None
        self.updater.check()
        self.assertIn("could not be reached", dialog.text.text())
        self.latest = answer("v0.0.1")
        self.updater.check()
        self.assertIn("up to date", dialog.title.text())

    def test_looking_can_be_turned_off(self):
        self.updater.start()
        self.assertEqual(self.updater._timer.interval(), update.FIRST)
        self.updater._look()
        self.assertEqual(self.updater._timer.interval(), update.EVERY)
        self.updater.controller.config["check_updates"] = False
        self.updater.follow()
        self.assertFalse(self.updater._timer.isActive())

    @unittest.skipIf(sys.platform == "win32", "Linux only")
    def test_a_release_archive(self):
        archive = self.folder / "ducat.tar.gz"
        with tarfile.open(archive, "w:gz") as files:
            for name in ("ducat", "bin", "packaging", "install.sh"):
                files.add(ROOT / name, f"ducat-9.1.0/{name}", filter=lambda entry: None if "__pycache__" in entry.name else entry)
        home = {"HOME": str(self.folder / "home"), "XDG_DATA_HOME": str(self.folder / "data")}
        with mock.patch.dict(os.environ, home):
            self.assertTrue(system.install_update(archive))
            self.assertFalse(system.installed())
            program = self.folder / "home/.local/lib/ducat/bin/ducat"
            code = f"import sys; sys.path.insert(0, {str(program.parents[1])!r}); from ducat import system; print(system.installed())"
            self.assertEqual(subprocess.run([sys.executable, "-c", code], capture_output=True, text=True).stdout, "True\n")

    @unittest.skipIf(sys.platform == "win32", "Linux only")
    def test_an_archive_that_reaches_outside(self):
        archive = self.folder / "bad.tar.gz"
        for name, kind in (("../evil", tarfile.REGTYPE), ("/evil", tarfile.REGTYPE), ("x/link", tarfile.SYMTYPE)):
            with tarfile.open(archive, "w:gz") as files:
                entry = tarfile.TarInfo(name)
                entry.type, entry.linkname = kind, "/etc"
                files.addfile(entry, io.BytesIO())
            with self.assertRaisesRegex(OSError, "unexpected entry"):
                system.install_update(archive)


if __name__ == "__main__":
    unittest.main()
