"""Makes EE.log readable: sorts its lines by topic and puts the useful ones in plain words.

To explain another kind of line, add a Rule to RULES. The first rule whose
pattern is found decides the topic; its text function gets the match and returns
the sentence to show, or None to show the line as it is. `hints` are plain words,
in lower case, of which one is in every line the pattern can match. They keep
loading 100,000 lines fast.
"""

import calendar
import re
import time
from dataclasses import dataclass
from typing import Callable

from .log import ICONS, item_path

LINE = re.compile(rb"(\d+\.\d+) (\w+) \[(\w+)\]: ")
SCRIPT = re.compile(r"(\w+)\.lua: (?:\1\.lua: )?")
PATH = re.compile(r"/Lotus/[\w/]+")
STARTED = re.compile(rb"\[UTC: \w+ (\w+ +\d+ [\d:]+ \d{4})\]")

TOPICS = ("Session", "Mission", "Rewards", "Damage", "Squad", "Inventory", "Other")
OTHER = TOPICS.index("Other")
PROBLEM = 1  # flag: warning or error
TOLD = 2  # flag: a rule puts it in plain words


@dataclass(frozen=True)
class Rule:
    topic: str
    hints: tuple
    pattern: str
    text: Callable = None  # (match, name of an item path) -> sentence; None only sorts the line


def _hurt(m, _):
    # The log usually gives no more damage than the health that was left. The number
    # behind the slash is not explained anywhere, so it is only in the full line.
    by = re.match(r" from (?:an? )?(?:level (\d+) )?(.+?)(?: using an? \S+)?\s*$", m["rest"])
    text = f"{m['who']} was {m['how']} by {m['amount']} damage"
    return text + (f" from {by[2]}" + (f", level {by[1]}" if by[1] else "") if by else "")


def _place(m, _):
    name = m[1].strip().replace(" - THE STEEL PATH", ", Steel Path")
    kind, bracket, rest = name.partition(" (")
    return f"Going to {kind.title() if kind.isupper() else kind}{bracket}{rest}" if name else None


def _joined(m, _):
    return f"{m[1].strip()} joined the squad, {m[2]} players" if m[2] != "1" else "New squad"


RULES = (
    Rule("Session", ("current time:",), r"Current time: (.+?) \[UTC", lambda m, _: f"Game started, {m[1]}"),
    Rule("Session", ("logged in ",), r"^Logged in (.+)", lambda m, _: f"Logged in as {m[1].strip()}"),
    Rule("Mission", (": mission name:",), r"ThemedSquadOverlay\.lua: Mission name: (.+)", _place),
    # Relays log a mission type too, so this does not say more than it knows.
    Rule("Mission", ("mission type=",), r"OnStateStarted, mission type=", lambda m, _: "Finished loading"),
    Rule("Mission", (": mission succeeded", ": mission failed"), r"EndOfMatch\.lua: Mission (Succeeded|Failed)",
         lambda m, _: "Mission completed" if m[1] == "Succeeded" else "Mission failed"),
    Rule("Mission", ("return to ship: initial sync",), r"Background\.lua: return to ship: initial sync",
         lambda m, _: "On the ship, or in a relay or dojo"),
    Rule("Rewards", ("gets reward /",), r"local player gets reward (/\S+)",
         lambda m, name: f"Your relic reward: {name(item_path(m[1]))}"),
    Rule("Damage", (" was downed by ", " was killed by "),
         r"^(?P<who>.+?) was (?P<how>downed|killed) by (?P<amount>[\d,]+)(?: / [\d,]+)? damage(?P<rest>.*)",
         _hurt),
    Rule("Squad", ("addsquadmember: ",), r"AddSquadMember: ([^,]+),.*squadCount=(\d+)", _joined),
    Rule("Squad", ("updatesquadconnection: ",), r"UpdateSquadConnection: connection to (.+?) timed out",
         lambda m, _: f"Lost the connection to {'the host' if m[1] == 'host' else m[1]}"),
    Rule("Squad", ("host name=",), r"JoinSquadSessionCallback.*host name=(.+?)\s*$",
         lambda m, _: f"Joined the squad of {m[1]}"),
    Rule("Squad", ("initializesquadmigration",), r"InitializeSquadMigration\(new host: (\d)",
         lambda m, _: "The squad is moving to another host" + (": you" if m[1] == "1" else "")),
    Rule("Squad", ("host migration: local client",),
         r"(?i)host migration: local client (?:.*selected as the new host|trying to join new host: (.+?)\s*$)",
         lambda m, _: f"The new host is {m[1] or 'you'}"),
    Rule("Inventory", ("oninventoryresults, body size",), r"OnInventoryResults, body size=(\d+)",
         lambda m, _: f"Inventory downloaded ({int(m[1]) / 1e6:.2f} MB)"),
    # Sorted, but not worth a sentence.
    Rule("Rewards", ("reward", "projectionscountdown", "voidprojections"), ""),
    Rule("Damage", ("damagepct exceeds", "died of natural causes", "notifydied", "damageonability"), ""),
    Rule("Squad", ("squad", "hostmigration", "matchingservice"), ""),
    Rule("Mission", ("endofmatch", "wavedefend", "survivalmission", "objective"), ""),
    Rule("Inventory", ("inventory",), ""),
)
_RULES = [(TOPICS.index(r.topic), [h.encode() for h in r.hints], re.compile(r.pattern), r.text) for r in RULES]
_HINTS = [hint for _, hints, _, _ in _RULES for hint in hints]


@dataclass
class Entry:
    """One line, ready to show."""

    seconds: float
    topic: str
    text: str
    raw: str
    problem: bool
    told: bool


class Logbook:
    """The lines of one log. Lines are kept as they came and explained when shown."""

    def __init__(self, name=str):
        self.name = name  # turns an item path into its name
        self.lines, self.topics, self.flags = [], bytearray(), bytearray()
        self.epoch = 0.0

    def __len__(self):
        return len(self.lines)

    def add(self, raw_lines):
        for raw in raw_lines:
            raw = raw.rstrip(b"\r")
            head = LINE.match(raw)
            if not head:
                # Part of the line above it.
                if self.lines and raw.strip():
                    self.lines[-1] += b"\n" + raw
                continue
            topic, flags = OTHER, PROBLEM if head[3] in (b"Error", b"Warning") else 0
            low = raw.lower()
            if any(hint in low for hint in _HINTS):
                topic, sentence = self._sort(raw[head.end():].decode("utf-8", "replace"))
                flags |= TOLD if sentence else 0
            if not self.epoch and b"[UTC: " in raw:
                self._set_epoch(raw, float(head[1]))
            self.lines.append(raw)
            self.topics.append(topic)
            self.flags.append(flags)

    def _set_epoch(self, raw, offset):
        found = STARTED.search(raw)
        if found:
            stamp = " ".join(found[1].decode().split())
            self.epoch = calendar.timegm(time.strptime(stamp, "%b %d %H:%M:%S %Y")) - offset

    def _sort(self, text):
        """(topic, sentence or None)"""
        text = ICONS.sub("", text)
        low = text.lower().encode()
        for topic, hints, pattern, tell in _RULES:
            if any(hint in low for hint in hints) and (found := pattern.search(text)):
                return topic, tell(found, self.name) if tell else None
        return OTHER, None

    def entry(self, i):
        raw = self.lines[i]
        head = LINE.match(raw)
        full = ICONS.sub("", raw[head.end():].decode("utf-8", "replace")).strip()
        first = full.split("\n")[0]
        if self.flags[i] & TOLD:
            text = self._sort(first)[1]
        else:
            text = PATH.sub(lambda m: self.name(m[0]), SCRIPT.sub(r"\1: ", first, count=1))
        return Entry(self.seconds(i), TOPICS[self.topics[i]], text, ICONS.sub("", raw.decode("utf-8", "replace")),
                     self.is_problem(i), bool(self.flags[i] & TOLD))

    def seconds(self, i):
        """Seconds since the game started."""
        return float(LINE.match(self.lines[i])[1])

    def clock(self, i):
        """Wall-clock time of a line, or None when the log does not say when it began."""
        return self.epoch + self.seconds(i) if self.epoch else None

    def is_problem(self, i):
        return bool(self.flags[i] & PROBLEM)

    def find(self, words="", topic="", only="", start=0):
        """Line numbers that match. `only`: "" for everything, "told" or "problems"."""
        flag = {"told": TOLD, "problems": PROBLEM}.get(only, 0)
        wanted = TOPICS.index(topic) if topic else None
        needles = [w.encode() for w in words.casefold().split()]
        found = []
        for i in range(start, len(self.lines)):
            if flag and not self.flags[i] & flag or wanted is not None and self.topics[i] != wanted:
                continue
            if needles:
                raw = self.lines[i].lower()
                if not all(n in raw for n in needles):
                    # The plain words may say it differently, like an item's real name.
                    if not self.flags[i] & TOLD:
                        continue
                    text = raw + b" " + self.entry(i).text.casefold().encode()
                    if not all(n in text for n in needles):
                        continue
            found.append(i)
        return found
