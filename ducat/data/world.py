"""What is live in the game right now, from the feed the game itself uses."""

import json
import time
from dataclasses import dataclass, field

from .fetch import download

SOURCE = "https://api.warframe.com/cdn/worldState.php"
ERAS = {"VoidT1": "Lith", "VoidT2": "Meso", "VoidT3": "Neo", "VoidT4": "Axi", "VoidT5": "Requiem", "VoidT6": "Omnia"}
OMNIA = ("Lith", "Meso", "Neo", "Axi")


@dataclass
class Fissure:
    era: str
    node: str
    kind: str
    opens: float
    closes: float
    steel_path: bool = False
    storm: bool = False

    def takes(self, era):
        return self.era == era or (self.era == "Omnia" and era in OMNIA)


@dataclass
class Hunt:
    """A sortie or Archon Hunt: three missions in a row."""

    id: str
    ends: float
    missions: list  # [(node, mission type)]


@dataclass
class Act:
    """A Nightwave task."""

    id: str
    path: str
    ends: float
    daily: bool


@dataclass
class World:
    fissures: list
    baro: tuple = None  # (arrives, leaves, node)
    sortie: Hunt = None
    archon: Hunt = None
    acts: list = field(default_factory=list)
    circuit: dict = field(default_factory=dict)  # {"EXC_NORMAL": [names], "EXC_HARD": [names]}
    weekly: list = field(default_factory=list)  # names of other weekly missions that are on
    wares: list = field(default_factory=list)  # what Baro sells while he is here: [(path, ducats, credits)]

    def open_fissures(self, now=None):
        now = now or time.time()
        return [f for f in self.fissures if f.opens <= now < f.closes]


def stamp(value):
    return int(value["$date"]["$numberLong"]) / 1000


def hunts(raw, key, stages, kind="missionType"):
    now = int(raw.get("Time") or time.time())
    for entry in raw.get(key) or ():
        try:
            if stamp(entry["Activation"]) <= now < stamp(entry["Expiry"]):
                return Hunt(entry["_id"]["$oid"], stamp(entry["Expiry"]),
                            [(m.get("node", ""), m.get(kind, "")) for m in entry[stages]])
        except (KeyError, TypeError, ValueError):
            continue
    return None


def nightwave(raw):
    acts = []
    for entry in (raw.get("SeasonInfo") or {}).get("ActiveChallenges") or ():
        try:
            acts.append(Act(entry["_id"]["$oid"], entry["Challenge"], stamp(entry["Expiry"]), bool(entry.get("Daily"))))
        except (KeyError, TypeError, ValueError):
            continue
    return acts


def weekly(raw):
    now, found = int(raw.get("Time") or time.time()), []
    for key, names in (("Conquests", {"CT_LAB": "Deep Archimedea", "CT_HEX": "Temporal Archimedea"}),
                       ("Descents", {None: "The Descendia"})):
        for entry in raw.get(key) or ():
            try:
                name = names.get(entry.get("Type"))
                if name and stamp(entry["Activation"]) <= now < stamp(entry["Expiry"]):
                    found.append(name)
            except (KeyError, TypeError, ValueError):
                continue
    return found


def circuit(raw):
    now = int(raw.get("Time") or time.time())
    for entry in raw.get("EndlessXpSchedule") or ():
        try:
            if stamp(entry["Activation"]) <= now < stamp(entry["Expiry"]):
                return {c["Category"]: list(c["Choices"]) for c in entry["CategoryChoices"]}
        except (KeyError, TypeError, ValueError):
            continue
    return {}


def baro_day(arrives):
    """His visits are known by the day they began."""
    return time.strftime("%Y-%m-%d", time.gmtime(arrives))


def parse(raw):
    fissures = []
    for storm, key, tier in ((False, "ActiveMissions", "Modifier"), (True, "VoidStorms", "ActiveMissionTier")):
        for entry in raw.get(key) or ():
            try:
                era = ERAS.get(entry[tier])
                if era:
                    fissures.append(Fissure(
                        era, entry["Node"], entry.get("MissionType", ""), stamp(entry["Activation"]),
                        stamp(entry["Expiry"]), bool(entry.get("Hard")), storm))
            except (KeyError, TypeError, ValueError):
                continue
    baro, wares = None, []
    for entry in raw.get("VoidTraders") or ():
        try:
            baro = (stamp(entry["Activation"]), stamp(entry["Expiry"]), entry.get("Node", ""))
            wares = [(ware["ItemType"].replace("/Lotus/StoreItems/", "/Lotus/", 1), ware.get("PrimePrice", 0),
                      ware.get("RegularPrice", 0)) for ware in entry.get("Manifest") or ()]
            break
        except (KeyError, TypeError, ValueError):
            continue
    return World(fissures, baro, hunts(raw, "Sorties", "Variants"), hunts(raw, "LiteSorties", "Missions"),
                 nightwave(raw), circuit(raw), weekly(raw), wares)


def load():
    _, body, _ = download(SOURCE)
    return parse(json.loads(body))
