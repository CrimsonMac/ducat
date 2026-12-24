"""Mission records with names, and what they add up to."""

import time
from collections import Counter
from dataclasses import dataclass, field

from ..data.world import ERAS
from ..game.log import SELF
from . import advice

WEEK = 7 * 86400


def place(name):
    """Places the export does not know are logged as "SURVIVAL (Fornax)"; the type is shown elsewhere."""
    kind, _, rest = name.partition(" (")
    return rest.partition(")")[0] or (kind.title() if kind.isupper() else kind)


def title(node, name, catalog):
    known, planet, _ = catalog.node(node) if node else ("", "", "")
    return f"{known}, {planet}" if known and planet else place(name)


def describe(rows, catalog, prices):
    """Add title, kind_name, type, seconds and value to rows of the history."""
    for m in rows:
        kind = catalog.kinds.get(m["kind"]) or catalog.node(m["node"], m["kind"])[2]
        m["title"] = title(m["node"], m["name"], catalog)
        m["kind_name"] = kind or "Unknown"
        m["type"] = ", ".join(x for x in (kind, ERAS.get(m["tier"]), "Steel Path" if m["steel"] else "") if x)
        m["seconds"] = max(0, m["ended"] - m["started"])
        m["value"] = sum(advice.fair_price(prices, catalog.price_name(path)) for path in m["rewards"])
    return rows


@dataclass
class Total:
    """Some missions, added up."""

    name: str
    key: object = None
    missions: int = 0
    done: int = 0
    seconds: int = 0
    relic_seconds: int = 0
    value: float = 0
    downs: int = 0

    def add(self, m):
        self.missions += 1
        self.done += m["result"] == "done"
        self.seconds += m["seconds"]
        self.relic_seconds += m["seconds"] if m["rewards"] else 0
        self.value += m["value"]
        self.downs += len(m["deaths"])

    @property
    def average(self):
        return self.seconds / self.missions if self.missions else 0

    @property
    def per_hour(self):
        """Platinum of relic rewards for an hour of missions that gave one."""
        return self.value / self.relic_seconds * 3600 if self.relic_seconds >= 600 else 0


def totals(rows, key, name):
    found = {}
    for m in rows:
        k = key(m)
        found.setdefault(k, Total(name(k), k)).add(m)
    return list(found.values())


def by_type(rows):
    return totals(rows, lambda m: m["kind_name"], str)


def monday(stamp):
    """Start of that week in local time."""
    t = time.localtime(stamp)
    return time.mktime((t.tm_year, t.tm_mon, t.tm_mday - t.tm_wday, 0, 0, 0, 0, 0, -1))


def by_week(rows, name):
    return sorted(totals(rows, lambda m: monday(m["started"]), name), key=lambda t: -t.key)


def downs(rows):
    """[(who, times, highest level, hardest last hit)], most often first."""
    found = {}
    for m in rows:
        for source, level, damage in m["deaths"]:
            who = "The surroundings" if not source or source.startswith("/") else source
            times, top, most = found.get(who, (0, 0, 0))
            found[who] = (times + 1, max(top, level), max(most, damage))
    return sorted(((who, *rest) for who, rest in found.items()), key=lambda d: -d[1])


def rewards(rows):
    return Counter(path for m in rows for path in m["rewards"]).most_common()


@dataclass
class Session:
    started: int
    ended: int
    missions: list = field(default_factory=list)
    troubles: list = field(default_factory=list)

    def count(self, kind):
        return sum(t["kind"] == kind for t in self.troubles)


def sessions(rows, missions, troubles):
    """Every launch of the game with what happened in it, newest first."""
    found = [Session(r["started"], r["ended"]) for r in rows]
    for name, stamp, entries in (("missions", "started", missions), ("troubles", "time", troubles)):
        for entry in entries:
            owner = next((s for s in found if s.started <= entry[stamp]), None)
            if owner:
                getattr(owner, name).append(entry)
                owner.ended = max(owner.ended, entry.get("ended", entry[stamp]))
    return found


def by_host(missions, troubles):
    """[(host, missions, times the connection to them was lost)] for missions someone else hosted."""
    played = Counter(m["host"] for m in missions if m["host"] and m["host"] != SELF)
    lost = Counter(t["who"] for t in troubles if t["kind"] == "host")
    names = played.keys() | lost.keys()
    return sorted(((n, played[n], lost[n]) for n in names), key=lambda h: (-h[2], -h[1], h[0]))
