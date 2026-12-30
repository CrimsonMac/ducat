import unittest

from ducat.game.log import SELF, GameStarted, LogParser, Mission, ScoreScreen, Sync, Trouble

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

    def test_details_as_host(self):
        text = """\
13.0 Sys [Info]: Logged in Tenno\ue000
90.0 Net [Info]: AddSquadMember: Tenno\ue000, mm=1, squadCount=1
100.0 Script [Info]: ThemedSquadOverlay.lua: Cached mission name=VOID CASCADE (Fornax) - THE STEEL PATH (TauNode104)
105.0 Script [Info]: ThemedSquadOverlay.lua: Host loading {"difficulty":0.5,"name":"TauNode104_Hard"} with MissionInfo:
info={
    missionType=MT_VOID_CASCADE
    faction=FC_TAU_SENTIENT
    minEnemyLevel=170
    maxEnemyLevel=175
    vipAgent=
}

105.1 Game [Info]: /Lotus/Powersuits/Operator/AdultOperatorSuit
105.1 Game [Info]: /Lotus/Powersuits/Paladin/PaladinPrime
105.1 Game [Info]: /Lotus/Powersuits/Paladin/SmiteAugmentCard
110.0 Game [Info]: OnStateStarted, mission type=MT_VOID_CASCADE
120.0 AI [Info]: OnAgentCreated /Npc/TscSoldatoAgent5 Live 4 Spawned 100 Ticking 4
121.0 AI [Info]: OnAgentCreated /Npc/TscSoldatoAgent6 Live 4 Spawned 95 Ticking 4
122.0 AI [Info]: OnAgentCreated /Npc/TscSoldatoAgent7 Live 4 Spawned 101 Ticking 4
130.0 Script [Info]: LotusGameRules.lua: spawned persistent enemy!
140.0 Script [Info]: LotusGameRules.lua: persistent enemy was killed!
150.0 AI [Info]: OnAgentCreated /Npc/TscSoldatoAgent8 Live 1 Spawned 0 Ticking 1
151.0 AI [Info]: OnAgentCreated /Npc/TscSoldatoAgent9 Live 2 Spawned 7 Ticking 2
160.0 Script [Info]: EndOfMatch.lua: NotifyTagMultiple(MISSION_REWARD_CREDITS): 27900
161.0 Script [Info]: EndOfMatch.lua: Mission Succeeded
170.0 Script [Info]: Background.lua: return to ship: initial sync"""
        mission = run(HEADER, text)[-1]
        self.assertEqual(mission.details(), {"stages": [[0, "MT_VOID_CASCADE", "FC_TAU_SENTIENT", 170, 175]], "enemies": 108,
                                             "hunters": [[20, 30]], "credits": 27900, "frame": "PaladinPrime"})

    def test_details_as_guest(self):
        text = """\
13.0 Sys [Info]: Logged in Tenno\ue000
90.0 Net [Info]: AddSquadMember: Old Friend, mm=9, squadCount=2
91.0 Net [Info]: AddSquadMember: Tenno\ue000, mm=1, squadCount=1
92.0 Net [Info]: AddSquadMember: Some One\ue000, mm=2, squadCount=2
93.0 Net [Info]: AddSquadMember: Gone, mm=3, squadCount=3
94.0 Net [Info]: RemoveSquadMember: Gone has been removed from the squad , squadCount=2
100.0 Script [Info]: ThemedSquadOverlay.lua: Cached mission name=Deep Archimedea (Deimos) (SolNode715)
105.0 Sys [Info]: Client loaded {"name":"SolNode1"} with MissionInfo:
{
    "missionType" : "MT_DEFENSE",
    "faction" : "FC_MITW",
    "missionReward" : {
        "credits" : 0
    },
    "minEnemyLevel" : 375,
    "maxEnemyLevel" : 400
}
106.0 Game [Info]: OnStateStarted, mission type=MT_DEFENSE
107.0 Game [Info]: Tenno\ue000 - new avatar: TennoAvatar12
108.0 Script [Info]: LaunchAction.lua: Starting grapple for: TennoAvatar13 with suit: MagPrime, from here
109.0 Script [Info]: LaunchAction.lua: Starting grapple for: TennoAvatar12 with suit: NovaPrime, from here
120.0 Net [Info]: AddSquadMember: Late, mm=4, squadCount=3
126.0 Game [Info]: Some One\ue000 was downed by 10 / 9 damage from a Butcher using a SawMeleeWeapon
127.0 Game [Info]: Wyrm Prime was downed by 10 / 9 damage from a Butcher using a SawMeleeWeapon
136.0 Game [Info]: Tenno\ue000 was downed by 10 / 9 damage from a Butcher using a SawMeleeWeapon
200.0 Sys [Info]: Client loaded {"name":"SolNode2"} with MissionInfo:
{
    "missionType" : "MT_ALCHEMY",
    "faction" : "FC_MITW",
    "minEnemyLevel" : 375,
    "maxEnemyLevel" : 400
}
206.0 Game [Info]: OnStateStarted, mission type=MT_ALCHEMY
207.0 Game [Info]: OnStateStarted, mission type=MT_ALCHEMY
300.0 Script [Info]: Background.lua: return to ship: initial sync"""
        mission = run(HEADER, text)[-1]
        self.assertEqual(mission.details(), {
            "mates": ["Some One", "Late"], "mates_down": 1, "frame": "NovaPrime", "downs": [30],
            "stages": [[0, "MT_DEFENSE", "FC_MITW", 375, 400], [100, "MT_ALCHEMY", "FC_MITW", 375, 400]]})

    def test_the_score_screen(self):
        found = run(HEADER, "13.0 Sys [Info]: Logged in Tenno\ue000", "20.0 Script [Info]: EndOfMatch.lua: Initialize",
                    "21.0 Script [Info]: Background.lua: Cached mission name=Hepit (Void) (SolNode401)",
                    "22.0 Net [Info]: AddSquadMember: Friend, mm=2, squadCount=2", "23.0 Game [Info]: OnStateStarted, mission type=MT_CAPTURE",
                    "60.0 Script [Info]: EndOfMatch.lua: Initialize", "61.0 Script [Info]: EndOfMatch.lua: Mission Succeeded",
                    "62.0 Script [Info]: EndOfMatch.lua: DbUpdateComplete", "63.0 Game [Info]: return to ship: initial sync")
        screens = [e for e in found if isinstance(e, ScoreScreen)]
        self.assertEqual([(s.names, s.node) for s in screens], [(["Tenno"], ""), (["Tenno", "Friend"], "SolNode401")])
        self.assertEqual((screens[0].started, screens[1].started), (0, found[-1].started))

    def test_a_new_host_goes_on_with_the_same_mission(self):
        first = """\
13.0 Sys [Info]: Logged in Tenno
90.0 Net [Info]: AddSquadMember: Friend, mm=2, squadCount=2
100.0 Script [Info]: ThemedSquadOverlay.lua: Cached mission name=Fortuna (Venus) (SolarisUnitedHub1)
110.0 Game [Info]: OnStateStarted, mission type=MT_LANDSCAPE
200.0 Script [Info]: EndOfMatch.lua: Mission Succeeded"""
        moved = """\
300.0 Script [Info]: ThemedSquadOverlay.lua: Cached mission name=Orb Vallis (Venus) (SolNode129)
301.0 Net [Info]: MatchingService::SetSquadMigrating(1)
301.1 Net [Info]: MatchingService::SetSquadMigrating(0)
301.2 Net [Info]: MatchingService::HostSquadSession
301.3 Script [Info]: ThemedSquadOverlay.lua: Cached mission name=Orb Vallis (Venus) (SolNode129)
305.0 Game [Info]: OnStateStarted, mission type=MT_LANDSCAPE"""
        done = "400.0 Script [Info]: EndOfMatch.lua: Mission Succeeded\n401.0 Script [Info]: EndOfMatch.lua: DbUpdateComplete"
        back = "500.0 Script [Info]: Background.lua: return to ship: initial sync"
        *_, screen, mission = run(HEADER, first, moved, done, back)
        self.assertEqual((mission.name, mission.result, mission.seconds, mission.mates), ("Fortuna (Venus)", "done", 290, ["Friend"]))
        self.assertEqual((screen.started, screen.mission), (mission.started, "Fortuna (Venus)"))
        # The round finished before the move says nothing about how it ended.
        missions = [e for e in run(HEADER, first, moved, back) if isinstance(e, Mission)]
        self.assertEqual([(m.result, m.seconds) for m in missions], [("left", 390)])
        # A move on the way to the ship has nothing to do with the next mission.
        missions = [e for e in run(HEADER, first, moved.split("\n", 2)[1], back, moved.replace("SetSquad", "").replace("\n30", "\n50"))
                    if isinstance(e, Mission)]
        self.assertEqual([(m.result, m.seconds) for m in missions], [("done", 90)])

    def test_changes_of_host_are_counted_once(self):
        def changes(text):
            started, *found = run(HEADER, text)
            return [(round(e.time - started.time), e.who) for e in found if isinstance(e, Trouble)]

        # What each looks like in the game's log: as the new host, as someone who follows, and before a mission.
        self.assertEqual(changes("""\
100.0 Net [Info]: MatchingService::SetSquadMigrating(1)
100.0 Game [Info]: HOST MIGRATION: local client Tenno selected as the new host
100.0 Net [Info]: MatchingService::SetSquadMigrating(1)
101.0 Net [Info]: MatchingService::SetSquadMigrating(0)
200.0 Net [Info]: MatchingService::SetSquadMigrating(1)
200.1 Net [Info]: MatchingService::SetSquadMigrating(0)
300.0 Game [Info]: ClientImpl::InitializeSquadMigration(new host: 1, in gameplay:0)
300.0 Net [Info]: MatchingService::SetSquadMigrating(1)"""), [(100, ""), (200, ""), (300, SELF)])
        # After a bounty everybody gets a hub to themselves.
        self.assertEqual(changes("""\
100.0 Script [Info]: EidolonMP.lua: EIDOLONMP: ForceSeamlessHostMigration
100.0 Net [Info]: MatchingService::SetSquadMigrating(1)
100.1 Net [Info]: MatchingService::SetSquadMigrating(0)"""), [])

    def test_garbled_lines(self):
        self.assertEqual(run(".3913.338 Sys [Info]: SyncOnInventoryResults, body size=1", "\x00\xff return to ship: initial sync"), [])
        self.assertEqual([e for e in run(HEADER, "1.0 Sys [Info]: OnInventoryResults, body size=") if isinstance(e, Sync)][0].size, 0)


if __name__ == "__main__":
    unittest.main()
