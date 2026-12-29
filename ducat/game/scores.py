"""Read what the score screen shows about each player.

The log has no kills. The game's script for the score screen keeps the figures it
shows in tables, for as long as the screen exists. Ducat looks for them by name:
first the text "mStatTable", then the entry with that name, whose neighbours are
the screen's other tables. Nothing else is looked at.

Runs as its own short process, like the inventory reader in memory.py.
"""

import argparse
import re
import struct
from bisect import bisect_right
from collections import namedtuple

from ..system import lower_priority
from .memory import ReadError, find, open_memory, read, tell

READ = "--read-scores"  # what the program is started with to do this
STATS = "mStatTable"
KINDS = "mLocalPlayerKillPerTypeTable"
PLAYERS = "mPlayersForStats"
LOADOUTS = "mSquadLoadoutsInfo"
# Rows of the table, by the end of their label
FIGURES = {"DamageDealt": "dealt", "DamageTaken": "taken", "TotalKills": "kills", "HeadShots": "headshots",
           "MeleeKills": "melee", "Deaths": "deaths", "Revives": "revives", "AbilitiesUsed": "abilities",
           "FireAccuracy": "accuracy", "PickupCount": "pickups", "UpgradesReceived": "mods"}
SQUAD = 8
AROUND = 2048  # entries before and after the one that was found
ENTRY = 32
NOTHING, BOOL, NUMBER, TEXT, TABLE, OBJECT = 0, 1, 3, 6, 7, 9
ICONS = re.compile("[\ue000-\uf8ff]|<[^>]*>")  # the platform before or after a name, and formatting
GEAR = re.compile(r"(.+?) \[(\d+)\]$")

Ref = namedtuple("Ref", "kind address")


class Scripts:
    """The tables of the game's scripts, which are written in Luau."""

    def __init__(self, memory):
        self.memory = memory
        self.regions = sorted(tuple(region) for region in memory.regions)

    def read(self, address, length):
        """Memory at an address that may be nonsense."""
        i = bisect_right(self.regions, (address, float("inf"))) - 1
        end = self.regions[i][1] if i >= 0 else 0
        return read(self.memory, address, min(length, end - address)) if address < end else b""

    def text(self, address):
        head = self.read(address, 24)
        if len(head) < 24 or head[0] != TEXT:
            return None
        length = min(struct.unpack_from("<I", head, 20)[0], 4096)
        return self.read(address + 24, length).decode("utf-8", "replace")

    def value(self, cell):
        """What 16 bytes stand for: a number, text, True, None, or a Ref to something bigger."""
        kind = struct.unpack_from("<I", cell, 12)[0] & 15
        if kind == NUMBER:
            return struct.unpack_from("<f", cell)[0]
        if kind == BOOL:
            return bool(cell[0])
        if kind == TEXT:
            return self.text(struct.unpack_from("<Q", cell)[0])
        return Ref(kind, struct.unpack_from("<Q", cell)[0]) if kind else None

    def table(self, ref):
        """A table as a dict. Empty when it is not one, or no longer."""
        found = {}
        head = self.read(ref.address, 48) if isinstance(ref, Ref) and ref.kind == TABLE else b""
        if len(head) < 48 or head[0] != TABLE or head[6] > 12:
            return found
        listed, = struct.unpack_from("<I", head, 8)
        array, entries = struct.unpack_from("<QQ", head, 24)
        cells = self.read(array, 16 * min(listed, 4096)) if array else b""
        for i in range(len(cells) // 16):
            value = self.value(cells[i * 16:i * 16 + 16])
            if value is not None:
                found[i + 1] = value
        cells = self.read(entries, ENTRY << head[6]) if entries else b""
        for i in range(0, len(cells) - ENTRY + 1, ENTRY):
            value = self.value(cells[i:i + 16])
            key = self.value(cells[i + 16:i + 32]) if value is not None else None
            if isinstance(key, (str, float)):
                found[int(key) if isinstance(key, float) else key] = value
        return found

    def rows(self, ref):
        """The tables in a list, in order."""
        listed = self.table(ref)
        return [self.table(listed[i]) for i in sorted(k for k in listed if isinstance(k, int))]

    def name_of(self, ref):
        """The name in one of the game's own objects for a player, or "". Short texts are part of the
        object, with the free space in the last byte; longer ones are somewhere else."""
        data = self.read(ref.address + 24, 16) if isinstance(ref, Ref) and ref.kind == OBJECT else b""
        if len(data) < 16:
            return ""
        if data[15] > 15:
            data = self.read(struct.unpack_from("<Q", data)[0], 128)
        return clean(data.partition(b"\0")[0].decode("utf-8", "replace"))


def clean(text):
    return ICONS.sub("", text).strip()


def find_text(memory, text):
    """Address of the scripts' copy of a text; they keep one of each."""
    what = struct.pack("<I", len(text)) + text.encode() + b"\0"
    for address in find(memory, what):
        start = address - 20
        if start % 8 == 0 and read(memory, start, 1) == bytes([TEXT]):
            return start
    return None


def entries(memory, name):
    """Addresses of all entries of tables that have this name and hold a table."""
    key = struct.pack("<Q", name)
    # Half of the address is found several times faster than all of it, with its zeros.
    for address in find(memory, key[:4]):
        if address % 8:
            continue
        cell = read(memory, address - 16, ENTRY)
        if len(cell) == ENTRY and cell[16:24] == key and cell[12] & 15 == TABLE and cell[28] & 15 == TEXT:
            yield address - 16


def around(scripts, address, wanted):
    """The entries closest to this one with the wanted names."""
    found, before = {}, AROUND
    while not scripts.read(address - before * ENTRY, 1) and before:
        before //= 2  # the memory begins here
    cells = scripts.read(address - before * ENTRY, (before + AROUND) * ENTRY)
    for i in sorted(range(len(cells) // ENTRY), key=lambda i: abs(i - before)):
        cell = cells[i * ENTRY:(i + 1) * ENTRY]
        if cell[12] & 15 == TABLE and cell[28] & 15 == TEXT:
            name = scripts.text(struct.unpack_from("<Q", cell, 16)[0])
            if name in wanted and name not in found:
                found[name] = scripts.value(cell[:16])
    return found


def read_gear(text):
    """[[name, rank], ...] from the lines under a player's name, the Warframe first."""
    found = (GEAR.match(clean(line)) for line in re.split(r"[\r\n]+", text or ""))
    return [[line[1], int(line[2])] for line in found if line]


def read_screen(scripts, address):
    """The score screen one of whose tables is here, or None when it is not complete."""
    near = around(scripts, address, (PLAYERS, LOADOUTS, KINDS))
    listed = scripts.table(near.get(PLAYERS))
    names = [scripts.name_of(listed[i]) for i in sorted(k for k in listed if isinstance(k, int))]
    if not 0 < len(names) <= SQUAD or not all(names) or len(set(names)) < len(names):
        return None
    gear = {clean(row["Name"]): read_gear(row.get("LoadoutDesc")) for row in scripts.rows(near.get(LOADOUTS))
            if isinstance(row.get("Name"), str) and isinstance(row.get("LoadoutDesc"), str)}
    players = [{"name": name, "gear": gear.get(name, [])} for name in names]
    for row in scripts.rows(scripts.value(scripts.read(address, 16))):
        label = row.get("Label")
        figure = FIGURES.get(re.split(r"[/_]", label)[-1]) if isinstance(label, str) else None
        values = scripts.table(row.get("Value")) if figure else {}
        for i, player in enumerate(players, 1):
            value = values.get(i)
            if isinstance(value, float) and 0 <= value < 1e9:
                player[figure] = round(value, 4) if row.get("IsRatio") is True else int(value)
    if not all("kills" in player for player in players):
        return None
    kinds = []
    for row in scripts.rows(near.get(KINDS)):
        count = scripts.table(row.get("Value")).get(1)
        if isinstance(row.get("Label"), str) and isinstance(count, float) and 0 < count < 1e9:
            kinds.append([clean(row["Label"]), int(count)])
    return {"players": players, "kinds": sorted(kinds, key=lambda k: -k[1])}


def read_scores(memory, name=0):
    """Every score screen in memory; an earlier one can linger. name: where the text was found last time."""
    scripts, screens = Scripts(memory), []
    if not name or scripts.text(name) != STATS:
        name = find_text(memory, STATS)
    if name:
        for address in entries(memory, name):
            screen = read_screen(scripts, address)
            if screen and screen not in screens:
                screens.append(screen)
    if not screens:
        raise ReadError("not-found")
    return {"screens": screens, "name": name}


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("pid", type=int)
    parser.add_argument("--name", type=int, default=0)
    args = parser.parse_args(argv)
    lower_priority()

    def work():
        memory = open_memory(args.pid)
        try:
            return read_scores(memory, args.name)
        finally:
            memory.close()

    tell(work)
