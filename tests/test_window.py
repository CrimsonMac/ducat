"""Opens every page, with and without data, the way a user would."""

import gzip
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
from PyQt6.QtWidgets import QApplication, QLabel, QPushButton

from ducat import controller as controller_module
from ducat.app import Tray
from ducat.config import Config
from ducat.core import history
from ducat.data.armory import Armory
from ducat.data.arsenal import Arsenal
from ducat.data.baro import History
from ducat.data.fetch import Offline
from ducat.data.frames import Frames
from ducat.data.world import Fissure, World
from ducat.game.log import Death, Mission, Trouble, read_log
from ducat.ui import files
from ducat.ui.pages import PAGES, baro, builds, damage
from ducat.ui.riven import RivenDialog
from ducat.ui.settings import SettingsDialog
from ducat.ui.window import Window

from .test_advice import CATALOG, PRICES
from .test_logbook import LINES

app = QApplication.instance() or QApplication(["test"])
SNAPSHOT = {"stacks": {"volt-bp": 3, "axi": 2, "bronco-barrel": 9}, "upgrades": {"serration": {"0": 3, "10": 1}},
            "equipment": {"Suits": [["bronco", 0, []]]}, "at": 1000, "mastery_rank": 7, "platinum": 12, "credits": 5}
MOD = {"slot": "Primary", "for": "Rifle", "top": 10, "no": []}
VISITS = History({"days": ["2026-01-02"], "items": {"serration": {"n": "Serration", "k": "Mod", "d": 300, "v": [0]}}})
ARSENAL = Arsenal({
    "arcanes": {"deadhead": {"n": "Primary Deadhead", "slot": "Arcane", "for": "PRIMARY", "top": 5, "no": [],
                             "fx": [["damage", 3.6, True], ["headshot", 0.3, False]]}},
    "rivens": {"Rifle": {"WeaponCritChanceMod": 0.016666}},
    "weapons": {
        "braton": {"n": "Braton Prime", "slot": "Primary", "fits": ["PRIMARY", "Rifle"], "cc": 0.12, "cd": 2,
                   "at": [["Auto", {"Slash": 32}, 1, False, 0.26]], "om": 1.2, "rate": 10, "trigger": "AUTO", "mag": 50,
                   "reload": 2},
        "skana": {"n": "Skana", "slot": "Melee", "fits": ["Melee"], "cc": 0.05, "cd": 1.5,
                  "at": [["Normal attack", {"Slash": 120}, 1, False, 0.16], ["Heavy attack", {"Slash": 600}, 1, False, 0.16]], "om": 1, "rate": 1, "trigger": ""}},
    "mods": {"serration": {**MOD, "n": "Serration", "fx": [["damage", 1.65, False]]},
             "heat": {**MOD, "n": "Hellfire", "top": 5, "fx": [["Heat", 0.9, False]], "no": ["+1% Critical Luck"]},
             "ammo": {**MOD, "n": "Ammo Mutation", "exilus": 1, "fx": []}}})
FRAMES = Frames({
    "cards": {"flow": {"n": "Primed Flow", "k": "WARFRAME", "top": 10, "at": [["+185% Energy Max"]], "set": "/AugurSetMod"},
              "molt": {"n": "Molt Augmented", "k": "ARCANE", "top": 5, "at": [["On Kill:\n+1% Ability Strength"]]},
              "reach": {"n": "Augur Reach", "k": "WARFRAME", "top": 5, "at": [["+30% Ability Range"]], "set": "/AugurSetMod"}},
    "sets": {"/AugurSetMod": [6, ["40% to Shields", "80% to Shields"]]},
    "frames": {"volt": {"n": "Volt Prime", "base": [270, 455, 135, 200], "sprint": 1, "abilities": ["/shock", "/speed"]}},
    "abilities": {"/shock": ["Shock", 20], "/speed": ["Speed", 25], "/roar": ["Roar", 75]}})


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
                (damage.arsenal, "load", lambda: ARSENAL), (builds.frames, "load", lambda: FRAMES), (baro.records, "load", lambda: VISITS),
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

    @staticmethod
    def shown(widget):
        return "\n".join(l.text() for l in widget.findChildren(QLabel) if not l.isHidden())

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

    def test_rivens(self):
        kind = "/Lotus/Upgrades/Mods/Randomized/LotusRifleRandomModRare"
        rolls = [[["Crit", 5], ["Heat", 7]], [["New", 1]]]
        items = {**CATALOG.items, kind: {"n": "Rifle Riven Mod", "k": "Mod", "p": "Rifle Riven Mod (Veiled)"}, "/Gun": {"n": "Braton", "k": "Primary"}}
        stats = {kind: {"Crit": [0.02, "|val|% Critical Chance (x2 for Bows)", "crita", "cron"], "Heat": [0.01, "|val|% Heat", "igni", "pha"]}}
        tasks = {"/Kill": ["Kill |COUNT| Enemies", "Kill an Enemy"], "/Solo": [", while alone"] * 2}
        riven = {"type": kind, "weapon": "/Gun", "rank": 0, "rolls": rolls, "cycled": 2, "mastery": 9, "polarity": ""}
        raw = "/Lotus/Upgrades/Mods/Randomized/RawPistolRandomMod"
        snapshot = {**SNAPSHOT, "upgrades": {**SNAPSHOT["upgrades"], kind: {"0": 2}, raw: {"0": 3}},
                    "builds": [["/Gun", "Eidolon", [[kind, 0, rolls]]]],
                    "rivens": [riven, {"type": kind, "task": ["/Kill", "/Solo", 2, 9]}, {"type": kind, "task": ["/Kill", "", 0, 1]}]}
        self.give_data(snapshot)
        page = self.window.pages["collection"]
        with mock.patch.multiple(CATALOG, items=items, rivens=stats, riven_tasks=tasks):
            self.window.show_page("collection")
            self.assertTrue(page.details.isHidden())
            page.search.setText("braton igni")
            self.assertEqual(page.table.shown(), 1)
            page.table.setCurrentIndex(page.table.model().index(0, 0))
            self.assertEqual(page.table.model().index(0, 0).data(), "Braton Ignicron")
            app.processEvents()
            text = self.shown(page.details)
            for part in ("Critical Chance (x2 for Bows)", "Can roll", "Now, at rank 0", "2 times", "Eidolon", "Newer than"):
                self.assertIn(part, text)
            page.search.setText("")
            page.kind.setCurrentIndex(page.kind.findData("Riven"))
            table = page.riven_table
            self.assertEqual((table.shown(), page.count.text(), page.which.isEnabled()), (4, "4 Rivens", False))
            self.assertEqual([table.model().index(0, i).data() for i in (0, 2)], ["Braton Ignicron", "0"])
            veiled = {table.model().index(i, 1).data() for i in range(1, 4)}
            self.assertEqual(veiled, {"Veiled. Kill 9 Enemies, while alone (2 of 9 done)", "Veiled. Kill an Enemy",
                                      "Veiled, challenge not revealed yet"})
            for i in range(4):
                table.setCurrentIndex(table.model().index(i, 0))
            page.search.setText("critical heat")  # as on the card, not only as in the table
            self.assertEqual(table.shown(), 1)
            page.kind.setCurrentIndex(0)
            self.controller.snapshot = SNAPSHOT  # read by an older version
            self.controller._rebuild()
            page.kind.setCurrentIndex(page.kind.findData("Riven"))
            self.assertIn("again", page.count.text())
        self.assertEqual(self.errors, [])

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
        self.spin(lambda: page.rows[0].body)
        self.assertEqual(page.headline.text(), "Does not kill a level 100 Heavy Gunner within 2 minutes.")
        page.level.setValue(20)
        self.spin(lambda: page.rows[0].body)
        self.assertRegex(page.headline.text(), r"Kills a level 20 Heavy Gunner in [\d.]+ s on weak points, in [\d.]+ s on the body.")
        plain = page.table.item(0, 4).text()
        page.mods[0][0].setCurrentIndex(page.mods[0][0].findText("Serration"))
        self.assertNotEqual(page.table.item(0, 4).text(), plain)
        full = page.table.item(0, 4).text()
        page.mods[0][1].setValue(0)
        self.assertNotEqual(page.table.item(0, 4).text(), full)
        page.weapon.setCurrentIndex(page.weapon.findText("Skana"))
        self.assertIsNone(page.mods[0][0].currentData())
        page.weapon.setCurrentIndex(page.weapon.findText("Braton Prime"))
        self.assertEqual((page.mods[0][0].currentText(), page.mods[0][1].value()), ("Serration", 0))
        # Clearing the text takes the mod out again.
        page.mods[0][0].setEditText("")
        page.mods[0][0].lineEdit().editingFinished.emit()
        self.assertEqual(page.table.item(0, 4).text(), plain)
        self.window.show_page("today")
        self.assertIn("braton", Config(self.folder / "config.json")["builds"])
        self.assertEqual(self.errors, [])

    def test_baro_page(self):
        self.give_data()
        now = time.time()
        self.controller.world.baro = (now - 60, now + 7200, "SolNode401")
        self.controller.world.wares = [("serration", 300, 5), ("/Lotus/OddSkin", 100, 5)]
        self.window.show_page("baro")
        page = self.window.pages["baro"]
        self.spin(lambda: page.history)
        self.assertIn("is at Hepit, Void for another", page.where.text())
        self.assertEqual((page.table.shown(), page.which.count()), (2, 3))
        self.assertEqual(page.table.model().sortColumn(), page.table.model().columnCount() - 1)  # best first
        page.table.setCurrentIndex(page.table.model().index(0, 0))
        page.which.setCurrentIndex(1)
        self.assertEqual(page.table.shown(), 1)
        page.table.setCurrentIndex(page.table.model().index(0, 0))
        self.assertIn("2 Jan 2026", [w.text() for w in page.details.findChildren(QLabel)])
        page.which.setCurrentIndex(0)
        # When he is away, the page shows what he brought before.
        self.controller.world.baro, self.controller.world.wares = (now + 86400, now + 90000, "SolNode401"), []
        page.refresh()
        self.assertIn("comes to Hepit, Void on", page.where.text())
        self.assertEqual((page.which.currentData(), page.table.shown()), ("ever", 1))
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

    def test_opening_the_folder_of_a_log(self):
        self.window.show_page("log")
        page = self.window.pages["log"]
        button = next(b for b in page.findChildren(QPushButton) if b.text() == "Open folder")
        saved = self.controller.keeper.arbitrations / "EE-2026-12-30_03-15-46_Arbitration_Mot.log.gz"
        with mock.patch.object(files, "show_in_folder") as show, mock.patch.object(files.QMessageBox, "warning") as warn:
            button.click()
            show.assert_called_with(self.log)
            # The game was moved while Ducat runs, and its log is looked for again.
            moved = self.folder / "elsewhere" / "EE.log"
            moved.parent.mkdir()
            self.log.rename(moved)
            self.config["log_path"] = str(moved)
            button.click()
            show.assert_called_with(moved)
            saved.parent.mkdir(parents=True)
            saved.write_bytes(gzip.compress(moved.read_bytes()))
            self.controller.keeper.changed.emit()
            page.which.setCurrentIndex(page.which.findText(", Mot", Qt.MatchFlag.MatchEndsWith))
            self.spin(lambda: page.book)
            button.click()
            show.assert_called_with(saved)
            warn.assert_not_called()
            saved.unlink()
            button.click()
            warn.assert_called_once()
        self.assertEqual(self.errors, [])

    def test_builds_from_the_inventory(self):
        rolls = [[["WeaponCritChanceMod", 536870911]], []]
        self.give_data({**SNAPSHOT, "builds": [["braton", "A", [
            ["serration", 4, None], ["/Lotus/New/OddThing", 3, None], ["/riven", 8, rolls], ["ammo", 5, None],
            ["deadhead", 5, None]]]]})
        self.window.show_page("damage")
        page = self.window.pages["damage"]
        self.spin(lambda: page.arsenal)
        # The build on the weapon is there from the start, with all of its mods.
        self.assertEqual([(m.currentText(), r.value()) for m, r in page.mods if m.currentText()], [
            ("Serration", 4), ("Odd Thing", 3), ("Riven", 0), ("Ammo Mutation", 5), ("Primary Deadhead", 5)])
        self.assertEqual((page.mods[8][0].currentData(), page.mods[9][0].currentData()), ("ammo", "deadhead"))
        texts = [w.text() for w in page.details.findChildren(QLabel)]
        self.assertIn("Odd Thing: not known to Ducat", texts)
        self.assertIn("Ammo Mutation", texts)
        self.assertTrue(page.edits[2].isVisible() and not page.mods[2][1].isVisible())
        stat, share = page.rivens[2][0]
        self.assertEqual((stat, round(share, 2)), ("crit_chance", 2.7))
        dialog = RivenDialog(page.rivens[2])
        self.assertEqual(dialog.stats(), [[stat, share]])
        dialog.rows[1][0].setCurrentIndex(dialog.rows[1][0].findData("vs Grineer"))
        dialog.rows[1][1].setValue(1.45)
        self.assertEqual(dialog.stats()[1], ["vs Grineer", 0.45])
        page.weapon.setCurrentIndex(page.weapon.findText("Skana"))
        self.assertFalse(page.equipped.isVisible())
        page.weapon.setCurrentIndex(page.weapon.findText("Braton Prime"))
        self.assertEqual(page.rivens[2], [[stat, share]])
        self.assertEqual(self.errors, [])

    def test_evolutions_and_stances(self):
        perk = {"n": "Killing Blow", "text": "More damage", "fx": [["base_damage", 50, False, "both"]]}
        form = {"attacks": [{"name": "Incarnon Form", "damage": {"Heat": 90}, "crit": 0.2, "crit_damage": 2, "status": 0.1,
                             "rate": 5, "trigger": "Auto"}], "charges": 50}
        normal = [{"name": "Normal Attack", "damage": {"Slash": 32}, "crit": 0.1, "crit_damage": 2, "rate": 10}]
        first = {"n": "Incarnon Form", "text": "", "fx": []}
        known = Armory({"incarnon": {"bratonprime": {"normal": normal, "form": form, "tiers": [[first], [perk, perk], [perk], [perk]]},
                                     "skana": {"form": {}, "tiers": [[first], [perk]]}}})
        with mock.patch.multiple(ARSENAL, armory=known, stances={"/s": ["Crimson Dervish", "Swords"]}):
            self.give_data({**SNAPSHOT, "builds": [["skana", "A", [["/s", 3, None], ["/Lotus/MeleeTrees/S", 3, None]]]],
                            "evolutions": {"braton": ["010", True]}})
            self.window.show_page("damage")
            page = self.window.pages["damage"]
            self.spin(lambda: page.arsenal)
            page.weapon.setCurrentIndex(page.weapon.findText("Braton Prime"))
            self.assertEqual([box.currentIndex() for box in page.perks], [1, 2, 1, 0, -1])  # as chosen in the game
            self.assertEqual([page.table.item(i, 0).text() for i in range(2)], ["Normal fire", "Incarnon form"])
            before = page.table.item(1, 4).text()
            page.table.setCurrentCell(1, 0)
            self.assertEqual(page.attack, 1)
            page.perks[3].setCurrentIndex(1)
            self.assertNotEqual(page.table.item(1, 4).text(), before)
            self.assertEqual(page.steps.topLevelItem(0).child(1).text(0), "Killing Blow: +50 base damage")
            page.weapon.setCurrentIndex(page.weapon.findText("Skana"))
            self.assertFalse(page.stance.isHidden() or page.transformed.isHidden())
            self.assertIn("Heavy attack", [page.table.item(i, 0).text() for i in range(page.table.rowCount())])
            page.weapon.setCurrentIndex(page.weapon.findText("Braton Prime"))
            self.assertEqual((page.perks[3].currentIndex(), page.attack), (1, 1))
            for i in range(page.tabs.count()):
                page.tabs.setCurrentIndex(i)
                app.processEvents()
        self.assertEqual(self.errors, [])

    def test_builds(self):
        self.give_data(SNAPSHOT)  # from before Ducat stored them
        self.window.show_page("builds")
        page = self.window.pages["builds"]
        self.spin(lambda: page.data)
        self.assertIn("next time", page.message.text())
        shard = "/Lotus/Upgrades/Invigorations/ArchonCrystalUpgrades/ArchonCrystalUpgradeWarframeAbilityStrengthMythic"
        volt = {"in": "Suits", "item": "volt", "xp": 900000, "forma": 2, "shards": [shard, shard], "ability": ["/roar", 1],
                "boosts": ["/x"], "until": time.time() + 999}
        self.give_data({**SNAPSHOT, "builds": [["braton", "A", [["serration", 10, None], ["reach", 5, None]]]], "outfits": [
            {**volt, "name": "A", "mods": [["flow", 4, None], ["reach", 5, None], ["molt", 5, None]]},
            {**volt, "name": "Fast", "mods": [["/Lotus/NewMod", 0, None]], "xp": 1000},
            {"in": "Suits", "item": "/Lotus/BrandNew", "name": "A", "mods": [["flow", 10, None]]},
            {"in": "MoaPets", "item": "/Lotus/Hound", "name": "A", "mods": [["flow", 10, None]], "parts": ["/Lotus/HecHound"]}]})
        self.assertFalse(page.message.isVisible())
        rows = lambda: [page.table.row_at(page.table.filter.index(i, 0)) for i in range(page.table.shown())]
        self.assertEqual([(r.name, r.label) for r in rows()], [("Brand New", "Build A"), ("Volt Prime", "Build A"), ("Volt Prime", "Fast")])

        def text():
            app.processEvents()
            return self.shown(page.details)

        page.table.setCurrentIndex(page.table.filter.index(1, 0))
        for part in ("130%", "Primed Flow +185%", "2 × Tauforged Crimson", "Roar", "in place of Speed", "rank 4 of 10", "80% to Shields",
                     "Molt Augmented.", "Helminth Invigoration", "2 Forma"):
            self.assertIn(part, text())
        page.table.setCurrentIndex(page.table.filter.index(2, 0))
        self.assertIn("Stats at rank 30", text())
        page.table.setCurrentIndex(page.table.filter.index(0, 0))
        self.assertIn("no data about this Warframe", text())
        page.kind.setCurrentIndex(page.kind.count() - 1)
        self.assertEqual(len(rows()), 5)
        page.search.setText("augur")  # finds builds by their mods
        self.assertEqual({r.name for r in rows()}, {"Volt Prime", "braton"})
        for i in range(page.kind.count()):
            page.kind.setCurrentIndex(i)
            app.processEvents()
        self.assertEqual(self.errors, [])

    def test_a_mission_in_detail(self):
        self.give_data()
        c, now = self.controller, int(time.time())
        c.history.add([
            Mission("SURVIVAL (Fornax) - Air Time", "TauNode9", "", "MT_SURVIVAL", True, now - 5000, now - 4000, "done", [],
                    [Death(now - 4100, 500, "Lancer", 30)], "*", 3, mates=["Friend", "Other"], mates_down=2, enemies=1234,
                    stages=[[0, "MT_SURVIVAL", "FC_GRINEER", 170, 175]], hunters=[[60, 75], [300, 0]], credits=7900, frame="volt"),
            Mission("SURVIVAL (Fornax) - Air Time", "TauNode9", "", "MT_SURVIVAL", True, now - 9000, now - 8400, "done")])
        c.history.record([Trouble(now - 4500, "migration", "*", "TauNode9", "")])
        c.history.set_gains(now - 8000, now - 3000, {}, {"affinity": [["volt", [], 5000]], "credits": 60000, "endo": 0})
        self.window.show_page("missions")
        page = self.window.pages["missions"]
        page.search.setText("other air")
        self.assertEqual(page.table.shown(), 1)
        self.assertEqual(page.table.filter.index(0, 3).data(), "170–175")
        page.table.setCurrentIndex(page.table.filter.index(0, 0))
        self.spin(lambda: "16:40" in self.shown(page.details))
        text = self.shown(page.details)
        for part in ("16:40", "Completed 2 times, 13:20 on average", "Grineer, level 170–175", "1,234", "Killed in 15 seconds",
                     "Not killed", "7,900", "Moved to another host", "after 8:20", "Friend, Other", "2 times", "After 15:00",
                     "Affinity earned", "5,000", "+60,000"):
            self.assertIn(part, text)
        self.assertNotIn("at best", text)
        self.assertEqual(page.table.filter.index(0, 6).data(), "–")
        c.history.set_score(now - 5000, "TauNode9", {"you": 1, "kinds": [["Lancer", 300], *([f"Kind {i}", 1] for i in range(12))], "players": [
            {"name": "Friend", "gear": [["BRATON PRIME", 30]], "kills": 1460, "dealt": .65, "taken": .2, "headshots": 1},
            {"name": "Me", "gear": [["SKANA", 30]], "kills": 91, "dealt": .1, "taken": .8, "accuracy": .5, "deaths": 1}]})
        c.missions_changed.emit()
        self.spin(lambda: "1,460" in self.shown(page.details))
        text = self.shown(page.details)
        for part in ("1,460 kills", "Braton Prime", "65% of the damage dealt, 20% taken", "1 headshot", "You", "91 kills",
                     "50% accuracy, 1 death", "Also in the squad", "What you killed", "300", "and 3 other kinds"):
            self.assertIn(part, text)
        self.assertEqual(page.table.filter.index(0, 6).data(), "91")
        page.search.setText("skana")
        self.assertEqual(page.table.shown(), 1)
        self.assertEqual(self.errors, [])

    def test_evolutions_follow_the_game(self):
        perk = {"n": "Killing Blow", "text": "More damage", "fx": [["base_damage", 50, False, "both"]]}
        known = Armory({"incarnon": {"bratonprime": {"form": {}, "tiers": [[perk], [perk] * 2, [perk] * 3, [perk] * 3]}}})
        now = lambda: [box.currentIndex() for box in page.perks][:4]
        with mock.patch.multiple(ARSENAL, armory=known):
            self.config["builds"] = {"last": "braton", "braton": {"perks": [1, 1, 1, 1, -1]}}  # as stored by 0.6
            self.give_data({**SNAPSHOT, "evolutions": {"braton": ["0121", True]}})
            self.window.show_page("damage")
            page = self.window.pages["damage"]
            self.spin(lambda: page.arsenal)
            self.assertEqual(now(), [1, 2, 3, 2])
            self.window.show_page("today")
            self.assertEqual(self.config["builds"]["braton"]["perks"], [])  # nothing was picked by hand
            self.window.show_page("damage")
            page.perks[3].setCurrentIndex(3)
            self.give_data({**SNAPSHOT, "evolutions": {"braton": ["0121", True]}})
            self.assertEqual(now(), [1, 2, 3, 3])  # picked by hand, and nothing new in the game
            self.give_data({**SNAPSHOT, "evolutions": {"braton": ["0120", True]}})
            self.assertEqual(now(), [1, 2, 3, 1])
            page.weapon.setCurrentIndex(page.weapon.findText("Skana"))
            page.weapon.setCurrentIndex(page.weapon.findText("Braton Prime"))
            self.assertEqual(now(), [1, 2, 3, 1])
        self.assertEqual(self.errors, [])

    def test_weapons_with_mods_only(self):
        self.give_data({**SNAPSHOT, "builds": [["skana", "A", [["/Lotus/MeleeTrees/Stance", 3, None]]]]})
        self.config["builds"] = {"last": "braton"}
        self.window.show_page("damage")
        page = self.window.pages["damage"]
        self.spin(lambda: page.arsenal)
        self.assertEqual((page.weapon.count(), page.weapon.currentText()), (2, "Braton Prime"))
        page.modded.setChecked(True)
        self.assertEqual((page.weapon.count(), page.weapon.currentText(), page.weapon_path), (1, "Skana", "skana"))
        self.assertTrue(Config(self.folder / "config.json")["modded_weapons"])
        page.modded.setChecked(False)
        self.assertEqual((page.weapon.count(), page.weapon.currentText()), (2, "Skana"))
        self.controller.snapshot = None  # without an inventory there is nothing to go by
        page.modded.setChecked(True)
        page.refresh()
        self.assertEqual((page.weapon.count(), page.modded.isVisible()), (2, False))
        self.assertEqual(self.errors, [])

    def test_builds_remembered_by_older_versions(self):
        self.give_data({**SNAPSHOT, "builds": [["braton", "A", [["serration", 10, None], ["deadhead", 5, None]]]]})
        self.config["builds"] = {"last": "braton", "braton": {"mods": [["serration", 10], *[[None, 0]] * 7]}}
        self.window.show_page("damage")
        page = self.window.pages["damage"]
        self.spin(lambda: page.arsenal)
        self.assertEqual(page.mods[9][0].currentText(), "Primary Deadhead")
        page.mods[9][0].setCurrentIndex(-1)  # taken out on purpose, so it stays out
        page.weapon.setCurrentIndex(page.weapon.findText("Skana"))
        page.weapon.setCurrentIndex(page.weapon.findText("Braton Prime"))
        self.assertIsNone(page.mods[9][0].currentData())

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
