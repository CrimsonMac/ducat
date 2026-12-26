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
PARTS = ("ExportUpgrades", "ExportRelicArcane")
FORMAT = 4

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
         "Weak Point Critical Chance": "weak_crit", "Critical Chance on Weak Point Hits": "weak_crit",
         "to Headshot Multiplier": "headshot", "Melee Damage on Heavy Attack": "heavy",
         "Critical Chance stacks with Combo Multiplier": "crit_per_combo", "Fire Rate": "fire_rate",
         "Attack Speed": "fire_rate", "Status Chance": "status_chance", "Status Damage": "status_damage",
         "Status Duration": "status_time", "Status Chance per Combo Multiplier": "status_per_combo",
         "Direct Damage per Status Type affecting the target": "per_status",
         "Melee Damage per Status Type affecting the target": "per_status",
         **{kind: kind for kind in TYPES.values()}, **{kind + " Damage": kind for kind in TYPES.values()}}
EFFECT = re.compile(r"(?:Gain )?([+-]?[\d.]+)% (.+?)(?: \(x[\d.]+ for [\w ]+\))?$")
WHEN = re.compile(r"(?:On|While|During|After) [^:]*:\s*")
TIMED = re.compile(r"(?: on Melee strikes)?(?: when Aiming)? for [\d.]+s\b.*$")
STACKS = re.compile(r"\.? Stacks? up to ([\d.]+)(x|%)")
CLAUSES = re.compile(r"\. | and (?=[+-]?[\d.]+%)")
FACTION = re.compile(r"x([\d.]+) Damage to (?:the )?(\w+)$")
ONE_SHOT = "Multishot cannot be modified"
ABOUT_HITS = re.compile(r"Damage|Critical|Multishot|Status Chance|Status Duration|Headshot", re.I)
RIVENS = {"LotusRifle": "Rifle", "LotusShotgun": "Shotgun", "LotusPistol": "Pistol", "PlayerMeleeWeapon": "Melee"}
# Weapon arcanes say what they fit only in their names.
ARCANES = (("Primary", "PRIMARY"), ("Fractalized", "PRIMARY"), ("Shotgun", "Shotgun"), ("Longbow", "Bow"),
           ("Secondary", "Pistol"), ("Cascadia", "Pistol"), ("Conjunction", "Pistol"), ("Akimbo", "Pistol"),
           ("Melee", "Melee"), ("Exodia", "Melee"))


def unpack(data):
    """Decompress the index. It states its size and has an end marker as well, which older versions of the
    library, like the one in Python for Windows, take for damage. So the size is replaced by "unknown"."""
    return lzma.LZMADecompressor(format=lzma.FORMAT_ALONE).decompress(data[:5] + b"\xff" * 8 + data[13:])


def plain(line):
    return " ".join(re.sub(r"<\w+>", "", line).split())


def read_effects(line):
    """What a line of a card does to a hit, as [[stat, amount, only sometimes], ...], and the parts not understood."""
    effects, unread, sometimes = [], [], False
    for part in re.sub(r"<DT_\w+?_COLOR>", "", line).replace("\r", "").split("\n"):
        part = " ".join(part.split()).removeprefix("and ")
        when = WHEN.match(part)
        if when:
            sometimes, part = True, part[when.end():]
        stacks = STACKS.search(part)
        for clause in CLAUSES.split(STACKS.sub("", part)):
            found = read_clause(clause.strip(" ."), stacks, sometimes) if clause.strip(" .") else []
            effects += found or []
            unread += [clause] if found is None else []
    return effects, unread


def read_clause(text, stacks, sometimes):
    if text == ONE_SHOT:
        return [["one_shot", 1, False]]
    faction = FACTION.match(text)
    if faction:
        return [["vs " + faction[2], round(float(faction[1]) - 1, 4), False]]
    lasting = TIMED.sub("", text)
    found = EFFECT.match(lasting)
    if not found:
        return None
    stats = [STATS.get(found[2])] if found[2] in STATS else [STATS.get(name) for name in found[2].split(" and ")]
    if None in stats:
        return None
    amount = float(found[1]) / 100
    if stacks:  # either how many times, or how much together
        amount = float(stacks[1]) / 100 if stacks[2] == "%" else amount * float(stacks[1])
    return [[stat, amount, bool(sometimes or stacks or lasting != text)] for stat in stats]


def read_card(name, slot, fits, levels):
    """One mod or arcane at its highest rank."""
    lines = levels[-1]["stats"]
    # Arcanes repeat their permanent effects on lines of their own.
    single = {line.strip() for line in lines if "\n" not in line}
    effects, ignored = [], []
    for line in lines:
        if "\n" in line:
            line = "\n".join(part for part in line.replace("\r", "").split("\n") if part.strip() not in single)
        found, unread = read_effects(line)
        effects += found
        if any(map(ABOUT_HITS.search, unread)):
            ignored.append(plain(line))
    return {"n": name, "slot": slot, "for": fits, "top": len(levels) - 1, "fx": effects, "no": ignored}


def read_mods(upgrades):
    mods = {}
    for r in upgrades:
        if r.get("type") not in ("PRIMARY", "SECONDARY", "MELEE") or not r.get("levelStats"):
            continue
        path, name = r["uniqueName"], tidy(r["name"])
        if COPIES.search(path) and not any(word in name for word in UPGRADED):
            continue
        mods[path] = read_card(name, r["type"].title(), r.get("compatName") or "", r["levelStats"])
        if r.get("isUtility"):
            mods[path]["exilus"] = 1
    # Some names are used twice. The rank tells those mods apart.
    names = Counter((m["n"], m["slot"]) for m in mods.values())
    for m in mods.values():
        if names[m["n"], m["slot"]] > 1:
            m["n"] += f" (up to rank {m['top']})"
    return mods


def read_arcanes(entries):
    arcanes = {}
    for r in entries:
        fits = next((fits for start, fits in ARCANES if r["name"].startswith(start)), None)
        if fits and r.get("levelStats"):
            arcanes[r["uniqueName"]] = read_card(tidy(r["name"]), "Arcane", fits, r["levelStats"])
    return arcanes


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
                         "om": r.get("omegaAttenuation", 1), "rate": round(r.get("fireRate", 0), 3),
                         "trigger": r.get("trigger") or ""}
    return weapons


class Arsenal:
    def __init__(self, data):
        self.weapons = data["weapons"]
        self.mods = data["mods"]
        self.rivens = data.get("rivens", {})
        self.arcanes = data.get("arcanes", {})

    def mods_for(self, weapon):
        """Paths of the mods that fit, by name."""
        fits, name = set(weapon["fits"]), weapon["n"]
        # Augments name their weapon: "Hek" also covers Vaykor Hek.
        found = [p for p, m in self.mods.items() if m["slot"] == weapon["slot"]
                 and (m["for"] in fits or (m["for"] not in ("Rifle", "Shotgun", "Pistol", "Melee") and
                                           re.search(rf"\b{re.escape(m['for'])}\b", name) and m["for"]))]
        return sorted(found, key=lambda p: self.mods[p]["n"])

    def arcanes_for(self, weapon):
        return sorted((p for p, a in self.arcanes.items() if a["for"] in weapon["fits"]),
                      key=lambda p: self.arcanes[p]["n"])

    def card(self, path):
        """A mod or arcane, or None when it is not known."""
        return self.mods.get(path) or self.arcanes.get(path)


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
        names = [next(line for line in index.split() if line.startswith(start)) for start in PARTS]
        version = f"{names} {weapons.stat().st_mtime_ns}"
        if old and old["version"] == version:
            return Arsenal(old)
        upgrades, arcanes = (json.loads(download(MANIFEST + name)[1].decode("utf-8", "replace"), strict=False)[part]
                             for name, part in zip(names, PARTS))
    except (Offline, StopIteration, lzma.LZMAError, ValueError, KeyError) as error:
        if old:
            return Arsenal(old)
        raise Offline(str(error)) from None
    text = json.loads(words.read_bytes())
    data = {"format": FORMAT, "version": version, "mods": read_mods(upgrades),
            "arcanes": read_arcanes(arcanes),
            "rivens": read_rivens(json.loads(values.read_bytes())),
            "weapons": read_weapons(json.loads(weapons.read_bytes()), text)}
    write_file(condensed, json.dumps(data, separators=(",", ":"), ensure_ascii=False).encode())
    return Arsenal(data)
