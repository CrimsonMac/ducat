"""Mission records with names, and what they add up to."""

import time
from collections import Counter
from dataclasses import dataclass, field

from ..data.world import ERAS
from ..game.log import SELF
from . import advice

WEEK = 7 * 86400
FACTIONS = {"FC_INFESTATION": "Infested", "FC_MITW": "Murmur", "FC_TAU_SENTIENT": "Sentient"}
# Those that go on for as long as the squad stays
ENDLESS = ("MT_SURVIVAL", "MT_DEFENSE", "MT_ARTIFACT", "MT_EXCAVATE", "MT_TERRITORY", "MT_VOID_CASCADE", "MT_CORRUPTION",
           "MT_ALCHEMY", "MT_ENDLESS_CAPTURE", "MT_ENDLESS_EXTERMINATION", "MT_ENDLESS_DUVIRI", "MT_LANDSCAPE")
MIXED = ("MT_ENDLESS_EXTERMINATION", "MT_ENDLESS_DUVIRI")  # the log names one faction, but they change


def place(name, kind=""):
    """Places the export does not know are logged as "Ooid (Perita)", or as "SURVIVAL (Fornax)" when they have no
    name. The type of mission is shown elsewhere."""
    own, _, rest = name.partition(" (")
    own, planet = own.strip(), rest.partition(")")[0]
    if not planet:
        return own.title() if own.isupper() else own
    return planet if own.isupper() or own.casefold() == kind.casefold() else f"{own}, {planet}"


def title(node, name, catalog, kind=""):
    known, planet, _ = catalog.node(node) if node else ("", "", "")
    return f"{known}, {planet}" if known and planet else place(name, kind)


def occasion(name):
    """What a mission was part of: "Sortie", "Arbitration", "Alert", the name of a bounty."""
    extra = name.rpartition(") - ")[2] if ") - " in name else ""
    return extra.title() if extra.isupper() else extra


def faction(code):
    return FACTIONS.get(code) or code.removeprefix("FC_").replace("_", " ").title()


def levels(low, high):
    return f"{low}–{high}" if low != high else str(low)


@dataclass
class Stage:
    name: str
    enemies: str  # "Grineer, level 50–60", as far as it is known
    at: int  # seconds after the mission began
    seconds: int


def stages(m, catalog):
    found = m["details"].get("stages", ())
    ends = [stage[0] for stage in found[1:]] + [m["seconds"]]
    result = []
    for (at, kind, side, low, high), end in zip(found, ends):
        enemies = [faction(side)] if side and kind not in MIXED else []
        enemies += [f"level {levels(low, high)}"] if high else []
        result.append(Stage(catalog.kinds.get(kind) or catalog.node("", kind)[2], ", ".join(enemies), at, max(0, end - at)))
    return result


def yourself(m):
    """What the score screen said about the player, or None."""
    score = m["score"]
    return score["players"][score["you"]] if score else None


def same_again(m, rows):
    """Completed missions of this type at the same place, this one included."""
    return [other for other in rows if other["result"] == "done" and all(
        other[key] == m[key] for key in ("node", "name", "kind", "steel", "tier"))]


def describe(rows, catalog, prices):
    """Add title, kind_name, type, level, kills, seconds and value to rows of the history."""
    for m in rows:
        kind = catalog.kinds.get(m["kind"]) or catalog.node(m["node"], m["kind"])[2]
        m["title"] = title(m["node"], m["name"], catalog, kind)
        m["kind_name"] = kind or "Unknown"
        several = len(m["details"].get("stages", ()))
        m["type"] = ", ".join(x for x in (f"{several} stages" if several > 1 else kind, ERAS.get(m["tier"]), "Steel Path" if m["steel"] else "",
                                          occasion(m["name"])) if x)
        m["level"] = max((stage[4] for stage in m["details"].get("stages", ())), default=0)
        you = yourself(m)
        m["kills"] = you["kills"] if you else -1  # not known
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
