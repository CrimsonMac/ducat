"""Goals, the checklist and notifications."""

import os
import time
import unittest
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QObject, pyqtSignal
from PyQt6.QtWidgets import QApplication

from ducat.core import advice, checklist, goals
from ducat.core.inventory import Inventory
from ducat.data.catalog import Catalog
from ducat.data.world import Act, Fissure, Hunt, World
from ducat.notify import QUIET, Notifier

from .test_advice import CATALOG, PRICES

app = QApplication.instance() or QApplication(["test"])
RICH = Catalog({
    "items": CATALOG.items, "recipes": CATALOG.recipes, "sets": CATALOG.sets, "kinds": {},
    "relics": {"neo": {"n": "Neo V2", "era": "Neo", "q": "Intact", "v": 0, "rw": [["volt-bp", 1, "RARE"]]},
               "neo2": {"n": "Neo V3", "era": "Neo", "q": "Intact", "v": 0, "rw": [["volt-bp", 1, "RARE"]]},
               **CATALOG.relics},
    "nodes": {"A": ["Hepit", "Void", "Capture"], "B": ["Ukko", "Void", "Capture"], "C": ["Mot", "Void", "Survival"]},
    "drops": {"neo": [["A", "", 0.1], ["B", "", 0.1], ["C", "A", 0.2]], "neo2": [["A", "", 0.05], ["B", "", 0.05]]},
    "acts": {"/act": ["Glider", "Kill 15 enemies while gliding", 1000]}})


def own(stacks=None, equipment=(), wanted=(), **more):
    return Inventory({"stacks": stacks or {}, "equipment": {"Suits": [[p, 0, []] for p in equipment]}, **more},
                     RICH, 0, dict(wanted))


class GoalsTest(unittest.TestCase):
    def test_what_is_missing(self):
        goal = goals.goal(own({"volt-bp": 1}), PRICES, "volt")
        self.assertEqual(goal.needs, [("volt-bp", 1, 1, True), ("volt-sys-bp", 1, 0, True)])
        self.assertEqual((goal.missing, goal.cost, goal.ready), (["volt-sys-bp"], 60, False))
        # A part that is built already counts too.
        self.assertTrue(goals.goal(own({"volt-bp": 1, "volt-sys": 1}), PRICES, "volt").ready)

    def test_two_of_the_same_weapon(self):
        catalog = Catalog({**vars(RICH), "recipes": {
            **RICH.recipes, "akbronco-bp": {"r": "akbronco", "num": 1, "cr": 0, "t": 1, "in": [["bronco", 1]] * 2}}})
        inventory = Inventory({"equipment": {"Pistols": [["bronco", 0, []]]}}, catalog)
        self.assertEqual(goals.goal(inventory, PRICES, "akbronco").needs[1], ("bronco", 2, 1, False))

    def test_a_goal_can_be_a_second_copy(self):
        inventory = own(equipment=["volt"], wanted=[("volt", 1)])
        self.assertFalse(goals.goal(inventory, PRICES, "volt").reached)
        self.assertEqual(inventory.missing("volt-bp"), 1)
        self.assertEqual(own({"volt-bp": 1}, ["volt"], [("volt", 1)]).spare("volt-bp"), [])
        done = own(equipment=["volt", "volt"], wanted=[("volt", 1)])
        self.assertTrue(goals.goal(done, PRICES, "volt").reached)
        self.assertEqual(done.missing("volt-bp"), 0)

    def test_where_to_farm(self):
        best, second = goals.spots(RICH, ["volt-bp"])
        self.assertEqual((best.place, best.rotation, best.chance), ("Mot, Void", "A", 0.2))
        # Two missions with the same rewards are listed once, and chances of two relics add up.
        self.assertEqual((second.place, round(second.chance, 3), second.relics), ("Hepit, Void", 0.15, ["Neo V2", "Neo V3"]))
        self.assertEqual(goals.source(own(), PRICES, "volt-bp"), "From Neo V2, Neo V3. Sells for 20p.")
        self.assertEqual(goals.source(own({"axi": 2}), PRICES, "volt-bp"), "In your Axi V1. Sells for 20p.")
        self.assertEqual(goals.source(own(), PRICES, "bronco-barrel"), "Only in vaulted relics. Sells for 4p.")

    def test_relics_for_goals_come_first(self):
        plain = advice.relic_plans(own({"axi": 1}), PRICES)[0]
        wanted = advice.relic_plans(own({"axi": 1}, wanted=[("volt", 0)]), PRICES)[0]
        self.assertGreater(wanted.score, plain.score)
        self.assertEqual(wanted.for_goals, {"volt-bp", "volt-sys-bp"})


NOW = 1_798_140_000  # Thursday 24 December 2026, 19:20 UTC
WORLD = World([], None, Hunt("s1", NOW + 9000, [("A", "MT_CAPTURE")]), Hunt("a1", NOW + 90000, []),
              [Act("n1", "/act", NOW + 5000, True), Act("n2", "/act", NOW - 5, True)],
              {"EXC_NORMAL": ["Volt", "Nova"]}, ["Deep Archimedea"])


class ChecklistTest(unittest.TestCase):
    def tasks(self, marks=None, ticked=None, now=NOW):
        groups = checklist.checklist(WORLD, RICH, {"tasks": marks} if marks else None, ticked, now)
        return {task.key: task for _, tasks in groups for task in tasks}

    def test_periods(self):
        utc = lambda stamp: (time.gmtime(stamp).tm_wday, *time.gmtime(stamp)[3:6])
        for now, day in (NOW, 4), (checklist.week_ends(NOW) - 1, 0):
            self.assertEqual((utc(checklist.day_ends(now)), utc(checklist.week_ends(now))), ((day, 0, 0, 0), (0, 0, 0, 0)))
        self.assertEqual(checklist.week_ends(checklist.week_ends(NOW)), checklist.week_ends(NOW) + checklist.WEEK)

    def test_nothing_known(self):
        found = self.tasks()
        self.assertFalse(any(t.done for t in found.values()))
        self.assertEqual(found["sortie"].detail, "Capture on Hepit")
        self.assertEqual(found["EXC_NORMAL"].detail, "Volt, Nova")
        self.assertEqual((found["n1"].name, found["n1"].detail), ("Glider, 1,000 standing", "Kill 15 enemies while gliding"))
        self.assertNotIn("n2", found)

    def test_the_inventory_ticks_tasks_off(self):
        week = checklist.week_ends(NOW) - checklist.WEEK
        kahl = (NOW - checklist.KAHL_WEEK_ZERO) // checklist.WEEK
        found = self.tasks({"sortie": ["s1"], "archon": ["old"], "netracells": [5, NOW + 60], "kahl": [kahl],
                            "periodic": {"GetClem": week + 5, "TreasureHuntShip": week - 5,
                                         **{f"HardDaily{i}": NOW - 60 for i in range(3)}}})
        self.assertEqual({k for k, t in found.items() if t.done}, {"sortie", "netracells", "clem", "kahl"})
        self.assertTrue(found["sortie"].known)
        self.assertEqual(found["incursions"].detail, "3 of 5 done")
        # Last week's Netracells do not count.
        self.assertFalse(self.tasks({"netracells": [5, NOW - 60]})["netracells"].done)

    def test_ticks_by_hand_expire(self):
        ticked = {"ayatan": checklist.week_ends(NOW)}
        self.assertTrue(self.tasks(ticked=ticked)["ayatan"].done)
        self.assertFalse(self.tasks(ticked=ticked, now=checklist.week_ends(NOW) + 1)["ayatan"].done)


class Stand(QObject):
    """As much of the controller as the notifier uses."""

    inventory_changed = pyqtSignal()
    world_changed = pyqtSignal()

    def __init__(self, inventory, **on):
        super().__init__()
        self.config = {"notify_foundry": False, "notify_baro": False, "notify_fissures": False, **on}
        self.inventory, self.catalog, self.world, self.window_open = inventory, RICH, None, False


class NotifierTest(unittest.TestCase):
    def make(self, inventory, **on):
        stand = Stand(inventory, **on)
        notifier, said = Notifier(stand), []
        notifier.message.connect(lambda *message: said.append(message))
        self.addCleanup(notifier.timer.stop)
        return stand, notifier, said

    def fissure(self, node, era="Axi", **more):
        now = time.time()
        return Fissure(era, node, "MT_CAPTURE", now - 5, now + 3600, **more)

    def test_fissures_for_a_goal(self):
        stand, notifier, said = self.make(own({"axi": 1}, wanted=[("volt", 0)]), notify_fissures=True)
        first = self.fissure("A")
        stand.world = World([first])
        stand.world_changed.emit()
        self.assertEqual(said, [])  # was open already when Ducat started
        stand.world = World([first, self.fissure("B", "Neo"), self.fissure("C", steel_path=True)])
        stand.world_changed.emit()
        self.assertEqual(len(said), 1)
        self.assertEqual(said[0][1], "Axi: Survival on Mot, Void (Steel Path), for Axi V1")
        stand.world_changed.emit()
        self.assertEqual(len(said), 1)
        # The next one waits until the last message is some time ago.
        stand.world = World([self.fissure("B", "Omnia")])
        stand.world_changed.emit()
        self.assertEqual(len(said), 1)
        notifier.spoke -= QUIET
        stand.world_changed.emit()
        self.assertEqual(len(said), 2)

    def test_silent_unless_asked(self):
        ready = own({"axi": 1}, wanted=[("volt", 0)], building=[["volt-bp", time.time() + 0.01]])
        stand, notifier, said = self.make(ready)
        self.assertFalse(notifier.wants_world)
        stand.world = World([], (time.time(), time.time() + 60, "A"))
        for _ in range(2):
            stand.world_changed.emit()
            time.sleep(0.02)
            stand.world.fissures.append(self.fissure("C"))
        stand.inventory_changed.emit()
        notifier.check()
        self.assertEqual((said, notifier.timer.isActive()), ([], False))

    def test_foundry_and_baro(self):
        soon = time.time() + 0.05
        stand, notifier, said = self.make(own(building=[["volt-bp", soon], ["bronco-bp", soon - 100]]),
                                          notify_foundry=True, notify_baro=True)
        stand.world = World([], (soon, soon + 60, "A"))
        stand.inventory_changed.emit()
        self.assertTrue(notifier.timer.isActive())
        time.sleep(0.06)
        for _ in range(2):
            notifier.check()
        self.assertEqual([(title, text) for title, text, _ in said], [
            ("Foundry", "Volt Prime is ready to claim."), ("Baro Ki'Teer has arrived", "He is at Hepit, Void.")])


if __name__ == "__main__":
    unittest.main()
