import unittest

from ducat.game.log import GameStarted, LogParser, Mission, Sync

HEADER = "0.157 Sys [Diag]: Current time: Thu Dec 24 13:11:39 2026 [UTC: Thu Dec 24 11:11:39 2026]"
FISSURE = """\
13.577 Sys [Info]: Logged in Tenno\ue000
13.963 Sys [Info]: OnInventoryResults, body size=1361350
100.0 Script [Info]: ThemedSquadOverlay.lua: Cached mission name=Hepit (Void) - Axi Fissure (SolNode401)
105.0 Script [Info]: ThemedSquadOverlay.lua: Mission name: Hepit (Void) - Axi Fissure
110.0 Game [Info]: OnStateStarted, mission type=MT_CAPTURE
150.0 Game [Info]: Tenno\ue000 was downed by 1,370 / 1,369 damage from a level 192 Sump Bushi using a HMTauDaxKatana
151.0 Game [Info]: Other\ue000 was downed by 10 / 9 damage from a Butcher using a SawMeleeWeapon
160.0 Sys [Info]: VoidProjections: local player gets reward /Lotus/StoreItems/Types/Recipes/Weapons/FangPrimeBlueprint
170.0 Script [Info]: EndOfMatch.lua: Mission Succeeded
171.0 Script [Info]: Background.lua: return to ship: initial sync"""


def run(*texts):
    parser, events = LogParser(), []
    for line in "\n".join(texts).split("\n"):
        events += parser.feed(line.encode())
    return events


class LogTest(unittest.TestCase):
    def test_fissure(self):
        started, sync, mission = run(HEADER, FISSURE)
        self.assertIsInstance(started, GameStarted)
        self.assertEqual(sync.size, 1361350)
        self.assertAlmostEqual(sync.time, 1798110699 + 13.963 - 0.157, places=2)
        self.assertEqual((mission.name, mission.node, mission.tier), ("Hepit (Void)", "SolNode401", "VoidT4"))
        self.assertEqual((mission.result, mission.seconds), ("done", 60.0))
        self.assertEqual(mission.rewards, ["/Lotus/Types/Recipes/Weapons/FangPrimeBlueprint"])
        self.assertEqual([(d.source, d.level, d.damage) for d in mission.deaths], [("Sump Bushi", 192, 1370)])

    def test_hubs_are_not_missions(self):
        text = """\
100.0 Script [Info]: ThemedSquadOverlay.lua: Cached mission name=Strata Relay (Earth) (EarthHUB)
105.0 Game [Info]: OnStateStarted, mission type=MT_ASSASSINATION
106.0 Script [Info]: ThemedSquadOverlay.lua: Cached mission name=Simulacrum ()
107.0 Game [Info]: OnStateStarted, mission type=MT_ASSASSINATION
120.0 Script [Info]: Background.lua: return to ship: initial sync"""
        self.assertEqual([e for e in run(HEADER, text) if isinstance(e, Mission)], [])

    def test_leaving_and_steel_path(self):
        text = """\
100.0 Script [Info]: ThemedSquadOverlay.lua: Cached mission name=Munio (Deimos) - THE STEEL PATH (SolNode719)
110.0 Game [Info]: OnStateStarted, mission type=MT_DEFENSE
150.0 Script [Info]: Background.lua: return to ship: initial sync"""
        mission = run(HEADER, text)[-1]
        self.assertEqual((mission.name, mission.steel_path, mission.result), ("Munio (Deimos)", True, "left"))

    def test_garbled_lines(self):
        self.assertEqual(run(".3913.338 Sys [Info]: SyncOnInventoryResults, body size=1", "\x00\xff return to ship: initial sync"), [])
        self.assertEqual([e for e in run(HEADER, "1.0 Sys [Info]: OnInventoryResults, body size=") if isinstance(e, Sync)][0].size, 0)


if __name__ == "__main__":
    unittest.main()
