"""What is live in the game right now, from the feed the game itself uses."""

import json
import time
from dataclasses import dataclass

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
class World:
    fissures: list
    baro: tuple = None  # (arrives, leaves, node)

    def open_fissures(self, now=None):
        now = now or time.time()
        return [f for f in self.fissures if f.opens <= now < f.closes]


def stamp(value):
    return int(value["$date"]["$numberLong"]) / 1000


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
    baro = None
    for entry in raw.get("VoidTraders") or ():
        try:
            baro = (stamp(entry["Activation"]), stamp(entry["Expiry"]), entry.get("Node", ""))
            break
        except (KeyError, TypeError, ValueError):
            continue
    return World(fissures, baro)


def load():
    _, body, _ = download(SOURCE)
    return parse(json.loads(body))
