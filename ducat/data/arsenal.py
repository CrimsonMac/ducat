"""Weapons and mods for the damage calculator.

Weapons come from the same export as the rest of the item data. Mod effects come
from Warframe's own public export, which spells them out the way the cards do
("+165% Damage"). Loaded only when the calculator is opened.
"""

import json
import lzma
import re
from collections import Counter

from ..paths import CACHE_DIR, write_file
from .catalog import DAY, EXPORT, tidy
from .fetch import Offline, cached, download

INDEX = "https://origin.warframe.com/PublicExport/index_en.txt.lzma"
MANIFEST = "https://content.warframe.com/PublicExport/Manifest/"
FORMAT = 3

TYPES = {
    "DT_IMPACT": "Impact", "DT_PUNCTURE": "Puncture", "DT_SLASH": "Slash", "DT_FIRE": "Heat", "DT_FREEZE": "Cold",
    "DT_ELECTRICITY": "Electricity", "DT_POISON": "Toxin", "DT_EXPLOSION": "Blast", "DT_RADIATION": "Radiation",
    "DT_GAS": "Gas", "DT_MAGNETIC": "Magnetic", "DT_VIRAL": "Viral", "DT_CORROSIVE": "Corrosive",
    "DT_RADIANT": "Void", "DT_SENTIENT": "Tau",
}
SLOTS = {"LongGuns": "Primary", "Pistols": "Secondary", "Melee": "Melee"}
# Weaker copies with the same name as the real mod, and versions for PvP only.
COPIES = re.compile(r"/(Beginner|Intermediate|PvPMods|Expert)/")
UPGRADED = ("Primed", "Amalgam", "Galvanized")  # kept in the same folders, but mods of their own
STATS = {"Damage": "damage", "Melee Damage": "damage", "Critical Chance": "crit_chance",
         "Critical Damage": "crit_damage", "Multishot": "multishot", "Weak Point Damage": "weak_point",
         "Critical Chance stacks with Combo Multiplier": "crit_per_combo", "Tau Damage": "Tau",
         "Status Chance": "status_chance", "Status Damage": "status_damage", "Status Duration": "status_time",
         "Status Chance per Combo Multiplier": "status_per_combo",
         "Direct Damage per Status Type affecting the target": "per_status",
         "Melee Damage per Status Type affecting the target": "per_status"}
EFFECT = re.compile(r"([+-][\d.]+)% (.+?)(?: \(x[\d.]+ for [\w ]+\))?$")
TIMED = re.compile(r" (?:when Aiming )?for [\d.]+s\b.*$")
STACKS = re.compile(r"Stacks? up to (\d+)x")
FACTION = re.compile(r"x([\d.]+) Damage to (?:the )?(\w+)$")


ABOUT_HITS = re.compile(r"Damage|Critical|Multishot|Status Chance|Status Duration")
RIVENS = {"LotusRifle": "Rifle", "LotusShotgun": "Shotgun", "LotusPistol": "Pistol", "PlayerMeleeWeapon": "Melee"}


def unpack(data):
    """Decompress the index. It states its size and has an end marker as well, which older versions of the
    library, like the one in Python for Windows, take for damage. So the size is replaced by "unknown"."""
    return lzma.LZMADecompressor(format=lzma.FORMAT_ALONE).decompress(data[:5] + b"\xff" * 8 + data[13:])


def plain(line):
    return " ".join(re.sub(r"<\w+>", "", line).split())


def read_effect(line):
    """[stat, amount, only sometimes] for one line of a mod card, or None if it does not change a hit."""
    text = re.sub(r"<DT_\w+?_COLOR>", "", line).replace("\r", "").strip()
    condition, _, rest = text.rpartition(":\n")
    text = " ".join((rest if condition else text).split())
    faction = FACTION.match(text)
    if faction:
        return ["vs " + faction[2], round(float(faction[1]) - 1, 4), False]
    stacks = STACKS.search(text)
    text = TIMED.sub("", text).strip()
    found = EFFECT.match(text)
    if not found:
        return None
    stat = STATS.get(found[2]) or (found[2] if found[2] in TYPES.values() else None)
    if not stat:
        return None
    return [stat, float(found[1]) / 100 * (int(stacks[1]) if stacks else 1), bool(condition or stacks)]


def read_mods(upgrades):
    mods = {}
    for r in upgrades:
        if r.get("type") not in ("PRIMARY", "SECONDARY", "MELEE") or not r.get("levelStats"):
            continue
        path, name = r["uniqueName"], r["name"]
        if COPIES.search(path) and not any(word in tidy(name) for word in UPGRADED):
            continue
        lines = r["levelStats"][-1]["stats"]
        effects = [e for e in map(read_effect, lines) if e]
        if effects:
            ignored = [plain(line) for line in lines if not read_effect(line) and ABOUT_HITS.search(line)]
            mods[path] = {"n": tidy(name), "slot": r["type"].title(), "for": r.get("compatName") or "",
                          "top": len(r["levelStats"]) - 1, "fx": effects, "no": ignored}
    # Some names are used twice. The rank tells those mods apart.
    names = Counter((m["n"], m["slot"]) for m in mods.values())
    for m in mods.values():
        if names[m["n"], m["slot"]] > 1:
            m["n"] += f" (up to rank {m['top']})"
    return mods


def read_rivens(upgrades):
    """{kind of Riven: {tag: base value}}"""
    return {kind: {e["tag"]: e["upgradeValues"][0]["value"] for e in r["upgradeEntries"] if e.get("upgradeValues")}
            for path, r in upgrades.items() for start, kind in RIVENS.items()
            if path.endswith(f"/{start}RandomModRare") and r.get("upgradeEntries")}


def read_attacks(weapon, text):
    """[name, {type: damage}, projectiles, hits an area, status chance of a projectile]"""
    attacks, card = [], weapon.get("procChance", 0)

    def add(name, damage, count, area=False):
        # Given for the whole shot, except on the card.
        status = damage["procChance"] / count if "procChance" in damage and (attacks or area) else card
        damage = {TYPES[k]: round(v, 3) for k, v in damage.items() if k in TYPES and v > 0}
        if damage and [damage, area] not in [[a[1], a[3]] for a in attacks]:
            attacks.append([name, damage, count, area, round(status, 4)])

    for i, mode in enumerate(weapon.get("behaviours") or ()):
        label = text.get(mode.get("stateName"), "").capitalize() or "Attack"
        if i:
            label = f"Mode {i + 1}, {label.lower()}" if label != "Attack" else f"Mode {i + 1}"
        count = mode.get("fireIterations", 1) or 1
        shot = mode.get("chargedProjectile") or mode.get("projectile")
        if shot:
            # The hit listed beside a projectile is a leftover the game does not use.
            add(label, shot.get("attack") or {}, count)
            add(label + ", explosion", shot.get("explosiveAttack") or {}, count, True)
        else:
            add(label, mode.get("impact") or {}, count)
    if weapon["productCategory"] == "Melee" and attacks:
        attacks[0][0] = "Normal attack"
        kinds, total = attacks[0][1], sum(attacks[0][1].values())
        for name, key, area in (("Heavy attack", "heavyAttackDamage", False), ("Slide attack", "slideAttack", False),
                                ("Slam", "slamRadialDamage", True), ("Heavy slam", "heavySlamRadialDamage", True)):
            if weapon.get(key):
                attacks.append([name, {k: round(v / total * weapon[key], 3) for k, v in kinds.items()}, 1, area, card])
    return attacks


def read_weapons(raw, text):
    weapons = {}
    for path, r in raw.items():
        slot = SLOTS.get(r.get("productCategory"))
        name = tidy(text.get(r.get("name"), ""))
        if not slot or not name or r.get("partType") or r.get("excludeFromCodex") or "/PvP" in path:
            continue
        attacks = read_attacks(r, text)
        if not attacks:
            continue
        fits = {"Primary": ["PRIMARY"], "Secondary": ["Pistol"], "Melee": ["Melee"]}[slot]
        if slot == "Primary":
            group = {"SHOTGUN": "Shotgun", "BOW": "Bow", "SNIPER": "Sniper"}.get(r.get("holsterCategory"), "")
            fits += [group] if group == "Shotgun" else ["Rifle", group] if group else ["Rifle"]
            if "ASSAULT_AMMO" in r.get("compatibilityTags", ()):
                fits.append("Assault Rifle")
        weapons[path] = {"n": name, "slot": slot, "fits": fits, "cc": round(r.get("criticalChance", 0), 4),
                         "cd": round(r.get("criticalMultiplier", 1), 3), "at": attacks,
                         "om": r.get("omegaAttenuation", 1)}
    return weapons


class Arsenal:
    def __init__(self, data):
        self.weapons = data["weapons"]
        self.mods = data["mods"]
        self.rivens = data.get("rivens", {})

    def mods_for(self, weapon):
        """Paths of the mods that fit, by name."""
        fits, name = set(weapon["fits"]), weapon["n"]
        # Augments name their weapon: "Hek" also covers Vaykor Hek.
        found = [p for p, m in self.mods.items() if m["slot"] == weapon["slot"]
                 and (m["for"] in fits or (m["for"] not in ("Rifle", "Shotgun", "Pistol", "Melee") and
                                           re.search(rf"\b{re.escape(m['for'])}\b", name) and m["for"]))]
        return sorted(found, key=lambda p: self.mods[p]["n"])


def load():
    condensed = CACHE_DIR / "arsenal.json"
    old = None
    try:
        old = json.loads(condensed.read_bytes())
        if old.get("format") != FORMAT:
            old = None
    except (OSError, ValueError):
        pass
    try:
        weapons, _ = cached(EXPORT + "ExportWeapons.json", "export/ExportWeapons.json", DAY)
        values, _ = cached(EXPORT + "ExportUpgrades.json", "export/ExportUpgrades.json", DAY)
        words, _ = cached(EXPORT + "dict.en.json", "export/dict.en.json", DAY)
        _, body, _ = download(INDEX)
        index = unpack(body).decode()
        name = next(line for line in index.split() if line.startswith("ExportUpgrades"))
        version = f"{name} {weapons.stat().st_mtime_ns}"
        if old and old["version"] == version:
            return Arsenal(old)
        _, body, _ = download(MANIFEST + name)
        upgrades = json.loads(body.decode("utf-8", "replace"), strict=False)["ExportUpgrades"]
    except (Offline, StopIteration, lzma.LZMAError, ValueError, KeyError) as error:
        if old:
            return Arsenal(old)
        raise Offline(str(error)) from None
    text = json.loads(words.read_bytes())
    data = {"format": FORMAT, "version": version, "mods": read_mods(upgrades),
            "rivens": read_rivens(json.loads(values.read_bytes())),
            "weapons": read_weapons(json.loads(weapons.read_bytes()), text)}
    write_file(condensed, json.dumps(data, separators=(",", ":"), ensure_ascii=False).encode())
    return Arsenal(data)
