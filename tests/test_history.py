import gzip
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path

from ducat.core import missions
from ducat.core.history import History
from ducat.game.log import SELF, Death, Mission, Trouble

from .test_advice import CATALOG, PRICES
from .test_log import HEADER, run

EVENING = """\
10.0 Net [Info]: JoinSquadSessionCallback. Session id=abc, host name=Friend\ue000
10.1 Net [Info]: AddSquadMember: Tenno, mm=1, squadCount=3
20.0 Script [Info]: ThemedSquadOverlay.lua: Cached mission name=Hepit (Void) (SolNode401)
21.0 Game [Info]: OnStateStarted, mission type=MT_CAPTURE
60.0 Sys [Info]: UpdateSquadConnection: connection to host timed out [20.0017]
60.1 Sys [Info]: Host address=203.0.113.9
60.2 Game [Info]: ClientImpl::InitializeSquadMigration(new host: 1, in gameplay:1)
70.0 Script [Info]: Background.lua: return to ship: initial sync
80.0 Sys [Info]: UpdateSquadConnection: connection to Other timed out [203.0.113.9:4955, 20.0017]"""


def mission(started, seconds=600, result="done", **more):
    return Mission("Hepit (Void)", "SolNode401", "", "MT_CAPTURE", False, started, started + seconds, result, **more)


class HistoryTest(unittest.TestCase):
    def setUp(self):
        self.history = History(":memory:")
        self.addCleanup(self.history.close)

    def test_an_evening_with_trouble(self):
        events = run(HEADER, EVENING)
        found = [e for e in events if isinstance(e, Trouble)]
        self.assertEqual([(t.kind, t.who, t.node) for t in found],
                         [("host", "Friend", "SolNode401"), ("migration", SELF, "SolNode401"), ("member", "Other", "")])
        self.assertEqual(self.history.record(events), 1)
        self.assertEqual(self.history.record(events), 0)
        row = self.history.recent()[0]
        self.assertEqual((row["host"], row["squad"], row["result"]), ("Friend", 3, "disconnected"))
        self.assertEqual(len(self.history.troubles()), 3)
        everything = "\n".join(self.history.db.iterdump())
        self.assertNotIn("203.0.113", everything)  # nobody's address is stored

    def test_sessions_get_what_happened_in_them(self):
        self.history.record(run(HEADER, EVENING))
        later = HEADER.replace("11:11:39", "20:00:00")
        self.history.record(run(later))
        newest, first = missions.sessions(self.history.sessions(), self.history.recent(), self.history.troubles())
        self.assertEqual((len(newest.missions), len(newest.troubles)), (0, 0))
        self.assertEqual((len(first.missions), first.count("host"), first.count("migration")), (1, 1, 1))
        self.assertEqual(missions.by_host(self.history.recent(), self.history.troubles()), [("Friend", 1, 1)])

    def test_databases_of_older_versions(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "missions.db"
            old = sqlite3.connect(path)
            old.execute("CREATE TABLE missions (started INTEGER, node TEXT, name TEXT, kind TEXT, tier TEXT, "
                        "steel INTEGER, ended INTEGER, result TEXT, rewards TEXT, deaths TEXT, gains TEXT DEFAULT '{}', "
                        "PRIMARY KEY (started, node)) WITHOUT ROWID")
            old.execute("INSERT INTO missions VALUES (100,'SolNode401','Hepit','MT_CAPTURE','',0,200,'done','[]','[]',"
                        "'{\"a\": 1}')")
            old.commit()
            old.close()
            for _ in range(2):
                history = History(path)
                self.assertIsNone(history.recent()[0]["host"])
                history.close()
            history = History(path)
            # Reading its log again fills in what the older version did not keep.
            self.assertEqual(history.add([mission(100, 100, host="Friend", squad=2)]), 0)
            row = history.recent()[0]
            history.close()
            self.assertEqual((row["host"], row["squad"], row["gains"]), ("Friend", 2, {"a": 1}))

    def test_compressed_logs_can_be_imported(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "EE-1.log.gz"
            path.write_bytes(gzip.compress(f"{HEADER}\n{EVENING}\n".encode()))
            self.assertEqual(self.history.import_logs([path, path]), 1)
        session = self.history.sessions()[0]
        self.assertEqual(session["ended"] - session["started"], 80)

    def test_totals(self):
        now = int(time.time())
        self.history.add([
            mission(now - 9000, 1800, rewards=["volt-bp"], deaths=[Death(1, 500, "Lancer", 30), Death(2, 90, "", 0)]),
            mission(now - 5000, 600, "failed", deaths=[Death(3, 700, "Lancer", 80)])])
        rows = missions.describe(self.history.recent(), CATALOG, PRICES)
        total, = missions.by_type(rows)
        self.assertEqual((total.name, total.missions, total.done, total.seconds, total.downs), ("Capture", 2, 1, 2400, 3))
        self.assertAlmostEqual(total.per_hour, 40)  # 20 platinum in half an hour; the failed one had no relic
        self.assertEqual(missions.downs(rows), [("Lancer", 2, 80, 700), ("The surroundings", 1, 0, 90)])
        self.assertEqual(missions.rewards(rows), [("volt-bp", 1)])
        self.assertEqual(sum(t.missions for t in missions.by_week(rows, str)), 2)
        self.assertEqual(time.localtime(missions.monday(now)).tm_wday, 0)


if __name__ == "__main__":
    unittest.main()
