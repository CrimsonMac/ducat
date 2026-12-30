import json
import subprocess
import sys
import unittest

from ducat.game import memory

# A stand-in for the game: holds inventories in memory and waits. The prctl call lets any
# process of this user read it, as Steam's container does for the real game.
HOLDER = """
import ctypes, sys
if sys.platform != "win32":
    ctypes.CDLL(None).prctl(0x59616d61, ctypes.c_ulong(-1), 0, 0, 0)
blobs = [bytearray(b) for b in sys.stdin.buffer.read().split(b"\\0SPLIT\\0")]
keep = [bytearray(3 << 20) + b + bytearray(3 << 20) for b in blobs]
print("ready", flush=True)
sys.stdin.close()
import time; time.sleep(30)
"""


def document(sync, relics, **more):
    return json.dumps({
        "SubscribedToEmails": 0, "LastInventorySync": {"$oid": f"{sync:08x}" + "0" * 16},
        "Suits": [{"ItemType": "/Lotus/Powersuits/Volt/VoltPrime", "XP": 900000}],
        "MiscItems": [{"ItemType": "/Lotus/Relic", "ItemCount": relics}],
        "XPInfo": [{"ItemType": "/Lotus/Powersuits/Volt/VoltPrime", "XP": 900000}],
        "Recipes": [{"ItemType": "/Lotus/Print", "ItemCount": 1}],
        "Upgrades": [{"ItemType": "/Lotus/Mod", "UpgradeFingerprint": "{\"lvl\":5}"}],
        "Note": "braces } in { text é", **more}, ensure_ascii=False).encode()


class MemoryTest(unittest.TestCase):
    def hold(self, *blobs):
        process = subprocess.Popen([sys.executable, "-c", HOLDER], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.addCleanup(process.stdout.close)
        self.addCleanup(process.wait)
        self.addCleanup(process.kill)
        process.stdin.write(b"\0SPLIT\0".join(blobs))
        process.stdin.close()
        process.stdout.readline()
        return process.pid

    def test_exact_size_wins(self):
        old, new = document(1000, 3), document(2000, 44)
        found = memory.read_inventory(self.hold(old, new), len(new))
        self.assertEqual((found["stacks"]["/Lotus/Relic"], found["exact"], found["synced"]), (44, True, 2000))
        self.assertEqual(found["upgrades"], {"/Lotus/Mod": {"5": 1}})

    def test_newest_without_a_size(self):
        found = memory.read_inventory(self.hold(document(2000, 4), document(1000, 3)))
        self.assertEqual((found["stacks"]["/Lotus/Relic"], found["exact"]), (4, False))

    def test_damaged_copies_are_skipped(self):
        whole = document(1000, 3)
        with self.assertRaises(memory.ReadError) as caught:
            memory.read_inventory(self.hold(whole[:len(whole) // 2]))
        self.assertEqual(caught.exception.args[0], "not-found")

    def test_overwritten_first_bytes(self):
        found = memory.read_inventory(self.hold(b"\x01" + document(1000, 7)[1:]))
        self.assertEqual(found["stacks"]["/Lotus/Relic"], 7)

    def test_marker_across_a_chunk_border(self):
        chunk = memory.CHUNK
        self.addCleanup(setattr, memory, "CHUNK", chunk)
        memory.CHUNK = 4099
        found = memory.read_inventory(self.hold(document(1000, 9)))
        self.assertEqual(found["stacks"]["/Lotus/Relic"], 9)

    def test_nothing_private_is_kept(self):
        blob = document(1000, 3, Email="someone@example.org", Nonce=12345, AccountId="abc")
        text = json.dumps(memory.read_inventory(self.hold(blob), len(blob)))
        for word in ("someone", "Nonce", "12345", "abc"):
            self.assertNotIn(word, text)

    def test_rivens(self):
        card = {"compat": "/Lotus/Rifle", "lvl": 8, "lvlReq": 12, "rerolls": 3, "pol": "AP_ATTACK",
                "buffs": [{"Tag": "WeaponCritChanceMod", "Value": 5}], "curses": []}
        veiled = {"challenge": {"Type": "/Kill", "Progress": 2, "Required": 9, "Complication": "/Hidden"}}
        entries = [{"ItemType": "/Riven", "UpgradeFingerprint": text, "ItemId": {"$oid": "f" * 24}}
                   for text in (json.dumps(card), json.dumps(veiled), "{broken", "[]", '{"lvl": null}')]
        found = memory.trim(json.loads(document(1000, 3, Upgrades=entries)))
        self.assertEqual(found["rivens"], [
            {"type": "/Riven", "weapon": "/Lotus/Rifle", "rank": 8, "rolls": [[["WeaponCritChanceMod", 5]], []],
             "cycled": 3, "mastery": 12, "polarity": "AP_ATTACK"},
            {"type": "/Riven", "task": ["/Kill", "/Hidden", 2, 9]}])
        self.assertEqual(found["upgrades"]["/Riven"], {"0": 4})  # the unveiled one is no copy of the others
        self.assertNotIn("f" * 24, json.dumps(found))

    def test_builds_and_finished_tasks(self):
        riven = {"compat": "/Lotus/Rifle", "lvl": 8, "buffs": [{"Tag": "WeaponCritChanceMod", "Value": 5}],
                 "curses": [{"Tag": "WeaponZoomFovMod", "Value": 7}]}
        ids = [f"{i:024x}" for i in (1, 2, 3, 4)]
        found = memory.trim(json.loads(document(
            1000, 3,
            LongGuns=[{"ItemType": "/Lotus/Rifle", "ItemId": {"$oid": ids[3]}, "Configs": [
                {"Upgrades": [ids[0], "", "/Lotus/Unranked", {"$id": ids[1]}, "gone"]}, {"Skins": []},
                {"Name": "Eidolon", "Upgrades": [ids[2]]}]}],
            Upgrades=[{"ItemType": "/Lotus/Mod", "UpgradeFingerprint": '{"lvl":5}', "ItemId": {"$oid": ids[0]}},
                      {"ItemType": "/Lotus/Riven", "UpgradeFingerprint": json.dumps(riven), "ItemId": {"$oid": ids[1]}},
                      {"ItemType": "/Lotus/Veiled", "UpgradeFingerprint": '{"challenge":{}}', "ItemId": {"$oid": ids[2]}}],
            WeaponSkins=[{"ItemType": "/Lotus/Skin", "ItemId": {"$oid": ids[0]}}, {"ItemType": "/Lotus/Skin"}],
            FlavourItems=[{"ItemType": "/Lotus/Glyph"}],
            LastSortieReward=[{"SortieId": {"$oid": "s1"}}], EntratiVaultCountLastPeriod=4,
            EntratiVaultCountResetDate={"$date": {"$numberLong": "2000"}},
            PeriodicMissionCompletions=[{"tag": "GetClem", "date": {"$date": {"$numberLong": "5000"}}}, {}],
            Affiliations=[{"Tag": "KahlSyndicate", "WeeklyMissions": [
                {"WeekCount": 9, "CompletedMission": True}, {"WeekCount": 10, "CompletedMission": False}]}])))
        self.assertEqual(found["builds"], [
            ["/Lotus/Rifle", "A", [["/Lotus/Mod", 5, None], ["/Lotus/Unranked", 0, None],
                                   ["/Lotus/Riven", 8, [[["WeaponCritChanceMod", 5]], [["WeaponZoomFovMod", 7]]]]]],
            ["/Lotus/Rifle", "Eidolon", [["/Lotus/Veiled", 0, None]]]])
        self.assertEqual(found["tasks"], {"sortie": ["s1"], "archon": [], "periodic": {"GetClem": 5},
                                          "netracells": [4, 2], "kahl": [9]})
        self.assertEqual(found["cosmetics"], ["/Lotus/Glyph", "/Lotus/Skin"])
        for item in ids:
            self.assertNotIn(item, json.dumps(found))

    def test_builds_of_warframes(self):
        ids = [f"{i:024x}" for i in (1, 2)]
        shard = "/Lotus/ArchonCrystalUpgradeWarframeEnergyMax"
        found = memory.trim(json.loads(document(
            1000, 3,
            Suits=[{"ItemType": "/Volt", "ItemId": {"$oid": ids[1]}, "XP": 900000, "Polarized": 3,
                    "ArchonCrystalUpgrades": [[], {"UpgradeType": shard, "Color": "ACC_BLUE"}],
                    "OffensiveUpgrade": "/Off", "UpgradesExpiry": {"$date": {"$numberLong": "9000"}},
                    "Configs": [{"Upgrades": [ids[0], ""], "AbilityOverride": {"Ability": "/Roar", "Index": 2}},
                                {"Upgrades": []}, {"Name": "Fast", "Upgrades": ["/Unranked"]}]}],
            SpecialItems=[{"ItemType": "/Pixia", "Configs": [["odd"], {"Upgrades": ["/Unranked"]}]}],
            MoaPets=[{"ItemType": "/Moa", "ModularParts": ["/Head"], "Configs": [{"Upgrades": ["/Unranked"]}]}],
            Upgrades=[{"ItemType": "/Mod", "UpgradeFingerprint": '{"lvl":5}', "ItemId": {"$oid": ids[0]}}])))["outfits"]
        volt = {"in": "Suits", "item": "/Volt", "xp": 900000, "forma": 3, "shards": [shard], "boosts": ["/Off"], "until": 9}
        self.assertEqual(found, [
            {**volt, "name": "A", "mods": [["/Mod", 5, None]], "ability": ["/Roar", 2]},
            {**volt, "name": "Fast", "mods": [["/Unranked", 0, None]]},
            {"in": "MoaPets", "item": "/Moa", "name": "A", "mods": [["/Unranked", 0, None]], "xp": 0, "forma": 0,
             "parts": ["/Head"]},
            {"in": "SpecialItems", "item": "/Pixia", "name": "B", "mods": [["/Unranked", 0, None]], "xp": 0, "forma": 0}])

    def test_evolutions(self):
        found = memory.trim(json.loads(document(
            1000, 3, LongGuns=[{"ItemType": "/a", "SkillTree": "012", "Features": 513}, {"ItemType": "/a", "SkillTree": "0"},
                               {"ItemType": "/b", "SkillTree": "01"}, {"ItemType": "/c", "SkillTree": ""}],
            Melee=[{"ItemType": "/d", "SkillTree": "x"}])))
        self.assertEqual(found["evolutions"], {"/a": ["012", True], "/b": ["01", False]})

    def test_closed_game(self):
        with self.assertRaises(memory.ReadError):
            memory.read_inventory(2 ** 22 + 1)


if __name__ == "__main__":
    unittest.main()
