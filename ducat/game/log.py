"""Follow EE.log and turn it into the few events Ducat cares about.

The game starts a new log at every launch and stamps lines with seconds since
then; the header gives the wall-clock time those seconds count from.
"""

import calendar
import os
import re
import time
from dataclasses import dataclass, field

# Cheap filter: a log grows to 100,000 lines and only a few hundred matter.
INTERESTING = re.compile(
    rb"\[UTC: |Logged in |OnInventoryResults, body size|Mission name:|Cached mission name="
    rb"|Set squad mission|Client loaded \{|OnStateStarted, mission type|gets reward /"
    rb"| was downed by |EndOfMatch\.lua: Mission |return to ship: initial sync"
    rb"|connection to host timed out"
)
LINE = re.compile(r"(\d+\.\d+) \w+ \[\w+\]: (.*)", re.S)
STARTED = re.compile(r"\[UTC: \w+ (\w+ +\d+ [\d:]+ \d{4})\]")
CACHED = re.compile(r"Cached mission name=(.*) \((\w*)\)\s*$")
TIER = re.compile(r'"voidTier"\s*:\s*"(VoidT\d)"')
ICONS = re.compile("[\ue000-\uf8ff]")  # the game puts platform icons behind player names
FISSURE = re.compile(r" - (Lith|Meso|Neo|Axi|Requiem|Omnia) Fissure$")
TIERS = {"Lith": "VoidT1", "Meso": "VoidT2", "Neo": "VoidT3", "Axi": "VoidT4", "Requiem": "VoidT5", "Omnia": "VoidT6"}
DOWNED = re.compile(
    r"(?P<who>.+?) was downed by (?P<damage>[\d,]+)(?: / [\d,]+)? damage"
    r"(?: from (?:an? )?(?:level (?P<level>\d+) )?(?P<source>.+?))?(?: using an? (?P<weapon>\S+))?\s*$"
)


@dataclass
class Death:
    time: float
    damage: int
    source: str = ""
    level: int = 0


@dataclass
class Mission:
    name: str
    node: str = ""
    tier: str = ""
    kind: str = ""
    steel_path: bool = False
    started: float = 0.0
    ended: float = 0.0
    result: str = ""  # done, failed, left, disconnected
    rewards: list = field(default_factory=list)
    deaths: list = field(default_factory=list)

    @property
    def seconds(self):
        return max(0.0, self.ended - self.started)


@dataclass
class Sync:
    """The game received a fresh copy of the inventory."""

    time: float
    size: int


@dataclass
class GameStarted:
    time: float


def item_path(path):
    """Store paths name the same item with an extra folder."""
    return path.strip().replace("/Lotus/StoreItems/", "/Lotus/", 1)


def is_place(node, name):
    """Hubs load like missions but are not."""
    return not node or node.endswith("HUB") or "HUB" in node or name in ("Dojo", "Simulacrum")


class LogParser:
    def __init__(self):
        self.epoch = 0.0
        self.player = ""
        self.now = 0.0
        self.pending = None
        self.active = None

    def feed(self, raw):
        """Events from one raw log line."""
        if not INTERESTING.search(raw):
            return []
        match = LINE.match(ICONS.sub("", raw.decode("utf-8", "replace")))
        if not match:
            return []
        text = match[2]
        if "[UTC: " in text:
            return self._header(text, float(match[1]))
        now = self.now = self.epoch + float(match[1])
        if text.startswith("Logged in "):
            self.player = text[10:].strip()
        elif "OnInventoryResults, body size" in text:
            digits = re.sub(r"\D", "", text.rpartition("=")[2])
            return [Sync(now, int(digits or 0))]
        elif "Set squad mission" in text or "Client loaded {" in text:
            tier = TIER.search(text)
            mission = self.pending or self.active
            if tier and mission and not mission.tier:
                mission.tier = tier[1]
        elif "Cached mission name=" in text:
            found = CACHED.search(text)
            self.pending = None
            if found and not is_place(found[2], found[1]):
                name, steel, _ = found[1].partition(" - THE STEEL PATH")
                fissure = FISSURE.search(name)
                tier = TIERS[fissure[1]] if fissure else ""
                self.pending = Mission(FISSURE.sub("", name), found[2], tier, steel_path=bool(steel))
        elif "OnStateStarted, mission type" in text:
            return self._begin(now, text.rpartition("=")[2].strip())
        elif self.active:
            return self._during(now, text)
        return []

    def close(self):
        """What is left when a finished log ends in the middle of a mission."""
        return self._finish("left") if self.active else []

    def _header(self, text, offset):
        found = STARTED.search(text)
        events = self._finish("left") if self.active else []
        if found:
            stamp = " ".join(found[1].split())
            self.epoch = calendar.timegm(time.strptime(stamp, "%b %d %H:%M:%S %Y")) - offset
        self.pending = None
        return events + [GameStarted(self.epoch)]

    def _begin(self, now, kind):
        if self.active:
            # A host migration restarts the same mission; keep counting it as one.
            if self.pending is None:
                return []
            events = self._finish("left")
        else:
            events = []
        if self.pending:
            self.active, self.pending = self.pending, None
            self.active.kind, self.active.started = kind, now
        return events

    def _during(self, now, text):
        mission = self.active
        if "gets reward /" in text:
            mission.rewards.append(item_path(text.rpartition("gets reward ")[2]))
        elif " was downed by " in text:
            found = DOWNED.match(text)
            if found and found["who"] == self.player:
                mission.deaths.append(Death(
                    now, int(found["damage"].replace(",", "")),
                    found["source"] or "", int(found["level"] or 0)))
        elif "EndOfMatch.lua: Mission " in text:
            mission.result = "done" if "Succeeded" in text else "failed"
            mission.ended = now
        elif "connection to host timed out" in text:
            if not mission.result:
                mission.result, mission.ended = "disconnected", now
        elif "return to ship" in text:
            return self._finish(mission.result or "left")
        return []

    def _finish(self, result):
        mission, self.active = self.active, None
        mission.result = mission.result or result
        mission.ended = mission.ended or self.now
        return [mission]


class LogTail:
    """Reads what was added to a log since the last call."""

    def __init__(self, path):
        self.path = path
        self.offset = 0
        self.inode = None
        self.rest = b""
        self.restarted = False  # the last call began again at the top

    def lines(self):
        try:
            with open(self.path, "rb") as f:
                info = os.fstat(f.fileno())
                self.restarted = info.st_ino != self.inode or info.st_size < self.offset
                if self.restarted:
                    self.inode, self.offset, self.rest = info.st_ino, 0, b""
                f.seek(self.offset)
                data = f.read()
        except OSError:
            return []
        self.offset += len(data)
        *lines, self.rest = (self.rest + data).split(b"\n")
        return lines
