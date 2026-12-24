"""Opens every page, with and without data, the way a user would."""

import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication

from ducat import controller as controller_module
from ducat.config import Config
from ducat.core import history
from ducat.data.arsenal import Arsenal
from ducat.data.fetch import Offline
from ducat.data.world import Fissure, World
from ducat.game.log import Death, Mission
from ducat.ui.pages import PAGES, damage
from ducat.ui.window import Window

from .test_advice import CATALOG, PRICES
from .test_logbook import LINES

app = QApplication.instance() or QApplication(["test"])
SNAPSHOT = {"stacks": {"volt-bp": 3, "axi": 2, "bronco-barrel": 9}, "upgrades": {"serration": {"0": 3, "10": 1}},
            "equipment": {"Suits": [["bronco", 0, []]]}, "at": 1000, "mastery_rank": 7, "platinum": 12, "credits": 5}
MOD = {"slot": "Primary", "for": "Rifle", "top": 10, "no": []}
ARSENAL = Arsenal({
    "weapons": {
        "braton": {"n": "Braton Prime", "slot": "Primary", "fits": ["PRIMARY", "Rifle"], "cc": 0.12, "cd": 2,
                   "at": [["Auto", {"Slash": 32}, 1, False]]},
        "skana": {"n": "Skana", "slot": "Melee", "fits": ["Melee"], "cc": 0.05, "cd": 1.5,
                  "at": [["Normal attack", {"Slash": 120}, 1, False], ["Heavy attack", {"Slash": 600}, 1, False]]}},
    "mods": {"serration": {**MOD, "n": "Serration", "fx": [["damage", 1.65, False]]},
             "heat": {**MOD, "n": "Hellfire", "top": 5, "fx": [["Heat", 0.9, False]], "no": ["+1% Critical Luck"]}}})


class WindowTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.log = self.folder / "EE.log"
        self.log.write_text("\n".join(LINES) + "\n")
        self.errors = []
        for target, name, value in (
                (controller_module, "DATA_DIR", self.folder), (history, "DATA_DIR", self.folder),
                (controller_module.world, "load", self.offline), (controller_module.catalog, "load", self.offline),
                (damage.arsenal, "load", lambda: ARSENAL),
                (sys, "excepthook", lambda *error: self.errors.append(error))):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.config = Config(self.folder / "config.json")
        self.config["log_path"] = str(self.log)
        self.controller = controller_module.Controller(self.config)
        self.addCleanup(self.controller.stop)
        self.window = Window(self.controller)
        self.addCleanup(self.window.hide)
        with mock.patch("sys.stderr"):
            self.window.show()
            self.controller.start()
            self.spin(lambda: self.controller.offline and self.controller.world_failed)

    @staticmethod
    def offline(*_):
        raise Offline("no network")

    def spin(self, condition, seconds=5):
        end = time.monotonic() + seconds
        while not condition() and time.monotonic() < end:
            app.processEvents()
            time.sleep(0.002)
        self.assertTrue(condition())

    def give_data(self, snapshot=SNAPSHOT):
        c, now = self.controller, time.time()
        c.catalog, c.prices, c.offline, c.snapshot = CATALOG, PRICES, "", snapshot
        c.world = World([Fissure("SolNode401", "MT_CAPTURE", "VoidT4", 0, now + 3600, False, False)], None)
        c.history.add([Mission("SURVIVAL (Fornax)", "SolNode9", "VoidT4", "MT_SURVIVAL", False, now - 900, now - 60,
                               "done", ["volt-bp"], [Death(now - 100, 500, "Lancer", 30)])])
        c._rebuild()

    def visit(self):
        for key, page in self.window.pages.items():
            self.window.show_page(key)
            self.spin(lambda: not getattr(page, "loading", False))
            table = getattr(page, "table", None)
            if table and table.model().rowCount():
                table.setCurrentIndex(table.model().index(0, 0))
            app.processEvents()
        self.window._tick()
        self.assertEqual(self.errors, [])

    def test_every_page_without_any_data(self):
        self.visit()

    def test_every_page_without_inventory(self):
        self.give_data(None)
        self.visit()

    def test_every_page_with_everything(self):
        self.give_data()
        self.visit()
        self.assertEqual(self.window.pages["relics"].table.shown(), 1)
        self.assertEqual(self.window.pages["missions"].table.shown(), 1)
        self.assertIn("MR 7", self.window.account.text())

    def test_offline_start_tries_again_soon(self):
        self.assertEqual(self.controller._data_timer.interval(), controller_module.RETRY)
        self.assertTrue(self.controller._data_timer.isActive())
        self.assertTrue(self.controller.status()[1])

    def test_pages_are_registered_properly(self):
        for make in PAGES:
            self.assertTrue(make.key and make.title)
            for name in make.watches:
                self.assertTrue(hasattr(self.controller, name + "_changed"))

    def test_log_page_follows_the_game(self):
        page = self.window.pages["log"]
        self.window.show_page("log")
        self.spin(lambda: page.book)
        before = page.lines.rowCount()
        with self.log.open("a") as f:
            f.write("12.000 Script [Info]: EndOfMatch.lua: Mission Failed\n")
        self.spin(lambda: page.lines.rowCount() == before + 1)
        page.search.setText("mission failed")
        self.spin(lambda: page.lines.rowCount() == 1)
        page.table.setCurrentIndex(page.lines.index(0, 0))
        self.assertIn("EndOfMatch.lua: Mission Failed", page.full.toPlainText())
        page.around.click()
        self.assertEqual(page.lines.rowCount(), len(page.book))
        self.assertEqual(page.table.currentIndex().row(), len(page.book) - 1)
        # A new launch replaces the log.
        self.log.write_text("1.000 Sys [Info]: Logged in Other\n")
        self.spin(lambda: page.book and len(page.book) == 1)
        self.assertEqual(self.errors, [])

    def test_damage_page_remembers_builds(self):
        page = self.window.pages["damage"]
        self.window.show_page("damage")
        self.spin(lambda: page.arsenal)
        plain = page.table.item(0, 2).text()
        page.mods[0][0].setCurrentIndex(page.mods[0][0].findText("Serration"))
        self.assertNotEqual(page.table.item(0, 2).text(), plain)
        full = page.table.item(0, 2).text()
        page.mods[0][1].setValue(0)
        self.assertNotEqual(page.table.item(0, 2).text(), full)
        page.weapon.setCurrentIndex(page.weapon.findText("Skana"))
        self.assertIsNone(page.mods[0][0].currentData())
        page.weapon.setCurrentIndex(page.weapon.findText("Braton Prime"))
        self.assertEqual((page.mods[0][0].currentText(), page.mods[0][1].value()), ("Serration", 0))
        # Clearing the text takes the mod out again.
        page.mods[0][0].setEditText("")
        page.mods[0][0].lineEdit().editingFinished.emit()
        self.assertEqual(page.table.item(0, 2).text(), plain)
        self.window.show_page("today")
        self.assertIn("braton", Config(self.folder / "config.json")["builds"])
        self.assertEqual(self.errors, [])

    def test_saving_a_copy_never_overwrites(self):
        target = self.folder / "Downloads"
        first = self.controller.save_log_copy(target, 1_760_000_000)
        second = self.controller.save_log_copy(target, 1_760_000_000)
        self.assertRegex(first.name, r"^EE-\d{4}-\d\d-\d\d_\d\d-\d\d-\d\d\.log$")
        self.assertNotEqual(first, second)
        self.assertEqual(second.read_bytes(), self.log.read_bytes())

    def test_window_is_remembered(self):
        self.window.show_page("missions")
        self.window.hide()
        self.assertEqual(Config(self.folder / "config.json")["window"]["page"], "missions")


if __name__ == "__main__":
    unittest.main()
