"""Follow EE.log and turn it into the few events Ducat cares about.

The game starts a new log at every launch and stamps lines with seconds since
then; the header gives the wall-clock time those seconds count from.
"""

import calendar
import gzip
import os
import re
import time
import zlib
from dataclasses import dataclass, field
from pathlib import Path

# Cheap filter: a log grows to 100,000 lines and only a few hundred matter.
INTERESTING = re.compile(
    rb"\[UTC: |Logged in |OnInventoryResults, body size|Mission name:|Cached mission name="
    rb"|Set squad mission|Client loaded \{|OnStateStarted, mission type|gets reward /"
    rb"| was downed by |EndOfMatch\.lua: (?:Mission |Initialize|DbUpdateComplete)|return to ship: initial sync"
    rb"|UpdateSquadConnection: connection to |JoinSquadSessionCallback|MatchingService::HostSquadSession"
    rb"|InitializeSquadMigration|SetSquadMigrating\(1\)|ForceSeamlessHostMigration|AddSquadMember: |RemoveSquadMember: "
    rb"|with MissionInfo:|OnAgentCreated |MISSION_REWARD_CREDITS|persistent enemy| - new avatar: Tenno| with suit: "
    rb"|\]: /Lotus/Powersuits/\w+/\w+\s*$"
)
LINE = re.compile(r"(\d+\.\d+) \w+ \[\w+\]: (.*)", re.S)
STARTED = re.compile(r"\[UTC: \w+ (\w+ +\d+ [\d:]+ \d{4})\]")
CACHED = re.compile(r"Cached mission name=(.*) \((\w*)\)\s*$")
TIER = re.compile(r'"voidTier"\s*:\s*"(VoidT\d)"')
JOINED = re.compile(r"host name=(.+?)\s*$")
TIMED_OUT = re.compile(r"connection to (.+?) timed out")
SQUAD = re.compile(r"squadCount=(\d+)")
MEMBER = re.compile(r"SquadMember: (.+?),? (?:mm=|has )")
# The settings of a mission span many lines without a time, as JSON or in a form of the game's own.
SETTING = re.compile(rb'\s+"?(missionType|faction|minEnemyLevel|maxEnemyLevel)"?\s*[:=]\s*"?(\w+)')
SPAWNED = re.compile(r" Spawned (\d+)")
SUIT = re.compile(r"for: (\w+) with suit: (\w+)")
NOT_A_FRAME = re.compile(r"/(Operator|PowersuitAbilities|Archwing|EntratiMech)/|Card$|Augment|Passive|Trigger|Upgrade")
RESET = 20  # the count of enemies falls by a few when some are taken back, and to 0 when an area is left
SELF = "*"  # stands for the player as host
ICONS = re.compile("[\ue000-\uf8ff]")  # the game puts platform icons behind player names
FISSURE = re.compile(r" - (Lith|Meso|Neo|Axi|Requiem|Omnia) Fissure$")
TIERS = {"Lith": "VoidT1", "Meso": "VoidT2", "Neo": "VoidT3", "Axi": "VoidT4", "Requiem": "VoidT5", "Omnia": "VoidT6"}
DOWNED = re.compile(
    r"(?P<who>.+?) was downed by (?P<damage>[\d,]+)(?: / [\d,]+)? damage"
    r"(?: from (?:an? )?(?:level (?P<level>\d+) )?(?P<source>.+?))?(?: using an? (?P<weapon>\S+))?\s*$"
)


SAME_MOVE = 10  # seconds in which several lines are about one change of host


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
    host: str = ""  # a name, SELF, or "" when the log does not say
    squad: int = 0  # most players at once
    mates: list = field(default_factory=list)  # names of the others
    mates_down: int = 0
    stages: list = field(default_factory=list)  # [seconds from the start, kind, faction, lowest level, highest level]
    enemies: int = 0  # how many appeared; only a host's log says
    hunters: list = field(default_factory=list)  # [came, was killed, or 0] in seconds: the Stalker or an Acolyte
    credits: int = 0  # for completing it
    frame: str = ""  # last part of the Warframe's internal name, when the log says

    @property
    def seconds(self):
        return max(0.0, self.ended - self.started)

    def details(self):
        """What is known beyond the basics."""
        found = {name: getattr(self, name) for name in ("mates", "mates_down", "stages", "enemies", "hunters", "credits", "frame")}
        found["downs"] = [int(death.time - self.started) for death in self.deaths]
        return {name: value for name, value in found.items() if value}


@dataclass
class Sync:
    """The game received a fresh copy of the inventory."""

    time: float
    size: int


@dataclass
class ScoreScreen:
    """The score screen opened: at the end of a mission, or later from the menu, when "started" is 0."""

    time: float
    names: list  # who can be on it, the player first
    started: float = 0.0
    node: str = ""
    mission: str = ""


@dataclass
class GameStarted:
    time: float


@dataclass
class Trouble:
    """The connection to someone in the squad broke, or the squad moved to another host."""

    time: float
    kind: str  # host, member, migration
    who: str = ""
    node: str = ""
    mission: str = ""


def item_path(path):
    """Store paths name the same item with an extra folder."""
    return path.strip().replace("/Lotus/StoreItems/", "/Lotus/", 1)


def is_arbitration(name):
    return " - Arbitration" in name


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
        self.host = ""
        self.squad = 0
        self.members = []
        self.settings = None  # of the mission that is loading
        self._in_settings = False
        self._suits = []  # Warframes loaded for the next mission
        self._avatars = set()  # the player's own
        self._spawned = 0
        self._moving = False  # the squad is moving to another host in the middle of the mission
        self._moved = self._parted = float("-inf")  # when it last did, and when everyone last went their own way

    def feed(self, raw):
        """Events from one raw log line."""
        if self._in_settings:
            if raw[:1].isdigit():
                self._in_settings = False
            elif found := SETTING.match(raw):
                self.settings.setdefault(found[1].decode(), found[2].decode())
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
            if "with MissionInfo:" in text:
                self.settings, self._in_settings = {}, True
        elif "Cached mission name=" in text:
            found = CACHED.search(text)
            self.pending, self.settings, self._suits = None, None, []
            if found and not is_place(found[2], found[1]):
                name, steel, _ = found[1].partition(" - THE STEEL PATH")
                fissure = FISSURE.search(name)
                tier = TIERS[fissure[1]] if fissure else ""
                self.pending = Mission(FISSURE.sub("", name), found[2], tier, steel_path=bool(steel))
        elif "JoinSquadSessionCallback" in text:
            found = JOINED.search(text)
            self.host = found[1] if found else ""
        elif "HostSquadSession" in text:
            self.host = SELF
        elif "with MissionInfo:" in text:
            self.settings, self._in_settings = {}, True
        elif text.startswith("/Lotus/Powersuits/"):
            if not NOT_A_FRAME.search(text.strip()):
                self._suits.append(text.strip().rpartition("/")[2])
        elif " - new avatar: " in text:
            who, _, avatar = text.strip().partition(" - new avatar: ")
            if who == self.player:
                self._avatars.add(avatar)
        elif "SquadMember: " in text:
            self._count(text)
        elif "ForceSeamlessHostMigration" in text:
            self._parted = now
        elif "SetSquadMigrating" in text:
            # After a bounty everyone gets a copy of the hub to themselves, which is no change of host.
            if now - self._parted > 1:
                self._moving = bool(self.active)
                return self._new_host(now, "")
        elif "InitializeSquadMigration" in text:  # comes first, but only in some cases
            self.host = SELF if "new host: 1" in text else ""
            return self._new_host(now, self.host)
        elif "UpdateSquadConnection" in text:
            return self._timed_out(now, text)
        elif "OnStateStarted, mission type" in text:
            return self._begin(now, text.rpartition("=")[2].strip())
        elif self.active:
            return self._during(now, text)
        elif "EndOfMatch.lua: Initialize" in text:
            return [ScoreScreen(now, [self.player])]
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
        self.pending, self.host, self.squad, self.members = None, "", 0, []
        self.settings, self._in_settings, self._suits, self._avatars = None, False, [], set()
        return events + [GameStarted(self.epoch)]

    def _count(self, text):
        found = SQUAD.search(text)
        if found:
            self.squad = int(found[1])
            if self.active:
                self.active.squad = max(self.active.squad, self.squad)
        name = MEMBER.search(text)
        if name:
            if self.squad == 1 and "AddSquadMember" in text:
                self.members = []  # a new squad
            if "AddSquadMember" in text and name[1] not in self.members:
                self.members.append(name[1])
            elif "RemoveSquadMember" in text and name[1] in self.members:
                self.members.remove(name[1])
            self._know_mates()

    def _know_mates(self):
        if self.active:
            self.active.mates += [name for name in self.members if name != self.player and name not in self.active.mates]

    def _trouble(self, now, kind, who):
        place = self.active or Mission("")
        return Trouble(now, kind, who, place.node, place.name)

    def _new_host(self, now, who):
        again, self._moved = now - self._moved < SAME_MOVE, now
        return [] if again else [self._trouble(now, "migration", who)]

    def _timed_out(self, now, text):
        found = TIMED_OUT.search(text)
        if not found:
            return []
        if found[1] != "host":
            return [self._trouble(now, "member", found[1])]
        if self.active and not self.active.result:
            self.active.result, self.active.ended = "disconnected", now
        return [self._trouble(now, "host", self.host)]

    def _begin(self, now, kind):
        if self.active:
            # A new host starts the same mission again, sometimes after naming it once more. It goes on, so what
            # looked like its end was only a round of it, or the old host going away.
            if self._moving:
                self.pending, self._moving = None, False
                self.active.result, self.active.ended = "", 0.0
            # Some have several stages; keep counting them as one.
            if self.pending is None:
                self._stage(now, kind)
                return []
            events = self._finish("left")
        else:
            events = []
        if self.pending:
            self.active, self.pending = self.pending, None
            self.active.kind, self.active.started = kind, now
            self.active.host, self.active.squad = self.host, max(1, self.squad)
            self._avatars, self._spawned = set(), 0
            if self.squad <= 1 and len(set(self._suits)) == 1:
                self.active.frame = self._suits[0]  # in a squad there is no telling whose it is
            self._know_mates()
            self._stage(now, kind)
        return events

    def _stage(self, now, kind):
        info, self.settings = self.settings, None
        if not info:
            return
        low, high = (int(info.get(key, 0)) for key in ("minEnemyLevel", "maxEnemyLevel"))
        stage = [info.get("missionType", kind), info.get("faction", ""), low, high]
        if not self.active.stages or self.active.stages[-1][1:] != stage:
            self.active.stages.append([int(now - self.active.started), *stage])

    def _count_enemies(self, text):
        """The game counts up for as long as an area is loaded."""
        found = SPAWNED.search(text)
        count = int(found[1]) if found else 0
        if count < self._spawned - RESET:
            self._spawned = 0
        self.active.enemies += max(0, count - self._spawned)
        self._spawned = max(self._spawned, count)

    def _during(self, now, text):
        mission = self.active
        if "OnAgentCreated " in text:
            self._count_enemies(text)
        elif "gets reward /" in text:
            mission.rewards.append(item_path(text.rpartition("gets reward ")[2]))
        elif " was downed by " in text:
            found = DOWNED.match(text)
            if found and found["who"] == self.player:
                mission.deaths.append(Death(
                    now, int(found["damage"].replace(",", "")),
                    found["source"] or "", int(found["level"] or 0)))
            elif found and found["who"] in mission.mates:
                mission.mates_down += 1
        elif "MISSION_REWARD_CREDITS" in text:
            mission.credits += int(re.sub(r"\D", "", text.rpartition(":")[2]) or 0)
        elif "persistent enemy" in text:
            if "spawned" in text:
                mission.hunters.append([int(now - mission.started), 0])
            elif "killed" in text and mission.hunters:
                mission.hunters[-1][1] = int(now - mission.started)
        elif " with suit: " in text:
            found = SUIT.search(text)
            if found and found[1] in self._avatars:
                mission.frame = mission.frame or found[2]
        elif "EndOfMatch.lua: Mission " in text:
            mission.result = "done" if "Succeeded" in text else "failed"
            mission.ended = now
        elif "EndOfMatch.lua: DbUpdateComplete" in text:
            return [ScoreScreen(now, [self.player, *mission.mates], mission.started, mission.node, mission.name)]
        elif "return to ship" in text:
            return self._finish(mission.result or "left")
        return []

    def _finish(self, result):
        mission, self.active, self._moving = self.active, None, False
        mission.result = mission.result or result
        mission.ended = mission.ended or self.now
        return [mission]


def read_log(path):
    """A whole log as bytes, also a compressed one that was cut off while being written."""
    if Path(path).suffix != ".gz":
        return Path(path).read_bytes()
    parts = []
    with gzip.open(path) as f:
        try:
            while part := f.read(1 << 20):
                parts.append(part)
        except (EOFError, gzip.BadGzipFile, zlib.error):
            pass
    return b"".join(parts)


class LogTail:
    """Reads what was added to a log since the last call."""

    def __init__(self, path):
        self.path = path
        self.offset = 0
        self.inode = None
        self.rest = b""
        self.restarted = False  # the last call began again at the top

    def lines(self):
        return self.split(self.read())

    def read(self):
        """The raw bytes added since the last call."""
        try:
            with open(self.path, "rb") as f:
                info = os.fstat(f.fileno())
                # The game empties the log at launch and may take a while to write the first line.
                self.restarted = info.st_ino != self.inode or info.st_size < self.offset or not self.offset
                if self.restarted:
                    self.inode, self.offset, self.rest = info.st_ino, 0, b""
                f.seek(self.offset)
                data = f.read()
        except OSError:
            self.restarted = False
            return b""
        self.offset += len(data)
        return data

    def split(self, data):
        """Complete lines; the start of the next one is held back."""
        *lines, self.rest = (self.rest + data).split(b"\n")
        return lines
