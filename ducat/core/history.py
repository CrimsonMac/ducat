"""Missions, sessions and connection trouble, kept in a small database."""

import json
import sqlite3

from ..game.log import GameStarted, LogParser, Mission, Trouble, read_log
from ..paths import DATA_DIR

SCHEMA = """
CREATE TABLE IF NOT EXISTS missions (
    started INTEGER, node TEXT, name TEXT, kind TEXT, tier TEXT, steel INTEGER,
    ended INTEGER, result TEXT, rewards TEXT, deaths TEXT, gains TEXT DEFAULT '{}',
    host TEXT, squad INTEGER, details TEXT, earned TEXT, score TEXT,
    PRIMARY KEY (started, node)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS sessions (started INTEGER PRIMARY KEY, ended INTEGER);
CREATE TABLE IF NOT EXISTS troubles (
    time INTEGER, kind TEXT, who TEXT, node TEXT, mission TEXT,
    PRIMARY KEY (time, kind, who)
) WITHOUT ROWID;
"""
# Missing in databases of older versions: two since 0.3, two since 0.8, one since 0.9
ADDED = (("host", "TEXT"), ("squad", "INTEGER"), ("details", "TEXT"), ("earned", "TEXT"),
         ("score", "TEXT"))


class History:
    def __init__(self, path=None):
        path = path or DATA_DIR / "missions.db"
        if path != ":memory:":
            path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        known = {row["name"] for row in self.db.execute("PRAGMA table_info(missions)")}
        for name, kind in ADDED:
            if name not in known:
                self.db.execute(f"ALTER TABLE missions ADD COLUMN {name} {kind}")

    def _missions(self):
        return self.db.execute("SELECT COUNT(*) FROM missions").fetchone()[0]

    def add(self, missions):
        """Store missions. One that is known already is replaced only by a longer record of it, which
        happens with logs copied halfway, or by one with details it lacks. Returns how many are new."""
        before = self._missions()
        with self.db:
            self.db.executemany(
                "INSERT INTO missions (started, node, name, kind, tier, steel, ended, result, rewards, deaths, host, squad,"
                " details) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT (started, node) DO UPDATE SET"
                " ended = excluded.ended, result = excluded.result, rewards = excluded.rewards,"
                " deaths = excluded.deaths, host = excluded.host, squad = excluded.squad, details = excluded.details"
                " WHERE excluded.ended > ended OR (excluded.ended = ended AND (host IS NULL OR details IS NULL))",
                [(int(m.started), m.node, m.name, m.kind, m.tier, int(m.steel_path), int(m.ended), m.result,
                  json.dumps(m.rewards), json.dumps([[d.source, d.level, d.damage] for d in m.deaths]),
                  m.host, m.squad, json.dumps(m.details()))
                 for m in missions])
            added = self._missions() - before
            for m in missions:
                self._take_in(m)
        return added

    def _take_in(self, mission):
        """Versions before 0.9.2 stored what came after a change of host as a mission of its own."""
        for part in self.db.execute("SELECT * FROM missions WHERE started > ? AND started < ?",
                                    (int(mission.started), int(mission.ended))).fetchall():
            for column in ("gains", "earned", "score"):
                if part[column] not in (None, "{}"):
                    self.db.execute(f"UPDATE missions SET {column} = ? WHERE started = ? AND node = ?"
                                    f" AND COALESCE({column}, '{{}}') = '{{}}'",
                                    (part[column], int(mission.started), mission.node))
            self.db.execute("DELETE FROM missions WHERE started = ? AND node = ?", (part["started"], part["node"]))

    def record(self, events):
        """Store everything worth keeping from the log. Returns how many missions are new."""
        with self.db:
            self.db.executemany("INSERT OR IGNORE INTO troubles VALUES (?,?,?,?,?)",
                                [(int(e.time), e.kind, e.who, e.node, e.mission)
                                 for e in events if isinstance(e, Trouble)])
            self.db.executemany("INSERT OR IGNORE INTO sessions VALUES (?,?)",
                                [(int(e.time), int(e.time)) for e in events if isinstance(e, GameStarted) and e.time])
        return self.add([e for e in events if isinstance(e, Mission)])

    def touch(self, started, now):
        """The session that began then was still going now."""
        if started:
            with self.db:
                self.db.execute("UPDATE sessions SET ended = MAX(ended, ?) WHERE started = ?", (int(now), int(started)))

    def set_gains(self, after, until, gains, earned=None):
        """Credit what appeared between two inventories to the last mission between them.

        earned: affinity, credits and endo; the number of missions they come from is added."""
        row = self.db.execute(
            "SELECT started, node FROM missions WHERE ended > ? AND ended <= ? ORDER BY ended DESC LIMIT 1",
            (int(after), int(until) + 1)).fetchone()
        if not row:
            return False
        count = self.db.execute("SELECT COUNT(*) FROM missions WHERE ended > ? AND ended <= ?",
                                (int(after), int(until) + 1)).fetchone()[0]
        with self.db:
            self.db.execute("UPDATE missions SET gains = ?, earned = ? WHERE started = ? AND node = ?",
                            (json.dumps(gains), json.dumps({**(earned or {}), "missions": count}), row["started"], row["node"]))
        return True

    def set_score(self, started, node, score):
        """Store what the score screen said. False when the mission is not in the history (yet)."""
        with self.db:
            return self.db.execute("UPDATE missions SET score = ? WHERE started = ? AND node = ?",
                                   (json.dumps(score), int(started), node)).rowcount > 0

    def import_logs(self, paths):
        """Add what saved logs contain. Returns how many missions are new."""
        added = 0
        for path in paths:
            parser = LogParser()
            events = [e for line in read_log(path).split(b"\n") for e in parser.feed(line)] + parser.close()
            added += self.record(events)
            self.touch(parser.epoch, parser.now)
        return added

    def close(self):
        self.db.close()

    def recent(self, limit=5000):
        rows = self.db.execute("SELECT * FROM missions ORDER BY started DESC LIMIT ?", (limit,)).fetchall()
        return [{**dict(r), "rewards": json.loads(r["rewards"]), "deaths": json.loads(r["deaths"]),
                 "gains": json.loads(r["gains"]), "details": json.loads(r["details"] or "{}"),
                 "earned": json.loads(r["earned"] or "{}"), "score": json.loads(r["score"] or "{}")} for r in rows]

    def sessions(self):
        return [dict(r) for r in self.db.execute("SELECT * FROM sessions ORDER BY started DESC")]

    def troubles(self):
        return [dict(r) for r in self.db.execute("SELECT * FROM troubles ORDER BY time")]
