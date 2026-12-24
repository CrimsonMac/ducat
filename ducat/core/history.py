"""Missions played, kept in a small database."""

import json
import sqlite3

from ..game.log import LogParser, LogTail, Mission
from ..paths import DATA_DIR

SCHEMA = """
CREATE TABLE IF NOT EXISTS missions (
    started INTEGER, node TEXT, name TEXT, kind TEXT, tier TEXT, steel INTEGER,
    ended INTEGER, result TEXT, rewards TEXT, deaths TEXT, gains TEXT DEFAULT '{}',
    PRIMARY KEY (started, node)
) WITHOUT ROWID
"""


class History:
    def __init__(self, path=None):
        path = path or DATA_DIR / "missions.db"
        if path != ":memory:":
            path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.execute(SCHEMA)

    def add(self, missions):
        """Store missions; ones already known keep their entry. Returns how many are new."""
        before = self.db.total_changes
        with self.db:
            self.db.executemany(
                "INSERT OR IGNORE INTO missions (started, node, name, kind, tier, steel, ended, result, rewards, deaths)"
                " VALUES (?,?,?,?,?,?,?,?,?,?)",
                [(int(m.started), m.node, m.name, m.kind, m.tier, int(m.steel_path), int(m.ended), m.result,
                  json.dumps(m.rewards), json.dumps([[d.source, d.level, d.damage] for d in m.deaths]))
                 for m in missions])
        return self.db.total_changes - before

    def set_gains(self, after, until, gains):
        """Credit what appeared between two inventories to the last mission between them."""
        row = self.db.execute(
            "SELECT started, node FROM missions WHERE ended > ? AND ended <= ? ORDER BY ended DESC LIMIT 1",
            (int(after), int(until) + 1)).fetchone()
        if not row:
            return False
        with self.db:
            self.db.execute("UPDATE missions SET gains = ? WHERE started = ? AND node = ?",
                            (json.dumps(gains), row["started"], row["node"]))
        return True

    def import_logs(self, paths):
        """Add the missions in saved logs. Returns how many are new."""
        added = 0
        for path in paths:
            parser = LogParser()
            events = [e for line in LogTail(path).lines() for e in parser.feed(line)] + parser.close()
            added += self.add([e for e in events if isinstance(e, Mission)])
        return added

    def close(self):
        self.db.close()

    def recent(self, limit=5000):
        rows = self.db.execute("SELECT * FROM missions ORDER BY started DESC LIMIT ?", (limit,)).fetchall()
        return [{**dict(r), "rewards": json.loads(r["rewards"]), "deaths": json.loads(r["deaths"]),
                 "gains": json.loads(r["gains"])} for r in rows]
