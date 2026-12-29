"""Weapons and mods for the damage calculator.

Weapons come from the same export as the rest of the item data, and the ones that
are too new for it from Warframe's own public export. Mod effects come
from Warframe's own public export, which spells them out the way the cards do
("+165% Damage"). What neither has, like charge times, stances and Incarnon
evolutions, comes from armory.py. Loaded only when the calculator is opened.
"""

import json
import re
from collections import Counter

from ..paths import CACHE_DIR, write_file
from . import armory
from .cards import EFFECTS, LEFT_OUT, NEEDS
from .catalog import DAY, EXPORT, MODULAR, tidy
from .fetch import Offline, cached
from .official import part, published

PARTS = ("ExportUpgrades", "ExportRelicArcane", "ExportWeapons")
FORMAT = 7

TYPES = {
    "DT_IMPACT": "Impact", "DT_PUNCTURE": "Puncture", "DT_SLASH": "Slash", "DT_FIRE": "Heat", "DT_FREEZE": "Cold",
    "DT_ELECTRICITY": "Electricity", "DT_POISON": "Toxin", "DT_EXPLOSION": "Blast", "DT_RADIATION": "Radiation",
    "DT_GAS": "Gas", "DT_MAGNETIC": "Magnetic", "DT_VIRAL": "Viral", "DT_CORROSIVE": "Corrosive",
    "DT_RADIANT": "Void", "DT_SENTIENT": "Tau",
}
# The order of the types on a weapon's card
CARD = ("DT_IMPACT", "DT_PUNCTURE", "DT_SLASH", "DT_FIRE", "DT_FREEZE", "DT_ELECTRICITY", "DT_POISON", "DT_EXPLOSION",
        "DT_RADIATION", "DT_GAS", "DT_MAGNETIC", "DT_VIRAL", "DT_CORROSIVE", "DT_RADIANT", "DT_SENTIENT")
TRIGGERS = {"SEMI": "SemiAuto", "AUTO": "Auto"}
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
         "Reload Speed": "reload_speed", "Magazine Capacity": "magazine", "Ammo Efficiency": "ammo_efficiency",
         "Heavy Attack Wind Up Speed": "wind_up",
         **{kind: kind for kind in TYPES.values()}, **{kind + " Damage": kind for kind in TYPES.values()}}
EFFECT = re.compile(r"(?:Gain )?([+-]?[\d.]+)% (.+?)(?: \(x2 for (Heavy Attacks|Bows)\))?$")
TWICE = {"Heavy Attacks": "crit_chance_heavy", "Bows": "fire_rate_bow"}  # counted once more under this name
WHEN = re.compile(r"(?:On|While|During|After) [^:]*:\s*")
TIMED = re.compile(r"(?: on Melee strikes)?(?: when Aiming)? for [\d.]+s\b.*$")
STACKS = re.compile(r"\.? Stacks? up to ([\d.]+)(x|%)")
CLAUSES = re.compile(r"\. | and (?=[+-]?[\d.]+%)")
FACTION = re.compile(r"x([\d.]+) Damage to (?:the )?(\w+)$")
CARD_ONLY = ("This weapon is new, and Ducat only knows what is on its card. If it has explosions or an alternate fire, they "
             "are missing here.")
ONE_SHOT, FIXED_RATE = "Multishot cannot be modified", "Fire Rate cannot be modified"
ABOUT_HITS = re.compile(r"Damage|Critical|Multishot|Status Chance|Status Duration|Headshot", re.I)
RIVENS = {"LotusRifle": "Rifle", "LotusShotgun": "Shotgun", "LotusPistol": "Pistol", "PlayerMeleeWeapon": "Melee"}
# Weapon arcanes say what they fit only in their names.
ARCANES = (("Primary", "PRIMARY"), ("Fractalized", "PRIMARY"), ("Shotgun", "Shotgun"), ("Longbow", "Bow"),
           ("Secondary", "Pistol"), ("Cascadia", "Pistol"), ("Conjunction", "Pistol"), ("Akimbo", "Pistol"),
           ("Melee", "Melee"), ("Exodia", "Melee"))


def plain(line):
    return " ".join(re.sub(r"<\w+>", "", line).split())


def read_effects(line):
    """What a line of a card does to a hit, as [[stat, amount, only sometimes], ...], and the parts not understood."""
    effects, unread, sometimes = [], [], False
    for piece in re.sub(r"<DT_\w+?_COLOR>", "", line).replace("\r", "").split("\n"):
        piece = " ".join(piece.split()).removeprefix("and ")
        when = WHEN.match(piece)
        if when:
            sometimes, piece = True, piece[when.end():]
        stacks = STACKS.search(piece)
        for clause in CLAUSES.split(STACKS.sub("", piece)):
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
    if found[3]:
        stats.append(TWICE[found[3]])
    return [[stat, amount, bool(sometimes or stacks or lasting != text)] for stat in stats]


def read_rank(level):
    lines = level["stats"]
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
    return effects, ignored


def read_card(name, slot, fits, levels, about=()):
    """One mod or arcane at its highest rank. "ranks": all of them, for the few that do not grow evenly."""
    effects, ignored = read_rank(levels[-1])
    top = len(levels) - 1
    card = {"n": name, "slot": slot, "for": fits, "top": top, "fx": effects, "no": ignored}
    if name in EFFECTS:
        listed = [list(effect) for effect in EFFECTS[name]]
        card["fx"] = listed + [e for e in effects if e[0] not in [stat for stat, *_ in listed]]
        card["no"] = []
        if name in NEEDS:
            card["when"] = NEEDS[name]
    elif name in LEFT_OUT:
        card["no"] = [LEFT_OUT[name]]
    else:
        ranks = [read_rank(level)[0] for level in levels]
        if any(len(fx) != len(effects) or any(abs(low[1] - high[1] * (rank + 1) / (top + 1)) > 0.011 + abs(high[1]) * 0.02
                                              for low, high in zip(fx, effects)) for rank, fx in enumerate(ranks)):
            card["ranks"] = ranks
    if any(FIXED_RATE in line for line in about):
        card["fx"].append(["fixed_rate", 1, False])
    return card


def effects_at(card, rank):
    """[[stat, amount, only sometimes], ...] of a mod or arcane that is not fully ranked."""
    if "ranks" in card:
        return card["ranks"][min(rank, len(card["ranks"]) - 1)]
    share = (rank + 1) / (card["top"] + 1)
    return [[stat, amount if stat in ("one_shot", "fixed_rate") else amount * share, sometimes]
            for stat, amount, sometimes in card["fx"]]


def read_mods(upgrades):
    mods = {}
    for r in upgrades:
        if r.get("type") not in ("PRIMARY", "SECONDARY", "MELEE") or not r.get("levelStats"):
            continue
        path, name = r["uniqueName"], tidy(r["name"])
        if COPIES.search(path) and not any(word in name for word in UPGRADED):
            continue
        mods[path] = read_card(name, r["type"].title(), r.get("compatName") or "", r["levelStats"],
                               r.get("description") or ())
        if r.get("modSet"):
            mods[path]["set"] = r["modSet"].rsplit("/", 1)[1].removesuffix("SetMod")
        if r.get("isUtility"):
            mods[path]["exilus"] = 1
    # Some names are used twice. The rank tells those mods apart.
    names = Counter((m["n"], m["slot"]) for m in mods.values())
    for m in mods.values():
        if names[m["n"], m["slot"]] > 1:
            m["n"] += f" (up to rank {m['top']})"
    return mods


def read_stances(upgrades):
    return {r["uniqueName"]: [tidy(r["name"]), r.get("compatName") or ""] for r in upgrades if r.get("type") == "STANCE"}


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


def on_card(weapon, mode):
    """The damage on the weapon's card where the mode has none, or only that of a half charged shot."""
    shot = mode.get("chargedProjectile") or mode.get("projectile") or {}
    attack = (shot.get("attack") if shot else mode.get("impact")) or {}
    listed = sum(value for kind, value in attack.items() if kind in TYPES)
    whole = weapon.get("totalDamage", 0)
    if weapon["productCategory"] == "Melee" or shot.get("explosiveAttack") or not whole:
        return None
    if listed and abs(listed * 2 / whole - 1) > 0.01:
        return None
    return dict(zip(CARD, weapon["damagePerShot"]))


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
        if not i:
            count = max(count, weapon.get("multishot", 1))
            whole = on_card(weapon, mode)
            if whole:
                nothing = not any(kind in TYPES for kind in mode.get("impact") or ())
                add(label, whole, count, nothing and "AOE" in weapon.get("compatibilityTags", ()))
                continue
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


def fill_in(raw, text, own, new):
    """Add weapons only Warframe's own export has. It gives no more than the card, so what kind of weapon it is
    comes from the armory (new), or from the weapon this is a version of."""
    known = {}
    for r in raw.values():
        if r.get("productCategory") in SLOTS and text.get(r.get("name")):
            known.setdefault(r["productCategory"], {})[tidy(text[r["name"]])] = r
    for r in own:
        path, name, group = r["uniqueName"], tidy(r["name"]), r.get("productCategory")
        if path in raw or group not in SLOTS or MODULAR.search(path):
            continue
        info = new.get(armory.key(name))
        if not info:
            family = [other for other in known.get(group, ()) if re.search(rf"\b{re.escape(other)}\b", name)]
            if not family and group != "Pistols":
                continue  # which mods fit is not known either
            base = known[group][max(family, key=len)] if family else {}
            info = {"holster": base.get("holsterCategory"), "tags": base.get("compatibilityTags", []), "note": CARD_ONLY}
        text[r["name"]] = r["name"]
        raw[path] = {**r, "holsterCategory": info.get("holster"), "compatibilityTags": info.get("tags", []),
                     "note": info.get("note", ""), "behaviours": [{
                         "stateName": f"/Lotus/Language/Menu/Loadout_Trigger{TRIGGERS.get(r.get('trigger'))}",
                         "impact": dict(zip(CARD, r["damagePerShot"]))}]}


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
                         "trigger": r.get("trigger") or "", "mag": r.get("magazineSize", 0),
                         "reload": round(r.get("reloadTime", 0), 3)}
        burst = (r["behaviours"][0].get("burst") or {}) if r.get("behaviours") else {}
        if burst.get("count", 1) > 1:
            weapons[path]["burst"] = [burst["count"], burst.get("delay", 0)]
        if r.get("note"):
            weapons[path]["note"] = r["note"]
        if slot == "Melee":
            weapons[path]["windup"] = round(r.get("windUp", 0), 3)
            weapons[path]["stance"] = [tag for tag in r.get("compatibilityTags", ())]
    return weapons


class Arsenal:
    def __init__(self, data):
        self.weapons = data["weapons"]
        self.mods = data["mods"]
        self.rivens = data.get("rivens", {})
        self.arcanes = data.get("arcanes", {})
        self.stances = data.get("stances", {})
        self.armory = armory.Armory(data.get("armory"))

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
    arsenal = load_export()
    try:
        arsenal.armory = armory.load()
    except (Offline, ValueError, OSError):
        pass  # the calculator then knows less, but works
    return arsenal


def known_new():
    """What the armory says about new weapons."""
    try:
        return armory.load().new or armory.load(0).new  # a copy from before 0.9.1 has none
    except (Offline, ValueError, OSError):
        return {}


def load_export():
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
        names = published(PARTS)
        new = known_new()
        version = f"{names} {weapons.stat().st_mtime_ns} {json.dumps(new, sort_keys=True)}"
        if old and old["version"] == version:
            return Arsenal(old)
        upgrades, arcanes, own = map(part, names, PARTS)
    except (Offline, ValueError, KeyError) as error:
        if old:
            return Arsenal(old)
        raise Offline(str(error)) from None
    text, raw = json.loads(words.read_bytes()), json.loads(weapons.read_bytes())
    fill_in(raw, text, own, new)
    data = {"format": FORMAT, "version": version, "mods": read_mods(upgrades),
            "arcanes": read_arcanes(arcanes), "stances": read_stances(upgrades),
            "rivens": read_rivens(json.loads(values.read_bytes())),
            "weapons": read_weapons(raw, text)}
    write_file(condensed, json.dumps(data, separators=(",", ":"), ensure_ascii=False).encode())
    return Arsenal(data)
