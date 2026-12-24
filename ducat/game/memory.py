"""Read the inventory the game already holds in memory.

The game downloads the whole inventory as one JSON document whenever it logs in,
changes location or finishes a mission, and EE.log records the size of each one.
Ducat looks for that document once per download, in the game's private data
memory, and keeps only the parts it shows. It opens the memory read-only, never
looks for login data, and sends nothing anywhere.

Runs as its own short process (`python -m ducat.game.memory`), so the buffers it
needs are gone as soon as it is done.
"""

import argparse
import json
import os
import re
import sys
import time

MARKER = b'"SubscribedToEmails"'
CHUNK = 32 << 20
BEFORE = 1 << 20
SLACK = 1 << 20
DEFAULT_SIZE = 4 << 20
REQUIRED = ("Suits", "MiscItems", "XPInfo", "Recipes")
EQUIPMENT = (
    "Suits", "LongGuns", "Pistols", "Melee", "SpaceSuits", "SpaceGuns", "SpaceMelee",
    "Sentinels", "SentinelWeapons", "KubrowPets", "MoaPets", "OperatorAmps", "MechSuits",
    "Hoverboards",
)
STACKS = ("MiscItems", "Recipes", "FusionTreasures")


class ReadError(Exception):
    """Something the user can be told about; the first argument is a short code."""


def data_regions(maps):
    """Private writable memory that belongs to no file, joined where it touches."""
    regions = []
    for line in maps:
        fields = line.split(None, 5)
        if not fields[1].startswith("rw") or fields[1][3] != "p" or fields[4] != "0":
            continue
        if len(fields) > 5 and fields[5].startswith("[") and "heap" not in fields[5] and "anon" not in fields[5]:
            continue
        start, end = (int(x, 16) for x in fields[0].split("-"))
        if regions and regions[-1][1] == start:
            regions[-1][1] = end
        else:
            regions.append([start, end])
    return regions


def read(fd, address, length):
    """Memory at an address, as far as it is readable."""
    parts = []
    while length > 0:
        try:
            part = os.pread(fd, min(length, CHUNK), address)
        except OSError:
            break
        if not part:
            break
        parts.append(part)
        address += len(part)
        length -= len(part)
    return b"".join(parts)


def find_markers(fd, regions):
    buffer = bytearray(CHUNK + len(MARKER))
    keep = len(MARKER) - 1
    for start, end in regions:
        address, carried = start, 0
        while address < end:
            view = memoryview(buffer)[carried:carried + min(CHUNK, end - address)]
            try:
                count = os.preadv(fd, [view], address)
            except OSError:
                count = 0
            finally:
                view.release()
            if not count:
                # An unreadable page: carry on behind it.
                address, carried = address + 4096, 0
                continue
            filled, at = carried + count, -1
            while (at := buffer.find(MARKER, at + 1, filled)) >= 0:
                yield address - carried + at
            address += count
            tail = min(keep, filled)
            buffer[:tail] = buffer[filled - tail:filled]
            carried = tail


def object_start(data, marker):
    """Offset of the brace that opens the object the marker sits in."""
    depth = 0
    for found in reversed(list(re.finditer(rb"[{}]", data[:marker]))):
        depth += 1 if found[0] == b"{" else -1
        if depth > 0:
            return found.start()
    return None


def parse_document(data, marker):
    """(document, length in bytes) for the JSON object around the marker."""
    # One character per byte, so offsets mean the same in both.
    text = data.decode("latin-1")
    decoder = json.JSONDecoder()
    start = object_start(data, marker)
    if start is not None:
        try:
            _, end = decoder.raw_decode(text, start)
            if end > marker:
                return json.loads(data[start:end].decode("utf-8", "replace")), end - start
        except ValueError:
            pass
    # The first bytes of a released copy get overwritten; the rest may be whole.
    try:
        _, end = decoder.raw_decode("{" + text[marker:])
        return json.loads(b"{" + data[marker:marker + end - 1]), end
    except ValueError:
        return None, 0


def synced_at(document):
    """When DE's server last stored this inventory (an ObjectId starts with a time)."""
    stamp = document.get("LastInventorySync")
    try:
        return int(stamp["$oid"][:8], 16)
    except (TypeError, KeyError, ValueError):
        return 0


def rank_of(entry):
    try:
        return int(json.loads(entry.get("UpgradeFingerprint") or "{}").get("lvl", 0))
    except (ValueError, TypeError, AttributeError):
        return 0


def when(value):
    """Seconds from the way the document writes a date, or 0."""
    try:
        return int(value["$date"]["$numberLong"]) // 1000
    except (KeyError, TypeError, ValueError):
        return 0


def oid(value):
    """An id, written as text or as {"$oid": text} (older: {"$id": text})."""
    if isinstance(value, dict):
        value = value.get("$oid") or value.get("$id")
    return value if isinstance(value, str) else ""


def finished_tasks(document):
    """Which weekly and daily missions were done, by the marks the game keeps of them."""
    def rewarded(key):
        return [oid(e.get("SortieId")) for e in document.get(key) or () if isinstance(e, dict)]

    kahl = [e for e in document.get("Affiliations") or () if e.get("Tag") == "KahlSyndicate"]
    return {
        "sortie": rewarded("LastSortieReward"), "archon": rewarded("LastLiteSortieReward"),
        "periodic": {e["tag"]: when(e.get("date")) for e in document.get("PeriodicMissionCompletions") or ()
                     if isinstance(e.get("tag"), str)},
        "netracells": [document.get("EntratiVaultCountLastPeriod") or 0,
                       when(document.get("EntratiVaultCountResetDate"))],
        "kahl": [w.get("WeekCount") for e in kahl for w in e.get("WeeklyMissions") or () if w.get("CompletedMission")],
    }


def riven_of(entry):
    """[[tag, value], ...] for the bonuses and for the drawbacks of an unveiled Riven, or None."""
    try:
        print_ = json.loads(entry.get("UpgradeFingerprint") or "{}")
        if "buffs" not in print_:
            return None
        return [[[s["Tag"], s["Value"]] for s in print_.get(side) or ()] for side in ("buffs", "curses")]
    except (ValueError, TypeError, KeyError, AttributeError):
        return None


def equipped_builds(document):
    """[weapon, name of the configuration, [[mod, rank, riven], ...]] for every configuration with mods."""
    mods = {oid(e.get("ItemId")): e for e in document.get("Upgrades") or ()}
    builds = []
    for section in ("LongGuns", "Pistols", "Melee"):
        for weapon in document.get(section) or ():
            for i, config in enumerate(weapon.get("Configs") or ()):
                found = []
                for slot in config.get("Upgrades") or ():
                    slot = oid(slot)
                    entry = mods.get(slot)
                    if entry:
                        found.append([entry.get("ItemType", ""), rank_of(entry), riven_of(entry)])
                    elif slot.startswith("/"):
                        found.append([slot, 0, None])  # never ranked up, so it has no id
                if found and weapon.get("ItemType"):
                    builds.append([weapon["ItemType"], config.get("Name") or "ABCDEF"[i % 6], found])
    return builds


def trim(document):
    """Only what Ducat uses: what is owned, and nothing about the account."""
    out = {"synced": synced_at(document), "equipment": {}, "stacks": {}, "upgrades": {}}
    for section in EQUIPMENT:
        for entry in document.get(section) or ():
            path = entry.get("ItemType", "")
            if path:
                out["equipment"].setdefault(section, []).append(
                    [path, entry.get("XP", 0), entry.get("ModularParts") or []])
    for section in STACKS:
        for entry in document.get(section) or ():
            path, count = entry.get("ItemType", ""), entry.get("ItemCount", 0)
            if path and count > 0:
                out["stacks"][path] = out["stacks"].get(path, 0) + count
    for entry in document.get("RawUpgrades") or ():
        path, count = entry.get("ItemType", ""), entry.get("ItemCount", 0)
        if path and count > 0:
            ranks = out["upgrades"].setdefault(path, {})
            ranks["0"] = ranks.get("0", 0) + count
    for entry in document.get("Upgrades") or ():
        path = entry.get("ItemType", "")
        if path:
            ranks, rank = out["upgrades"].setdefault(path, {}), str(rank_of(entry))
            ranks[rank] = ranks.get(rank, 0) + 1
    out["affinity"] = {e["ItemType"]: e.get("XP", 0) for e in document.get("XPInfo") or () if "ItemType" in e}
    out["building"] = []
    for entry in document.get("PendingRecipes") or ():
        out["building"].append([entry.get("ItemType", ""), when(entry.get("CompletionDate"))])
    out["tasks"] = finished_tasks(document)
    out["builds"] = equipped_builds(document)
    out["mastery_rank"] = document.get("PlayerLevel", 0)
    out["credits"] = document.get("RegularCredits", 0)
    out["platinum"] = document.get("PremiumCredits", 0)
    out["endo"] = document.get("FusionPoints", 0)
    return out


def read_inventory(pid, size=0):
    """The newest complete inventory in the game's memory."""
    try:
        with open(f"/proc/{pid}/maps") as f:
            regions = data_regions(f)
        fd = os.open(f"/proc/{pid}/mem", os.O_RDONLY)
    except PermissionError:
        raise ReadError("permission") from None
    except OSError:
        raise ReadError("closed") from None
    best = None
    try:
        for address in find_markers(fd, regions):
            region = next(r for r in regions if r[0] <= address < r[1])
            first = max(region[0], address - BEFORE)
            last = min(region[1], address + (size or DEFAULT_SIZE) + SLACK)
            data = read(fd, first, last - first)
            document, length = parse_document(data, address - first)
            if not isinstance(document, dict) or not all(document.get(k) for k in REQUIRED):
                continue
            exact = bool(size) and length == size
            score = (exact, synced_at(document), length)
            if best is None or score > best[0]:
                best = (score, document)
            if exact:
                break
    finally:
        os.close(fd)
    if best is None:
        raise ReadError("not-found")
    result = trim(best[1])
    result["exact"] = best[0][0]
    return result


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("pid", type=int)
    parser.add_argument("--size", type=int, default=0)
    args = parser.parse_args(argv)
    os.nice(10)
    began = time.monotonic()
    try:
        result = read_inventory(args.pid, args.size)
    except ReadError as error:
        result = {"error": error.args[0]}
    result["took"] = round(time.monotonic() - began, 2)
    json.dump(result, sys.stdout, separators=(",", ":"))


if __name__ == "__main__":
    main()
