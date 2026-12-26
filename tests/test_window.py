"""Opens every page, with and without data, the way a user would."""

import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import QApplication

from ducat import controller as controller_module
from ducat.app import Tray
from ducat.config import Config
from ducat.core import history
from ducat.data.arsenal import Arsenal
from ducat.data.fetch import Offline
from ducat.data.world import Fissure, World
from ducat.game.log import Death, Mission, read_log
from ducat.ui.pages import PAGES, damage
from ducat.ui.riven import RivenDialog
from ducat.ui.settings import SettingsDialog
from ducat.ui.window import Window

from .test_advice import CATALOG, PRICES
from .test_logbook import LINES

app = QApplication.instance() or QApplication(["test"])
SNAPSHOT = {"stacks": {"volt-bp": 3, "axi": 2, "bronco-barrel": 9}, "upgrades": {"serration": {"0": 3, "10": 1}},
            "equipment": {"Suits": [["bronco", 0, []]]}, "at": 1000, "mastery_rank": 7, "platinum": 12, "credits": 5}
MOD = {"slot": "Primary", "for": "Rifle", "top": 10, "no": []}
ARSENAL = Arsenal({
    "rivens": {"Rifle": {"WeaponCritChanceMod": 0.016666}},
    "weapons": {
        "braton": {"n": "Braton Prime", "slot": "Primary", "fits": ["PRIMARY", "Rifle"], "cc": 0.12, "cd": 2,
                   "at": [["Auto", {"Slash": 32}, 1, False, 0.26]], "om": 1.2},
        "skana": {"n": "Skana", "slot": "Melee", "fits": ["Melee"], "cc": 0.05, "cd": 1.5,
                  "at": [["Normal attack", {"Slash": 120}, 1, False, 0.16], ["Heavy attack", {"Slash": 600}, 1, False, 0.16]], "om": 1}},
    "mods": {"serration": {**MOD, "n": "Serration", "fx": [["damage", 1.65, False]]},
             "heat": {**MOD, "n": "Hellfire", "top": 5, "fx": [["Heat", 0.9, False]], "no": ["+1% Critical Luck"]}}})


class WindowTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.log = self.folder / "EE.log"
        self.log.write_text("\n".join(LINES) + "\n", "utf-8", newline="\n")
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
        with self.log.open("a", encoding="utf-8", newline="\n") as f:
            f.write("12.000 Script [Info]: EndOfMatch.lua: Mission Failed\n")
        self.spin(lambda: page.lines.rowCount() == before + 1)
        page.search.setText("mission failed")
        self.spin(lambda: page.lines.rowCount() == 1)
        page.table.setCurrentIndex(page.lines.index(0, 0))
        self.assertIn("EndOfMatch.lua: Mission Failed", page.full.toPlainText())
        page.around.click()
        self.assertEqual(page.lines.rowCount(), len(page.book))
        self.assertEqual(page.table.currentIndex().row(), len(page.book) - 1)
        # A new launch empties the log, then replaces it.
        self.log.write_text("", "utf-8", newline="\n")
        self.spin(lambda: page.book is not None and not len(page.book))
        self.log.write_text("1.000 Sys [Info]: Logged in Other\n", "utf-8", newline="\n")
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

    def test_goals_page(self):
        self.give_data()
        self.window.show_page("goals")
        page = self.window.pages["goals"]
        page.picker.setCurrentIndex(page.picker.findData("volt"))
        page.picker.activated.emit(page.picker.currentIndex())
        self.assertEqual((page.table.shown(), page.shown.path, page.shown.missing), (1, "volt", ["volt-sys-bp"]))
        self.assertEqual(page.picker.findData("volt"), -1)
        self.assertEqual(Config(self.folder / "config.json")["goals"], {"volt": 0})
        page.drop.click()
        self.assertEqual((page.table.shown(), page.shown), (0, None))
        self.assertEqual(self.errors, [])

    def test_checklist(self):
        self.give_data()
        self.window.show_page("today")
        page = self.window.pages["today"].checklist
        page.refresh()
        row, task = next((r, t) for r, t in page.rows if t.key == "ayatan")
        row.setCheckState(0, Qt.CheckState.Checked)
        self.assertEqual(self.config["ticked"], {"ayatan": task.ends})
        self.assertIn("(1 of ", row.parent().text(0))
        page.refresh()
        row = next(r for r, t in page.rows if t.key == "ayatan")
        self.assertEqual(row.checkState(0), Qt.CheckState.Checked)
        row.setCheckState(0, Qt.CheckState.Unchecked)
        self.assertEqual(self.config["ticked"], {})
        page._hide("ayatan")
        self.assertNotIn("ayatan", [t.key for _, t in page.rows])
        page.unhide.click()
        self.assertIn("ayatan", [t.key for _, t in page.rows])
        page.tick()
        self.assertEqual(self.errors, [])

    def test_kept_logs_on_the_log_page(self):
        first = self.log.read_text("utf-8")
        self.log.write_text("\n".join(LINES[:-1]).replace("11:11:39", "12:22:22") + "\n", "utf-8", newline="\n")
        self.spin(lambda: len(self.controller.kept_logs()) == 1)
        self.window.show_page("log")
        page = self.window.pages["log"]
        self.spin(lambda: page.which.count() == 2 and page.book)
        page.which.setCurrentIndex(1)
        self.spin(lambda: page.book)
        self.assertEqual(page.book.lines[0].decode(), LINES[0])
        copy = self.controller.save_log_copy(self.folder / "Downloads", source=page.opened_file)
        self.assertEqual((copy.read_text("utf-8"), copy.suffixes), (first, [".log"]))
        page.which.setCurrentIndex(0)
        self.spin(lambda: page.book and page.opened_file is None)
        self.controller.set_keep_logs(False)
        lines = len(page.book)
        with self.log.open("a", encoding="utf-8", newline="\n") as f:
            f.write("12.000 Sys [Info]: not kept\n")
        self.spin(lambda: len(page.book) == lines + 1)
        self.controller.set_keep_logs(True)  # turned on in the middle of a session
        self.spin(lambda: b"not kept" in read_log(self.controller.keeper.path))
        self.assertEqual(self.errors, [])

    def test_builds_from_the_inventory(self):
        rolls = [[["WeaponCritChanceMod", 536870911]], []]
        self.give_data({**SNAPSHOT, "builds": [["braton", "A", [["serration", 4, None], ["other", 0, None],
                                                                ["/riven", 8, rolls]]]]})
        self.window.show_page("damage")
        page = self.window.pages["damage"]
        self.spin(lambda: page.arsenal)
        self.assertTrue(page.equipped.isVisible())
        page.equipped.setCurrentIndex(1)
        page.equipped.activated.emit(1)
        self.assertEqual([(m.currentText(), r.value()) for m, r in page.mods[:3]], [("Serration", 4), ("Riven", 0), ("", 0)])
        self.assertTrue(page.edits[1].isVisible() and not page.mods[1][1].isVisible())
        stat, share = page.rivens[1][0]
        self.assertEqual((stat, round(share, 2)), ("crit_chance", 2.7))
        dialog = RivenDialog(page.rivens[1])
        self.assertEqual(dialog.stats(), [[stat, share]])
        dialog.rows[1][0].setCurrentIndex(dialog.rows[1][0].findData("vs Grineer"))
        dialog.rows[1][1].setValue(1.45)
        self.assertEqual(dialog.stats()[1], ["vs Grineer", 0.45])
        page.weapon.setCurrentIndex(page.weapon.findText("Skana"))
        self.assertFalse(page.equipped.isVisible())
        page.weapon.setCurrentIndex(page.weapon.findText("Braton Prime"))
        self.assertEqual(page.rivens[1], [[stat, share]])
        self.assertEqual(self.errors, [])

    def test_notifications_open_their_page(self):
        tray = Tray(QIcon(), self.window)
        self.window.show_page("log")
        self.window.hide()
        with mock.patch.object(tray, "showMessage") as shown:
            self.controller.notifier.message.emit("Foundry", "Volt Prime is ready to claim.", "today")
        self.assertEqual(shown.call_args[0][:2], ("Foundry", "Volt Prime is ready to claim."))
        tray.messageClicked.emit()
        self.assertTrue(self.window.isVisible())
        self.assertEqual(self.window.stack.currentWidget().key, "today")

    def test_settings_window(self):
        dialog = SettingsDialog(self.controller, self.window)
        self.assertLess(dialog.height(), 760)
        with mock.patch.object(self.controller, "refresh_world") as fetch:
            self.window.hide()
            fetch.assert_not_called()
            self.assertFalse(self.controller._world_timer.isActive())
            self.controller.set_notify("baro", True)
            fetch.assert_called_once()
            self.assertEqual(self.controller._world_timer.interval(), controller_module.WORLD_HIDDEN)
            self.controller.set_notify("baro", False)
            self.assertFalse(self.controller._world_timer.isActive())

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
