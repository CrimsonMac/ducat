"""Read the inventory the game already holds in memory.

The game downloads the whole inventory as one JSON document whenever it logs in,
changes location or finishes a mission, and EE.log records the size of each one.
Ducat looks for that document once per download, in the game's private data
memory, and keeps only the parts it shows. It opens the memory read-only, never
looks for login data, and sends nothing anywhere.

Runs as its own short process (`ducat --read-inventory`), so the buffers it
needs are gone as soon as it is done.
"""

import argparse
import json
import re
import time

from ..system import Memory, lower_priority

READ = "--read-inventory"  # what the program is started with to do this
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
# Everything with mods that is not a primary, secondary or melee weapon
OUTFITS = ("Suits", "Sentinels", "KubrowPets", "MoaPets", "SentinelWeapons", "SpecialItems", "SpaceSuits", "SpaceGuns",
           "SpaceMelee", "MechSuits", "OperatorAmps")
COSMETICS = ("WeaponSkins", "FlavourItems", "ShipDecorations")
STACKS = ("MiscItems", "Recipes", "FusionTreasures")


class ReadError(Exception):
    """Something the user can be told about; the first argument is a short code."""


def read(memory, address, length):
    """Memory at an address, as far as it is readable."""
    data, filled = bytearray(length), 0
    while filled < length:
        with memoryview(data)[filled:filled + CHUNK] as view:
            count = memory.read_into(view, address + filled)
        if not count:
            break
        filled += count
    return bytes(data[:filled])


def open_memory(pid):
    try:
        return Memory(pid)
    except PermissionError:
        raise ReadError("permission") from None
    except OSError:
        raise ReadError("closed") from None


def find(memory, what):
    """Every address where these bytes are."""
    buffer = bytearray(CHUNK + len(what))
    keep = len(what) - 1
    for start, end in memory.regions:
        address, carried = start, 0
        while address < end:
            with memoryview(buffer)[carried:carried + min(CHUNK, end - address)] as view:
                count = memory.read_into(view, address)
            if not count:
                # An unreadable page: carry on behind it.
                address, carried = address + 4096, 0
                continue
            filled, at = carried + count, -1
            while (at := buffer.find(what, at + 1, filled)) >= 0:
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


def fingerprint(entry):
    """What is particular to one copy of a mod: its rank, or the stats of a Riven."""
    try:
        found = json.loads(entry.get("UpgradeFingerprint") or "{}")
        return found if isinstance(found, dict) else {}
    except (ValueError, TypeError):
        return {}


def whole(value):
    try:
        return int(value)
    except (ValueError, TypeError):
        return 0


def rank_of(entry):
    return whole(fingerprint(entry).get("lvl"))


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
    found = fingerprint(entry)
    if "buffs" not in found:
        return None
    try:
        return [[[s["Tag"], s["Value"]] for s in found.get(side) or ()] for side in ("buffs", "curses")]
    except (TypeError, KeyError):
        return None


def rivens(document):
    """Every Riven: its stats, or while it is veiled the challenge as [what, on which condition, done, needed]."""
    found = []
    for entry in document.get("Upgrades") or ():
        card, rolls = fingerprint(entry), riven_of(entry)
        task = card.get("challenge")
        if rolls:
            found.append({"type": entry.get("ItemType", ""), "weapon": card.get("compat") or "", "rank": rank_of(entry),
                          "rolls": rolls, "cycled": whole(card.get("rerolls")), "mastery": whole(card.get("lvlReq")),
                          "polarity": card.get("pol") or ""})
        elif isinstance(task, dict):
            found.append({"type": entry.get("ItemType", ""), "task": [
                task.get("Type") or "", task.get("Complication") or "", whole(task.get("Progress")),
                whole(task.get("Required"))]})
    return found


def configurations(document, section):
    """(item, configuration, its name, [[mod, rank, riven], ...]) for every configuration with mods."""
    mods = {oid(e.get("ItemId")): e for e in document.get("Upgrades") or ()}
    for item in document.get(section) or ():
        for i, config in enumerate(item.get("Configs") or ()):
            if not isinstance(config, dict) or not item.get("ItemType"):
                continue
            found = []
            for slot in config.get("Upgrades") or ():
                slot = oid(slot)
                entry = mods.get(slot)
                if entry:
                    found.append([entry.get("ItemType", ""), rank_of(entry), riven_of(entry)])
                elif slot.startswith("/"):
                    found.append([slot, 0, None])  # never ranked up, so it has no id
            if found:
                yield item, config, config.get("Name") or "ABCDEF"[i % 6], found


def equipped_builds(document):
    """[weapon, name of the configuration, [[mod, rank, riven], ...]]"""
    return [[item["ItemType"], name, mods] for section in ("LongGuns", "Pistols", "Melee")
            for item, _, name, mods in configurations(document, section)]


def outfits(document):
    """Builds of everything but the usual weapons. Only Warframes have shards, an ability from the Helminth
    as [ability, slot from 0], and a Helminth Invigoration, which ends at "until"."""
    found = []
    for section in OUTFITS:
        for item, config, name, mods in configurations(document, section):
            build = {"in": section, "item": item["ItemType"], "name": name, "mods": mods, "xp": item.get("XP") or 0,
                     "forma": item.get("Polarized") or 0}
            if item.get("ModularParts"):
                build["parts"] = item["ModularParts"]
            shards = [shard["UpgradeType"] for shard in item.get("ArchonCrystalUpgrades") or ()
                      if isinstance(shard, dict) and shard.get("UpgradeType")]
            if shards:
                build["shards"] = shards
            other = config.get("AbilityOverride")
            if isinstance(other, dict) and other.get("Ability"):
                build["ability"] = [other["Ability"], other.get("Index", 0)]
            boosts = [item[key] for key in ("OffensiveUpgrade", "DefensiveUpgrade") if item.get(key)]
            if boosts:
                build["boosts"], build["until"] = boosts, when(item.get("UpgradesExpiry"))
            found.append(build)
    return found


GENESIS = 512  # set for weapons with an Incarnon Genesis installed


def evolutions(document):
    """{weapon: [perk of each evolution as digits from 0, whether a Genesis is installed]}"""
    found = {}
    for section in ("LongGuns", "Pistols", "Melee"):
        for weapon in document.get(section) or ():
            perks, features = weapon.get("SkillTree"), weapon.get("Features") or 0
            if isinstance(perks, str) and perks.isdigit() and weapon.get("ItemType"):
                entry = [perks, bool(features & GENESIS)]
                # Of two copies, the one with more evolutions.
                if entry[::-1] > found.get(weapon["ItemType"], ["", False])[::-1]:
                    found[weapon["ItemType"]] = entry
    return found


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
        if path and not riven_of(entry):  # no two of those are the same, so they are not counted
            ranks, rank = out["upgrades"].setdefault(path, {}), str(rank_of(entry))
            ranks[rank] = ranks.get(rank, 0) + 1
    out["affinity"] = {e["ItemType"]: e.get("XP", 0) for e in document.get("XPInfo") or () if "ItemType" in e}
    out["building"] = []
    for entry in document.get("PendingRecipes") or ():
        out["building"].append([entry.get("ItemType", ""), when(entry.get("CompletionDate"))])
    out["cosmetics"] = sorted({e["ItemType"] for section in COSMETICS for e in document.get(section) or ()
                               if isinstance(e, dict) and "ItemType" in e})
    out["tasks"] = finished_tasks(document)
    out["builds"] = equipped_builds(document)
    out["outfits"] = outfits(document)
    out["rivens"] = rivens(document)
    out["evolutions"] = evolutions(document)
    out["mastery_rank"] = document.get("PlayerLevel", 0)
    out["credits"] = document.get("RegularCredits", 0)
    out["platinum"] = document.get("PremiumCredits", 0)
    out["endo"] = document.get("FusionPoints", 0)
    return out


def read_inventory(pid, size=0):
    """The newest complete inventory in the game's memory."""
    memory, best = open_memory(pid), None
    try:
        for address in find(memory, MARKER):
            region = next(r for r in memory.regions if r[0] <= address < r[1])
            first = max(region[0], address - BEFORE)
            last = min(region[1], address + (size or DEFAULT_SIZE) + SLACK)
            data = read(memory, first, last - first)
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
        memory.close()
    if best is None:
        raise ReadError("not-found")
    result = trim(best[1])
    result["exact"] = best[0][0]
    return result


def tell(work):
    """Print the result of the work, or what went wrong, for the window to read."""
    began = time.monotonic()
    try:
        result = work()
    except ReadError as error:
        result = {"error": error.args[0]}
    result["took"] = round(time.monotonic() - began, 2)
    # Not sys.stdout: the Windows build has none, though the pipe behind it is there.
    with open(1, "wb", closefd=False) as out:
        out.write(json.dumps(result, separators=(",", ":")).encode())


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("pid", type=int)
    parser.add_argument("--size", type=int, default=0)
    args = parser.parse_args(argv)
    lower_priority()
    tell(lambda: read_inventory(args.pid, args.size))
