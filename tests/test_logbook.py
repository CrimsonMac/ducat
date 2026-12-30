import unittest

from ducat.game.logbook import RULES, TOPICS, Logbook

from .test_log import HEADER

LINES = [
    *HEADER.split("\n"),
    "3.100 Sys [Info]: Logged in Tenno\ue000",
    "4.000 Net [Info]: AddSquadMember: Friend\ue001, mm=abc, squadCount=2",
    "5.000 Script [Info]: ThemedSquadOverlay.lua: Mission name: SURVIVAL (Fornax) - THE STEEL PATH",
    "6.000 Game [Info]: Tenno was downed by 1,250 / 1,249 damage from a level 95 Heavy Gunner using a GunnerRifle",
    "7.000 Script [Info]: ProjectionRewardChoice.lua: ProjectionRewardChoice.lua: local player gets reward "
    "/Lotus/StoreItems/Types/Recipes/BratonPrimeStock",
    "8.000 Sys [Error]: Could not load /Lotus/Sounds/Boom",
    "    second half of the message",
    "9.000 Script [Info]: EndOfMatch.lua: Mission Succeeded",
    "10.000 Sys [Info]: OnInventoryResults, body size=1360000",
    "11.000 Anim [Warning]: a wobble",
]


def book(lines=LINES):
    made = Logbook(lambda path: "Braton Prime Stock" if path.endswith("BratonPrimeStock") else path.rpartition("/")[2])
    made.add(line.encode() for line in lines)
    return made


class LogbookTest(unittest.TestCase):
    def texts(self, made, **wanted):
        return [made.entry(i).text for i in made.find(**wanted)]

    def test_plain_words(self):
        told = self.texts(book(), only="told")
        self.assertTrue(told[0].startswith("Game started, "))
        self.assertEqual(told[1:], [
            "Logged in as Tenno", "Friend joined the squad, 2 players", "Going to Survival (Fornax), Steel Path",
            "Tenno was downed by 1,250 damage from Heavy Gunner, level 95", "Your relic reward: Braton Prime Stock",
            "Mission completed", "Inventory downloaded (1.36 MB)"])

    def test_connection_lines(self):
        made = book([
            "1.0 Net [Info]: JoinSquadSessionCallback. Session id=abc, host name=Friend\ue000",
            "2.0 Sys [Info]: UpdateSquadConnection: connection to host timed out [20.0017]",
            "3.0 Sys [Info]: UpdateSquadConnection: connection to Other timed out [203.0.113.9:4955, 20.0017]",
            "4.0 Game [Info]: ClientImpl::InitializeSquadMigration(new host: 1, in gameplay:0)",
            "5.0 Net [Info]: PrepareForHostMigration",  # also logged when nothing is wrong
            "6.0 Game [Info]: HOST MIGRATION: local client Tenno selected as the new host",
            "7.0 Game [Info]: HOST MIGRATION: local client trying to join new host: Friend"])
        self.assertEqual(self.texts(made, only="told"), [
            "Joined the squad of Friend", "Lost the connection to the host", "Lost the connection to Other",
            "The squad is moving to another host: you", "The new host is you", "The new host is Friend"])

    def test_filters(self):
        made = book()
        self.assertEqual(self.texts(made, topic="Damage"),
                         ["Tenno was downed by 1,250 damage from Heavy Gunner, level 95"])
        self.assertEqual(self.texts(made, only="problems"), ["Could not load Boom", "a wobble"])
        self.assertEqual(self.texts(made, words="WOBBLE"), ["a wobble"])
        # An item can be found by its real name as well as by its path.
        self.assertEqual(len(made.find("braton prime stock")), 1)
        self.assertEqual(len(made.find("bratonprimestock")), 1)
        self.assertEqual(made.find("wobble", topic="Damage"), [])
        self.assertEqual(made.find(start=len(made) - 1), [len(made) - 1])

    def test_loose_lines_belong_to_the_one_above(self):
        made = book()
        self.assertIn("second half", made.entry(made.find("second half")[0]).raw)

    def test_clock(self):
        made = book()
        last = len(made) - 1
        self.assertAlmostEqual(made.clock(last) - made.epoch, 11.0)
        self.assertIsNone(book(["1.000 Sys [Info]: no header"]).clock(0))

    def test_bytes_that_are_not_text(self):
        made = Logbook()
        made.add([b"1.0 Sys [Info]: Logged in \xff\xfe", b"", b"junk"])
        self.assertEqual(len(made), 1)
        self.assertTrue(made.entry(0).text.startswith("Logged in as"))

    def test_rules_are_well_formed(self):
        for rule in RULES:
            self.assertIn(rule.topic, TOPICS)
            self.assertTrue(rule.hints)
            for hint in rule.hints:
                self.assertEqual(hint, hint.lower())


if __name__ == "__main__":
    unittest.main()
