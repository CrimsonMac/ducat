import unittest

from ducat.core import advice
from ducat.core.history import History
from ducat.core.inventory import Inventory, gained
from ducat.data.catalog import Catalog
from ducat.data.prices import Prices
from ducat.data.world import Fissure, World
from ducat.game.log import Mission

PART = {"k": "Prime part"}
CATALOG = Catalog({
    "format": 1,
    "items": {
        "volt": {"n": "Volt Prime", "k": "Warframe", "m": 1, "frame": 1},
        "volt-bp": {**PART, "n": "Volt Prime Blueprint", "p": "Volt Prime Blueprint", "d": 25},
        "volt-sys-bp": {**PART, "n": "Volt Prime Systems Blueprint", "p": "Volt Prime Systems Blueprint", "d": 45},
        "volt-sys": {"n": "Volt Prime Systems", "k": "Resource"},
        "bronco": {"n": "Bronco Prime", "k": "Secondary", "m": 1},
        "bronco-bp": {**PART, "n": "Bronco Prime Blueprint", "p": "Bronco Prime Blueprint", "d": 15},
        "bronco-barrel": {**PART, "n": "Bronco Prime Barrel", "p": "Bronco Prime Barrel", "d": 45},
        "akbronco": {"n": "Akbronco Prime", "k": "Secondary", "m": 1},
        "akbronco-bp": {**PART, "n": "Akbronco Prime Blueprint", "p": "Akbronco Prime Blueprint", "d": 15},
        "serration": {"n": "Serration", "k": "Mod", "p": "Serration", "top": 10},
        "energize": {"n": "Arcane Energize", "k": "Arcane", "p": "Arcane Energize", "top": 5},
        "axi": {"n": "Axi V1 Relic", "k": "Relic", "p": "Axi V1 Relic"},
    },
    "recipes": {
        "volt-bp": {"r": "volt", "num": 1, "cr": 25000, "t": 1, "in": [["volt-sys", 1]]},
        "volt-sys-bp": {"r": "volt-sys", "num": 1, "cr": 15000, "t": 1, "in": [["plate", 10]]},
        "bronco-bp": {"r": "bronco", "num": 1, "cr": 0, "t": 1, "in": [["bronco-barrel", 1]]},
        "akbronco-bp": {"r": "akbronco", "num": 1, "cr": 0, "t": 1, "in": [["bronco", 2]]},
    },
    "relics": {"axi": {"n": "Axi V1", "era": "Axi", "q": "Radiant", "v": 1, "rw": [
        ["volt-sys-bp", 1, "RARE"], ["volt-bp", 1, "UNCOMMON"], ["bronco-bp", 1, "UNCOMMON"],
        ["forma", 1, "COMMON"], ["bronco-barrel", 1, "COMMON"], ["akbronco-bp", 1, "COMMON"]]}},
    "sets": {"volt": "Volt Prime Set", "bronco": "Bronco Prime Set", "akbronco": "Akbronco Prime Set"},
    "nodes": {"SolNode401": ["Hepit", "Void", "Capture"]}, "kinds": {},
})
DAY = "2026-01-01"


def sold(price, count, asked=0):
    return [[[DAY, price, count]], asked, 100]


PRICES = Prices({"days": [DAY], "table": {
    "Volt Prime Set": {"": sold(100, 50)},
    "Volt Prime Blueprint": {"": sold(20, 50)},
    "Volt Prime Systems Blueprint": {"": sold(60, 50)},
    "Bronco Prime Blueprint": {"": sold(500, 1, 3)},
    "Bronco Prime Barrel": {"": sold(4, 9)},
    "Serration": {"0": sold(6, 9), "10": sold(30, 9)},
    "Arcane Energize": {"0": sold(7, 90)},
}})


def own(stacks=None, equipment=(), **more):
    return Inventory({"stacks": stacks or {}, "equipment": {"Suits": [[p, 0, []] for p in equipment]}, **more}, CATALOG)


class InventoryTest(unittest.TestCase):
    def test_needed_counts_nested_primes(self):
        inventory = own()
        # One Bronco for itself and two for the Akbronco.
        self.assertEqual(inventory.needed["bronco-barrel"], 3)
        self.assertEqual(own(equipment=["akbronco", "bronco", "volt"]).needed, {})

    def test_built_parts_are_not_missing(self):
        self.assertEqual(own().missing("volt-sys-bp"), 1)
        self.assertEqual(own({"volt-sys": 1}).missing("volt-sys-bp"), 0)

    def test_nothing_needed_is_ever_spare(self):
        self.assertEqual(own({"volt-bp": 1}).spare("volt-bp"), [])
        self.assertEqual(own({"volt-bp": 3}).spare("volt-bp"), [("", 2)])

    def test_mods_and_arcanes_keep_enough(self):
        inventory = own(upgrades={"serration": {"0": 3}, "energize": {"0": 25}})
        self.assertEqual(inventory.spare("serration"), [("0", 2)])
        self.assertEqual(inventory.spare("energize"), [("0", 4)])
        self.assertEqual(own(upgrades={"serration": {"10": 1, "0": 3}}).spare("serration"), [("0", 3)])
        self.assertEqual(own(upgrades={"energize": {"5": 1, "0": 3}}).spare("energize"), [("0", 3)])

    def test_mastery(self):
        inventory = own(affinity={"volt": 900000, "bronco": 112500})
        self.assertEqual((inventory.state("volt"), inventory.rank("bronco")), ("mastered", (15, 30)))

    def test_can_build(self):
        self.assertTrue(own({"volt-bp": 1, "volt-sys": 1}, credits=25000).can_build("volt"))
        self.assertFalse(own({"volt-bp": 1, "volt-sys": 1}, credits=24999).can_build("volt"))

    def test_gained(self):
        self.assertEqual(gained({"stacks": {"a": 1}, "upgrades": {"m": {"0": 1}}},
                                {"stacks": {"a": 4, "b": 1}, "upgrades": {"m": {"0": 1, "5": 1}}}),
                         {"a": 3, "b": 1, "m": 1})


class AdviceTest(unittest.TestCase):
    def test_chances_add_up(self):
        for chances in advice.CHANCES.values():
            self.assertAlmostEqual(chances["COMMON"] * 3 + chances["UNCOMMON"] * 2 + chances["RARE"], 1)

    def test_relic_value(self):
        plan = advice.relic_plans(own({"axi": 2}, ["volt", "bronco", "akbronco"]), PRICES)[0]
        # A single sale at 500 does not count when others ask 3.
        self.assertAlmostEqual(plan.value, 0.1 * 60 + 0.2 * 20 + 0.2 * 3 + 0.5 / 3 * 4)
        self.assertEqual(plan.wanted, [])

    def test_whole_sets_when_they_pay_more(self):
        found = advice.sales(own({"volt-bp": 2, "volt-sys-bp": 1}, ["volt", "bronco", "akbronco"]), PRICES)
        self.assertEqual([(s.name, s.count) for s in found], [("Volt Prime Set", 1), ("Volt Prime Blueprint", 1)])

    def test_only_what_sells_is_suggested(self):
        prices = Prices({"days": [DAY], "table": {"Serration": {"0": sold(20, 2)}, "Arcane Energize": {"0": sold(10, 9)}}})
        found = advice.worth_selling(own(upgrades={"serration": {"0": 77}, "energize": {"0": 100}}), prices)
        # Of the 79 spare arcanes, only as many count as are sold in a day.
        self.assertEqual([(s.name, s.count, s.total) for s in found], [("Arcane Energize", 79, 90)])

    def test_value_is_limited_by_demand(self):
        inventory = own({"volt-bp": 3}, upgrades={"serration": {"0": 77, "10": 1}})
        self.assertEqual(advice.owned_value(inventory, PRICES, "volt-bp", "Volt Prime Blueprint"), 60)
        self.assertEqual(advice.owned_value(inventory, PRICES, "serration", "Serration"), 9 * 6 + 30)
        rare = Prices({"days": [DAY] * 7, "table": {"Serration": {"0": sold(5, 2)}}})
        self.assertEqual(advice.owned_value(inventory, rare, "serration", "Serration"), 5 + 5)

    def test_relic_tip_names_an_open_fissure(self):
        world = World([Fissure("Axi", "SolNode401", "MT_CAPTURE", 0, 5000), Fissure("Axi", "X", "MT_DEFENSE", 0, 9000)])
        tip = next(t for t in advice.tips(own({"axi": 1}), PRICES, world, 1000) if t.kind == "relic")
        self.assertIn("Axi V1 Radiant", tip.title)
        self.assertEqual(tip.extra, ["Axi fissure: Capture on Hepit, Void"])

    def test_empty_inventory(self):
        self.assertEqual(advice.tips(own(), PRICES, None, 1000), [])


class HistoryTest(unittest.TestCase):
    def test_no_duplicates_and_gains(self):
        history = History(":memory:")
        self.addCleanup(history.close)
        mission = Mission("Hepit (Void)", "SolNode401", started=100, ended=200, result="done")
        self.assertEqual((history.add([mission]), history.add([mission])), (1, 0))
        self.assertTrue(history.set_gains(50, 201, {"a": 3}))
        self.assertFalse(history.set_gains(300, 400, {"a": 9}))
        self.assertEqual(history.recent()[0]["gains"], {"a": 3})


if __name__ == "__main__":
    unittest.main()
