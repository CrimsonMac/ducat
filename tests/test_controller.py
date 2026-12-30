"""From a line in the log to a saved inventory, with a stand-in for the game."""

import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QProcess
from PyQt6.QtWidgets import QApplication

from ducat import controller as module
from ducat.config import DEFAULTS
from ducat.core import history
from ducat.game import reader, watch
from ducat.game.log import GameStarted, Mission, ScoreScreen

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

    def test_closing_while_a_reader_runs(self):
        controller = self.make(self.hold(test_memory.document(1000, 12)))
        self.sync(500, 13.5)
        self.wait(lambda: controller.reader.busy)
        process, = controller.reader.findChildren(QProcess)
        self.assertNotEqual(process.state(), QProcess.ProcessState.NotRunning)
        controller.stop()
        self.assertEqual(process.state(), QProcess.ProcessState.NotRunning)
        self.assertIsNone(controller.snapshot)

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

    def screen(self, kills, *names):
        return {"players": [{"name": name, "gear": [], "kills": kills} for name in names], "kinds": []}

    def test_the_score_screen(self):
        results = [{"error": "not-found"}, {"screens": [self.screen(9, "Me", "Stranger")], "name": 5},
                   {"screens": [self.screen(3, "Tester", "Friend"), self.screen(4, "Tester", "Friend")], "name": 7}]
        asked = []

        def run(parent, what, then):
            asked.append(what)
            then(results.pop(0) if results else {"error": "not-found"})

        with mock.patch.multiple(reader, run=run, SCORE_DELAYS=(5, 10, 15, 20)):
            controller = self.make(123)
            earlier = Mission("Hepit (Void)", "SolNode401", started=5, ended=9, result="done", mates=["Friend"])
            controller.history.add([earlier])
            controller.history.set_score(5, "SolNode401", {**self.screen(3, "Tester", "Friend"), "you": 0})
            with self.log.open("a", encoding="utf-8", newline="\n") as f:
                f.write("12.000 Sys [Info]: Logged in Tester\n" + MISSION.replace("90.000", "80.000 Net [Info]: AddSquadMember: "
                        "Friend, mm=0123, squadCount=2\n90.000") + "91.000 Script [Info]: EndOfMatch.lua: DbUpdateComplete\n")
            self.wait(lambda: controller._score)  # the mission is not over yet
            self.assertEqual([what[-1] for what in asked], [0, 0, 5])
            with self.log.open("a", encoding="utf-8", newline="\n") as f:
                f.write("95.000 Game [Info]: return to ship: initial sync\n")
            self.wait(lambda: not controller._score)
            score = controller.history.recent(1)[0]["score"]
            self.assertEqual((score["you"], [p["kills"] for p in score["players"]]), (0, [4, 4]))
            # Opened again from the menu
            results.append({"screens": [self.screen(5, "Tester")], "name": 7})
            with self.log.open("a", encoding="utf-8", newline="\n") as f:
                f.write("99.000 Script [Info]: EndOfMatch.lua: Initialize\n")
            self.wait(lambda: controller.history.recent(1)[0]["score"]["players"][0]["kills"] == 5)

    def test_the_score_screen_is_left_alone_without_consent(self):
        for key in ("read_inventory", "read_scores"):
            self.config.update({"read_inventory": True, "read_scores": True, key: False})
            with mock.patch.multiple(reader, run=self.fail, SCORE_DELAYS=(1,)):
                controller = self.make(123)
                controller._on_events([ScoreScreen(time.time(), ["Tester"])])
                self.assertFalse(controller.scores._timer.isActive())

    def test_the_log_is_saved_after_an_arbitration(self):
        def write(text):
            with self.log.open("a", encoding="utf-8", newline="\n") as f:
                f.write(text)

        controller = self.make(None)
        write(MISSION.replace("Hepit (Void)", "Mot (Void) - Arbitration"))
        write("91.000 Script [Info]: EndOfMatch.lua: DbUpdateComplete\n")
        self.wait(controller.arbitration_logs)
        saved, = controller.arbitration_logs()
        self.assertEqual((saved.place, saved.path.parent), ("Mot", self.data / "logs" / "arbitrations"))
        self.assertRegex(saved.path.name, r"^EE-2026-12-2\d_\d\d-\d\d-\d\d_Arbitration_Mot\.log\.gz$")
        whole = self.log.read_bytes()
        self.assertEqual(module.read_log(saved.path), whole)
        if os.name != "nt":
            self.assertEqual(saved.path.stat().st_mode & 0o777, 0o600)
        # Once is enough, also when Ducat reads the log again. Other missions are left out.
        write("95.000 Game [Info]: return to ship: initial sync\n")
        write(MISSION.replace("20.", "120.").replace("21.", "121.").replace("90.", "190.")
              + "195.000 Game [Info]: return to ship: initial sync\n")
        self.wait(lambda: len(controller.history.recent()) == 2)
        controller.open_log()
        self.wait(lambda: not controller.jobs._running)
        self.assertEqual([k.path for k in controller.arbitration_logs()], [saved.path])
        self.assertEqual(module.read_log(saved.path), whole)
        self.assertEqual(len(list(saved.path.parent.iterdir())), 1)
        # One that was left has no score screen.
        write(MISSION.replace("Hepit (Void)", "Cinxia (Ceres) - Arbitration").replace("20.", "220.").replace("21.", "221.")
              .partition("90.")[0] + "250.000 Game [Info]: return to ship: initial sync\n")
        self.wait(lambda: len(controller.arbitration_logs()) == 2)
        controller.set_save_arbitrations(False)
        saved.path.unlink()
        controller.open_log()
        self.wait(lambda: not controller.jobs._running)
        self.assertEqual([k.place for k in controller.arbitration_logs()], ["Cinxia"])

    def test_the_log_of_an_arbitration_before_a_crash_is_gone(self):
        controller = self.make(None)
        started = time.time()
        with mock.patch.object(controller.keeper, "save_arbitration") as save:
            controller._on_events([Mission("Mot (Void) - Arbitration", "SolNode409", started=started), GameStarted(started + 9)])
            save.assert_not_called()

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
