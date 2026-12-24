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
from ducat.core import history

from . import test_memory
from .test_log import HEADER

app = QApplication.instance() or QApplication(["test"])


class ControllerTest(unittest.TestCase):
    hold = test_memory.MemoryTest.hold

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.data = Path(folder.name)
        self.log = self.data / "EE.log"
        self.log.write_text(HEADER + "\n")
        self.config = {"read_inventory": True, "log_path": str(self.log), "keep_sets": 0}
        for target, name, value in ((module, "DATA_DIR", self.data), (history, "DATA_DIR", self.data),
                                    (module, "SETTLE", 20), (module, "READ_DELAYS", (20, 40, 60))):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def make(self, pid):
        patch = mock.patch.object(module, "find_game", lambda: pid)
        patch.start()
        self.addCleanup(patch.stop)
        controller = module.Controller(self.config)
        self.addCleanup(controller.stop)
        controller.open_log()
        return controller

    def sync(self, size, second):
        with self.log.open("a") as f:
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
        self.assertEqual((self.data / "inventory.json").stat().st_mode & 0o777, 0o600)
        self.assertEqual(controller.problem, "")

    def test_nothing_is_read_without_consent(self):
        blob = test_memory.document(1000, 12)
        self.config["read_inventory"] = None
        controller = self.make(self.hold(blob))
        self.sync(len(blob), 13.5)
        self.wait(lambda: controller._sync)
        end = time.monotonic() + 0.3
        while time.monotonic() < end:
            app.processEvents()
            self.assertFalse(controller.reading or controller._retry.isActive())
        self.assertIsNone(controller.snapshot)
        controller.allow_reading(True)
        self.wait(lambda: controller.snapshot)

    def test_giving_up_says_why(self):
        controller = self.make(self.hold(b"no inventory here"))
        self.sync(500, 13.5)
        self.wait(lambda: controller.problem)
        self.assertEqual(controller.problem, module.PROBLEMS["not-found"])


if __name__ == "__main__":
    unittest.main()
