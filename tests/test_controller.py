"""From a line in the log to a saved inventory, with a stand-in for the game."""

import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication

from ducat import controller as module
from ducat.config import DEFAULTS
from ducat.core import history
from ducat.game import reader, watch

from . import test_memory
from .test_log import HEADER

MISSION = """20.000 Script [Info]: Background.lua: Cached mission name=Hepit (Void) (SolNode401)
21.000 Game [Info]: OnStateStarted, mission type=MT_CAPTURE
90.000 Script [Info]: EndOfMatch.lua: Mission Succeeded
"""

app = QApplication.instance() or QApplication(["test"])


class ControllerTest(unittest.TestCase):
    hold = test_memory.MemoryTest.hold

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.data = Path(folder.name)
        self.log = self.data / "EE.log"
        self.log.write_text(HEADER + "\n", "utf-8", newline="\n")
        self.config = {**DEFAULTS, "read_inventory": True, "log_path": str(self.log)}
        for target, name, value in ((module, "DATA_DIR", self.data), (history, "DATA_DIR", self.data),
                                    (watch, "SETTLE", 20), (reader, "DELAYS", (20, 40, 60)),
                                    (reader, "RECENT", 10 ** 10)):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def make(self, pid):
        patch = mock.patch.object(reader, "find_game", lambda: pid)
        patch.start()
        self.addCleanup(patch.stop)
        controller = module.Controller(self.config)
        self.addCleanup(controller.stop)
        controller.open_log()
        return controller

    def sync(self, size, second):
        with self.log.open("a", encoding="utf-8", newline="\n") as f:
            f.write(f"{second} Sys [Info]: OnInventoryResults, body size={size}\n")

    def wait(self, condition, seconds=3):
        end = time.monotonic() + seconds
        while not condition() and time.monotonic() < end:
            app.processEvents()
            time.sleep(0.005)
        self.assertTrue(condition())

    def test_log_line_leads_to_inventory(self):
        blob = test_memory.document(1000, 12)
        controller = self.make(self.hold(blob))
        self.assertIsNone(controller.snapshot)
        self.sync(len(blob), 13.5)
        self.wait(lambda: controller.snapshot)
        self.assertEqual(controller.snapshot["stacks"]["/Lotus/Relic"], 12)
        if os.name != "nt":
            self.assertEqual((self.data / "inventory.json").stat().st_mode & 0o777, 0o600)
        self.assertEqual(controller.reader.problem, "")

    def test_nothing_is_read_without_consent(self):
        blob = test_memory.document(1000, 12)
        self.config["read_inventory"] = None
        controller = self.make(self.hold(blob))
        self.sync(len(blob), 13.5)
        self.wait(lambda: controller._sync)
        end = time.monotonic() + 0.3
        while time.monotonic() < end:
            app.processEvents()
            self.assertFalse(controller.reader.busy or controller.reader._timer.isActive())
        self.assertIsNone(controller.snapshot)
        controller.allow_reading(True)
        self.wait(lambda: controller.snapshot)

    def test_giving_up_says_why(self):
        controller = self.make(self.hold(b"no inventory here"))
        self.sync(500, 13.5)
        self.wait(lambda: controller.reader.problem)
        self.assertEqual(controller.reader.problem, reader.PROBLEMS["not-found"])

    def test_a_game_that_cannot_be_found_is_reported(self):
        controller = self.make(None)
        self.sync(500, 13.5)
        self.wait(lambda: controller.reader.problem)
        self.assertEqual(controller.reader.problem, reader.PROBLEMS["no-game"])

    def test_a_launch_that_empties_the_log_first(self):
        controller = self.make(None)
        first = self.log.read_text("utf-8")
        grew = []
        controller.watcher.grew.connect(lambda: grew.append(1))
        self.log.write_text("", "utf-8", newline="\n")
        self.wait(lambda: grew)
        later = first.replace("11:11:39", "20:00:00")
        self.log.write_text(later, "utf-8", newline="\n")
        self.wait(lambda: len(controller.kept_logs()) == 1)
        self.assertEqual(module.read_log(controller.kept_logs()[0].path).decode(), first)
        self.wait(lambda: controller.keeper.path.exists())
        self.assertEqual(module.read_log(controller.keeper.path).decode(), later)

    def test_importing_saved_logs(self):
        controller, results = self.make(None), []
        saved = self.data / "old.log"
        saved.write_text(HEADER + "\n" + MISSION, "utf-8", newline="\n")
        for _ in range(2):
            controller.import_logs([saved], lambda *result: results.append(result))
            count = len(results)
            self.wait(lambda: len(results) > count)
        self.assertEqual(results, [(1, None), (0, None)])


if __name__ == "__main__":
    unittest.main()
