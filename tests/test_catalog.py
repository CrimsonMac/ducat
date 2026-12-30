import copy
import unittest

from ducat.data.catalog import Catalog, condense

SOURCES = ("ExportRecipes", "ExportWeapons", "ExportWarframes", "ExportSentinels", "ExportResources", "ExportRelics",
           "ExportRewards", "ExportUpgrades", "ExportArcanes", "ExportRegions", "ExportCustoms", "ExportFlavour", "ExportGear",
           "ExportKeys")
RAW = {**{name: {} for name in SOURCES}, "ExportNightwave": {"challenges": {}},
       "dict.en": {"/Name/Braton": "BRATON", "/Name/Hat": "Hat"},
       "ExportWeapons": {"/Braton": {"name": "/Name/Braton", "productCategory": "LongGuns", "masteryReq": 1}},
       "ExportCustoms": {"/Hat": {"name": "/Name/Hat"}}, "ExportRecipes": {"/HatBlueprint": {"resultType": "/Hat"}},
       "market": {"data": [{"gameRef": "/Proj/A", "tags": ["relic"], "vaulted": True, "i18n": {"en": {"name": "Axi A99 Relic"}}}]}}
REWARDS = [{"rewardName": f"/Lotus/StoreItems/{rarity}", "rarity": rarity, "itemCount": 1}
           for rarity in ("RARE", "UNCOMMON", "COMMON")]
OWN = {"ExportWeapons": [{"uniqueName": "/Braton", "name": "Other Name", "productCategory": "LongGuns"},
                         {"uniqueName": "/Vondar", "name": "Vondar", "productCategory": "LongGuns", "masteryReq": 14},
                         {"uniqueName": "/Lotus/SUModularSecondarySet1/Barrel", "name": "Chamber", "productCategory": "Pistols"}],
       "ExportResources": [{"uniqueName": "/Medallion", "name": "Coleoptera Lashalus"}, {"uniqueName": "/Unnamed", "name": ""}],
       "ExportRecipes": [{"uniqueName": "/VondarBlueprint", "resultType": "/Vondar", "ingredients": []}],
       "ExportRelicArcane": [{"uniqueName": f"/Proj/A{end}", "name": "Axi A99 Relic", "relicRewards": REWARDS}
                             for end in ("Bronze", "Platinum")]
       + [{"uniqueName": "/Arcane", "name": "Arcane Test", "levelStats": [{}] * 6}],
       "ExportAvionics": [{"uniqueName": "/Avionic", "name": "Seeker Volley"}]}


class CatalogTest(unittest.TestCase):
    def test_gaps_are_filled_from_the_games_own_export(self):
        catalog = Catalog(condense(copy.deepcopy(RAW), OWN))
        names = {path: catalog.name(path) for path in ("/Braton", "/Vondar", "/VondarBlueprint", "/HatBlueprint", "/Medallion",
                                                       "/Arcane", "/Avionic", "/Proj/ABronze")}
        self.assertEqual(names, {
            "/Braton": "Braton", "/Vondar": "Vondar", "/VondarBlueprint": "Vondar Blueprint", "/HatBlueprint": "Hat Blueprint",
            "/Medallion": "Coleoptera Lashalus", "/Arcane": "Arcane Test", "/Avionic": "Seeker Volley",
            "/Proj/ABronze": "Axi A99 Relic"})
        self.assertEqual(catalog.items["/Vondar"], {"n": "Vondar", "k": "Primary", "m": 1, "mr": 14})
        self.assertNotIn("m", catalog.items["/Lotus/SUModularSecondarySet1/Barrel"])
        self.assertEqual(catalog.items["/Arcane"]["top"], 5)
        relic = catalog.relics["/Proj/APlatinum"]
        self.assertEqual((relic["n"], relic["era"], relic["q"], relic["v"]), ("Axi A99", "Axi", "Radiant", 1))
        self.assertEqual(relic["rw"][0], ["/Lotus/RARE", 1, "RARE"])
        self.assertEqual(catalog.name("/Lotus/Types/SomethingNew"), "Something New")

    def test_without_it(self):
        catalog = Catalog(condense(copy.deepcopy(RAW)))
        self.assertEqual((catalog.name("/Braton"), catalog.name("/Lotus/T4VoidRelic")), ("Braton", "T4 Void Relic"))

    def test_rivens(self):
        def value(amount, line, **more):
            return [{"value": amount, "locTag": line, **more}, {"value": amount}]

        raw = copy.deepcopy(RAW)
        raw["dict.en"].update({"/Heat": "|val|% <DT_FIRE_COLOR>Heat", "/Ammo": "|val|% Ammo Efficiency", "/Slide": "|STAT1|% Slide",
                               "/igni": "igni", "/pha": "pha", "/Kill": "Kill |COUNT| Enemies", "/KillOne": "Kill an Enemy",
                               "/Hidden": "while undetected"})
        raw["ExportWeapons"]["/Hek"] = {"name": "/Name/Braton", "parentName": "/HekBase", "omegaAttenuation": 1.2}
        raw["ExportUpgrades"]["/Riven"] = {
            "compatibleItems": ["/HekBase", "/Braton"],
            "upgradeEntries": [
                {"tag": "Fire", "prefixTag": "/igni", "suffixTag": "/pha", "upgradeValues": value(0.01, "/Heat")},
                {"tag": "Ammo", "upgradeValues": value(-0.005, "/Ammo", reverseValueSymbol=True)},
                {"tag": "Slide", "upgradeValues": value(0.02, "/Slide")}],
            "availableChallenges": [{"fullName": "/T/Kill", "description": "/Kill", "singleDescription": "/KillOne",
                                     "complications": [{"fullName": "/T/Hidden", "description": "/Hidden"}]}]}
        catalog = Catalog(condense(raw))
        self.assertEqual(catalog.rivens, {"/Riven": {
            "Fire": [0.01, "|val|% Heat", "igni", "pha"], "Ammo": [0.005, "|val|% Ammo Efficiency", "", ""],
            "Slide": [0.02, "|val|% Slide", "", ""]}})
        self.assertEqual(catalog.riven_tasks, {"/T/Kill": ["Kill |COUNT| Enemies", "Kill an Enemy"],
                                               "/T/Hidden": ["while undetected"] * 2})
        self.assertEqual((catalog.name("/HekBase"), catalog.items["/Hek"]["om"]), ("Braton", 1.2))

    def test_spelling(self):
        catalog = Catalog(condense(copy.deepcopy(RAW), OWN))
        self.assertEqual([catalog.spell(name) for name in ("VONDAR", "NOT KNOWN", "my pet")], ["Vondar", "Not Known", "my pet"])


if __name__ == "__main__":
    unittest.main()
