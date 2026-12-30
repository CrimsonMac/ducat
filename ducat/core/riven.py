"""Rivens: what is on their cards, which of their stats change damage, and how the game stores the rolls."""

import re
from dataclasses import dataclass, field

TOP = 8  # rank
FULL = 0x3FFFFFFF  # a roll of 100%
BONUS = (0, 1, 0.66, 0.5, 0.4, 0.35)  # by the number of bonuses
DRAWBACK = (0, 1, 0.33, 0.5, 1.25, 1.5)
WITH_DRAWBACK = 1.25
DISPOSITION = 1.2  # the same for every weapon since October 2026

# {tag: stat of the calculator}
TAGS = {
    "WeaponDamageAmountMod": "damage", "WeaponMeleeDamageMod": "damage", "WeaponFireIterationsMod": "multishot",
    "WeaponCritChanceMod": "crit_chance", "WeaponCritDamageMod": "crit_damage",
    "WeaponFireRateMod": "fire_rate",
    "WeaponStunChanceMod": "status_chance", "WeaponProcTimeMod": "status_time", "WeaponStatusDamage": "status_damage",
    "WeaponImpactDamageMod": "Impact", "WeaponArmorPiercingDamageMod": "Puncture", "WeaponSlashDamageMod": "Slash",
    "WeaponFireDamageMod": "Heat", "WeaponFreezeDamageMod": "Cold", "WeaponElectricityDamageMod": "Electricity",
    "WeaponToxinDamageMod": "Toxin",
    "WeaponWeakpointDamage": "weak_point", "WeaponWeakpointCriticalChance": "weak_crit",
    "WeaponMeleeHeavyAttackDamageMod": "heavy", "WeaponMeleeSlamDamageMod": "slam",
    "WeaponMeleeFinisherDamageMod": "finisher", "SlideAttackCritChanceMod": "slide_crit",
    "WeaponClipMaxMod": "magazine", "WeaponReloadSpeedMod": "reload_speed",
    "WeaponAmmoEfficiency": "ammo_efficiency",
    "WeaponMeleeHeavyAttackChargeMod": "wind_up",
    **{f"Weapon{kind}DamageMod": kind for kind in ("Gas", "Corrosive", "Viral", "Radiation", "Blast", "Magnetic")},
    **{f"Weapon{melee}FactionDamage{faction}": "vs " + faction
       for melee in ("", "Melee") for faction in ("Grineer", "Corpus", "Infested", "Orokin", "Scaldra", "Techrot")},
}
# What can be entered by hand, in the words of the card.
STATS = (("Damage", "damage"), ("Multishot", "multishot"), ("Critical Chance", "crit_chance"),
         ("Critical Damage", "crit_damage"), ("Status Chance", "status_chance"), ("Status Duration", "status_time"),
         ("Fire Rate or Attack Speed", "fire_rate"), ("Reload Speed", "reload_speed"), ("Magazine Capacity", "magazine"),
         ("Ammo Efficiency", "ammo_efficiency"),
         ("Weak Point Damage", "weak_point"), ("Weak Point Critical Chance", "weak_crit"),
         ("Heavy Attack Damage", "heavy"), ("Slam Damage", "slam"), ("Finisher Damage", "finisher"),
         ("Critical Chance for Slide Attacks", "slide_crit"),
         ("Heat", "Heat"), ("Cold", "Cold"), ("Electricity", "Electricity"), ("Toxin", "Toxin"),
         ("Impact", "Impact"), ("Puncture", "Puncture"), ("Slash", "Slash"),
         ("Damage to Grineer", "vs Grineer"), ("Damage to Corpus", "vs Corpus"), ("Damage to Infested", "vs Infested"))


ELEMENTS = ("Heat", "Cold", "Electricity", "Toxin")


def effects(stats, weapon):
    """[[stat, share, False], ...] as the calculator counts them: elements combine from the last line up, and
    some bonuses count twice for heavy attacks and for bows."""
    found = [[stat, share, False] for stat, share in stats if stat not in ELEMENTS]
    found += [[stat, share, False] for stat, share in reversed(stats) if stat in ELEMENTS]
    if weapon["slot"] == "Melee":
        found += [["crit_chance_heavy", share, False] for stat, share in stats if stat == "crit_chance"]
    elif "Bow" in weapon["fits"]:
        found += [["fire_rate_bow", share, False] for stat, share in stats if stat == "fire_rate"]
    return found


def family(weapon):
    """Which kind of Riven a weapon takes."""
    if weapon["slot"] == "Primary":
        return "Shotgun" if "Shotgun" in weapon["fits"] else "Rifle"
    return "Pistol" if weapon["slot"] == "Secondary" else "Melee"


def amounts(rolls, rank, disposition):
    """[(tag, what its base value is multiplied by, how well it rolled from 0 to 1, whether it is a drawback), ...]"""
    bonuses, drawbacks = rolls
    scale = 1.5 * 10 * (rank + 1) * disposition
    count, against = min(len(bonuses), len(BONUS) - 1), min(len(drawbacks), len(BONUS) - 1)
    found = []
    for entries, factor in ((bonuses, BONUS[count] * WITH_DRAWBACK ** against), (drawbacks, -DRAWBACK[count] * BONUS[against])):
        for tag, value in entries:
            roll = value / FULL if 0 <= value <= FULL else 0
            found.append((tag, scale * factor * (0.9 + 0.2 * roll), roll, entries is drawbacks))
    return found


def stats(rolls, rank, values, disposition):
    """[[stat, share], ...] from the rolls in an inventory. `values`: {tag: base value} for the weapon's family."""
    # Ammo efficiency is stored as what a shot costs.
    return [[TAGS[tag], round((-1 if tag == "WeaponAmmoEfficiency" else 1) * values[tag] * amount, 4)]
            for tag, amount, _, _ in amounts(rolls, rank, disposition) if tag in TAGS and tag in values]


# The cards

POLARITIES = {"AP_ATTACK": "Madurai", "AP_DEFENSE": "Vazarin", "AP_TACTIC": "Naramon"}


@dataclass
class Stat:
    text: str  # as on the card
    best: str  # the same at the highest rank
    low: str = ""  # what the highest rank can have at least and at most
    high: str = ""
    short: str = ""
    drawback: bool = False


@dataclass
class Riven:
    key: int
    kind: str  # like "Rifle Riven Mod"
    weapon: str = ""
    name: str = ""
    rank: int = 0
    stats: list = field(default_factory=list)
    cycled: int = 0
    mastery: int = 0
    polarity: str = ""
    used: list = field(default_factory=list)  # [(weapon, name of the configuration), ...]
    task: str = ""  # what unveils it
    done: int = 0
    needed: int = 0
    copies: int = 1  # more only for those nobody has looked at yet

    @property
    def title(self):
        return f"{self.weapon} {self.name}".strip() or self.kind

    @property
    def summary(self):
        if self.stats:
            return ", ".join(stat.short or stat.best for stat in self.stats)
        if not self.task:
            return "Veiled, challenge not revealed yet"
        return f"Veiled. {self.task}" + (f" ({self.done} of {self.needed} done)" if self.needed > 1 else "")


def written(line, amount, digits=1):
    """The line of a card with its number in it. `digits`: after the point, for a percentage."""
    if "|val|%" in line:
        number = f"{round(amount * 100, digits):+g}"
    elif "Damage to" in line:
        number = f"×{1 + amount:.2f}"
    else:
        number = f"{round(amount, 1):+g}"
    return line.replace("|val|", number)


def name_of(bonuses, known):
    """The game puts the best roll first, and ends with the worst."""
    if not bonuses or any(tag not in known for tag, _ in bonuses):
        return ""  # a stat that is newer than the item data
    *first, last = sorted(bonuses, key=lambda bonus: (-bonus[1], known[bonus[0]][0]))
    name = "-".join(known[tag][2] for tag, _ in first) + known[last[0]][3]
    return name[:1].upper() + name[1:]


def read(key, entry, catalog, used=()):
    """A Riven from the inventory in the words of its card."""
    kind = catalog.name(entry["type"])
    if "task" in entry:
        what, condition, done, needed = entry["task"]
        one = needed == 1
        parts = [catalog.riven_tasks[part][one] for part in (what, condition) if part in catalog.riven_tasks]
        task = " ".join(parts).replace(" ,", ",").replace("|COUNT|", str(needed))
        return Riven(key, kind, task=task, done=done, needed=needed)
    known, rolls, rank = catalog.rivens.get(entry["type"], {}), entry["rolls"], entry["rank"]
    disposition = catalog.items.get(entry["weapon"], {}).get("om", DISPOSITION)
    found = []
    for (tag, now, _, drawback), (_, top, roll, _) in zip(amounts(rolls, rank, disposition), amounts(rolls, TOP, disposition)):
        base, line = known.get(tag, (0, ""))[:2]
        if line:
            middle = base * top / (0.9 + 0.2 * roll)
            low, high = (written(line, middle * share).partition(" ")[0] for share in (0.9, 1.1))
            short = written(line, base * top, 0).partition(" (")[0].replace("Critical", "Crit")
            found.append(Stat(written(line, base * now), written(line, base * top), low, high, short, drawback))
        else:
            words = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", tag.removeprefix("Weapon").removesuffix("Mod"))
            found.append(Stat(words, words, drawback=drawback))
    weapon = catalog.name(entry["weapon"]) if entry["weapon"] else ""
    # Kitguns and Zaws are listed without a name of their own.
    used = [(catalog.name(item) if item in catalog.items else weapon, build) for item, build in used]
    return Riven(key, kind, weapon, name_of(rolls[0], known), rank, found, entry["cycled"], entry["mastery"],
                 POLARITIES.get(entry["polarity"], ""), used)


def owned(snapshot, catalog):
    """Every Riven in an inventory, or None when it was read before Ducat kept them."""
    if "rivens" not in snapshot:
        return None
    used = {}
    for item, name, mods in [*snapshot.get("builds", ()), *([b["item"], b["name"], b["mods"]] for b in snapshot.get("outfits", ()))]:
        for _, _, rolls in mods:
            if rolls:
                used.setdefault(repr(rolls), []).append((item, name))
    found = [read(i, entry, catalog, used.get(repr(entry.get("rolls")), ())) for i, entry in enumerate(snapshot["rivens"])]
    for path, ranks in snapshot.get("upgrades", {}).items():
        if "/Randomized/Raw" in path:
            found.append(Riven(len(found), catalog.name(path), copies=sum(ranks.values())))
    return found
