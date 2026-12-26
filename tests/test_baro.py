import json
import os
import time
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from ducat.core import advice, baro
from ducat.core.inventory import Inventory
from ducat.data import world
from ducat.data.baro import History, key
from ducat.data.catalog import Catalog
from ducat.data.prices import Prices
from tools import baro_history

from .test_advice import CATALOG, DAY, sold

STORE = "/Lotus/StoreItems/"
SHOP = Catalog({**vars(CATALOG), "names": {"/Lotus/Skin": "Ki'Teer Cape"}, "items": {
    **CATALOG.items, "/Lotus/Reach": {"n": "Primed Reach", "k": "Mod", "p": "Primed Reach", "top": 10},
    "/Lotus/Vandal": {"n": "Glaxion Vandal", "k": "Primary", "m": 1, "p": "Glaxion Vandal"}}})
PRICES = Prices({"days": [DAY], "table": {"Primed Reach": {"0": sold(40, 38)}, "Glaxion Vandal": {"": sold(65, 1)}}})
PAST = History({"days": ["2025-01-03", "2026-06-05", "2026-06-19", "2026-12-25"], "items": {
    "primedreach": {"n": "Primed Reach", "k": "Primed Mod", "d": 300, "c": 1, "v": [0, 1, 2, 3]},
    "kiteercape": {"n": "Ki'Teer Cape", "k": "Cosmetic", "d": 400, "c": 1, "v": [0]},
    "voidsurplus": {"n": "Void Surplus", "k": "Other", "d": 0, "c": 1, "v": [0, 1, 2, 3], "a": 1}}})
ARRIVES = 1798207200  # 25 December 2026, 14:00 UTC


def visit(*wares):
    entry = {"Activation": {"$date": {"$numberLong": f"{ARRIVES}000"}}, "Node": "SaturnHUB",
             "Expiry": {"$date": {"$numberLong": f"{ARRIVES + 172800}000"}},
             "Manifest": [{"ItemType": STORE + path, "PrimePrice": cost, "RegularPrice": 5} for path, cost in wares]}
    return world.parse({"Time": ARRIVES + 60, "VoidTraders": [entry]})


def own(**snapshot):
    return Inventory(snapshot, SHOP)


class BaroTest(unittest.TestCase):
    def wares(self, inventory, history=PAST):
        now = visit(("Reach", 300), ("Vandal", 475), ("Skin", 400))
        return {w.name: w for w in baro.on_sale(now, SHOP, PRICES, inventory, history)}

    def test_what_he_has_now(self):
        now = visit(("Reach", 300))
        self.assertEqual((now.wares, now.baro[2]), ([("/Lotus/Reach", 300, 5)], "SaturnHUB"))
        reach = self.wares(own())["Primed Reach"]
        # Today's visit is not an earlier one.
        self.assertEqual((reach.dates, reach.last), (["2025-01-03", "2026-06-05", "2026-06-19"], "2026-06-19"))
        self.assertAlmostEqual(reach.gap, 532 / 2)
        self.assertAlmostEqual(reach.deal, 40 / 3)

    def test_what_is_worth_buying(self):
        missing = self.wares(own())
        self.assertEqual({n: w.why for n, w in missing.items()}, {
            "Primed Reach": "Mod you don't have", "Glaxion Vandal": "For mastery", "Ki'Teer Cape": "Rarely here"})
        self.assertGreater(missing["Glaxion Vandal"].score, missing["Primed Reach"].score)
        have = self.wares(own(upgrades={"/Lotus/Reach": {"10": 1}}, equipment={"LongGuns": [["/Lotus/Vandal", 0, []]]},
                              cosmetics=["/Lotus/Skin"]))
        # Another one of these can be sold on; the Vandal hardly sells, and one cape is enough.
        self.assertEqual({n: w.why for n, w in have.items()}, {
            "Primed Reach": "Sells well", "Glaxion Vandal": "You have it", "Ki'Teer Cape": "You have it"})

    def test_cosmetics_are_unknown_in_older_inventories(self):
        self.assertIsNone(self.wares(own())["Ki'Teer Cape"].owned)
        self.assertEqual(self.wares(own(cosmetics=[]))["Ki'Teer Cape"].owned, 0)
        self.assertIsNone(self.wares(None)["Primed Reach"].owned)

    def test_new_only_with_a_history(self):
        self.assertTrue(self.wares(own())["Glaxion Vandal"].new)
        self.assertFalse(self.wares(own(), None)["Glaxion Vandal"].new)

    def test_everything_he_ever_brought(self):
        ever = {w.name: w for w in baro.ever_sold(PAST, SHOP, PRICES, own(), "2026-12-27")}
        self.assertEqual(set(ever), {"Primed Reach", "Ki'Teer Cape", "Void Surplus"})
        self.assertEqual((ever["Primed Reach"].last, ever["Ki'Teer Cape"].path), ("2026-12-25", "/Lotus/Skin"))
        self.assertTrue(ever["Void Surplus"].always)
        self.assertEqual({w.name for w in baro.ever_sold(PAST, SHOP, PRICES, own(), "2026-12-27", "2026-06-05")},
                         {"Primed Reach", "Void Surplus"})

    def test_tip_names_what_is_missing(self):
        now = visit(("Reach", 300), ("Skin", 400))
        tip = next(t for t in advice.tips(own(), PRICES, now, ARRIVES + 60) if t.kind == "baro")
        self.assertEqual((tip.page, tip.extra), ("baro", ["He has Primed Reach, which you don't have."]))
        tip = next(t for t in advice.tips(own(), PRICES, now, ARRIVES - 60) if t.kind == "baro")
        self.assertEqual(tip.extra, [])


class HistoryFileTest(unittest.TestCase):
    def test_names_from_both_sources_come_together(self):
        visits = [{"id": "wiki:2026-01-02", "activation": "1767358800"}, {"id": "9", "activation": str(ARRIVES)},
                  {"id": "wiki:2026-12-25", "activation": str(ARRIVES - 3600)}, {"id": "later", "activation": "9999999999"}]
        offers = [{"visit_id": "wiki:2026-01-02", "unique_name": "wiki:Archwing Articula", "item": "Archwing Articula"},
                  {"visit_id": "9", "unique_name": STORE + "ArchwingAFItem", "item": "Archwing AFItem"},
                  {"visit_id": "later", "unique_name": "wiki:Secret", "item": "Secret"}]
        offers = [{**offer, "ducats": "100.0", "credits": ""} for offer in offers]
        kinds = [{"name": "Archwing Articula", "type": "Decoration (Ship)", "evergreen": "0"}]
        with mock.patch.object(time, "time", lambda: ARRIVES + 9000):
            data = baro_history.build(visits, offers, kinds, {"/Lotus/ArchwingAFItem": "ARCHWING ARTICULA"}.get)
        self.assertEqual(data["days"], ["2026-01-02", "2026-12-25"])
        self.assertEqual(data["items"], {"archwingarticula": {"n": "Archwing Articula", "v": [0, 1], "d": 100,
                                                              "k": "Decoration"}})
        self.assertEqual(History(json.loads(json.dumps(data))).dates("archwing articula", "2026-12-25"), ["2026-01-02"])
        self.assertEqual(key("10 x Ki'Teer Fireworks"), "10xkiteerfireworks")


if __name__ == "__main__":
    unittest.main()
