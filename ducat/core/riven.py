"""Rivens: which of their stats change damage, and how the game stores the rolls."""

FULL = 0x3FFFFFFF  # a roll of 100%
BONUS = (0, 1, 0.66, 0.5, 0.4, 0.35)  # by the number of bonuses
DRAWBACK = (0, 1, 0.33, 0.5, 1.25, 1.5)
WITH_DRAWBACK = 1.25

# {tag: stat of the calculator}
TAGS = {
    "WeaponDamageAmountMod": "damage", "WeaponMeleeDamageMod": "damage", "WeaponFireIterationsMod": "multishot",
    "WeaponCritChanceMod": "crit_chance", "WeaponCritDamageMod": "crit_damage",
    "WeaponFireRateMod": "fire_rate",
    "WeaponStunChanceMod": "status_chance", "WeaponProcTimeMod": "status_time", "WeaponStatusDamage": "status_damage",
    "WeaponImpactDamageMod": "Impact", "WeaponArmorPiercingDamageMod": "Puncture", "WeaponSlashDamageMod": "Slash",
    "WeaponFireDamageMod": "Heat", "WeaponFreezeDamageMod": "Cold", "WeaponElectricityDamageMod": "Electricity",
    "WeaponToxinDamageMod": "Toxin",
    **{f"Weapon{kind}DamageMod": kind for kind in ("Gas", "Corrosive", "Viral", "Radiation", "Blast", "Magnetic")},
    **{f"Weapon{melee}FactionDamage{faction}": "vs " + faction
       for melee in ("", "Melee") for faction in ("Grineer", "Corpus", "Infested", "Orokin")},
}
# What can be entered by hand, in the words of the card.
STATS = (("Damage", "damage"), ("Multishot", "multishot"), ("Critical Chance", "crit_chance"),
         ("Critical Damage", "crit_damage"), ("Status Chance", "status_chance"), ("Status Duration", "status_time"),
         ("Fire Rate or Attack Speed", "fire_rate"),
         ("Heat", "Heat"), ("Cold", "Cold"), ("Electricity", "Electricity"), ("Toxin", "Toxin"),
         ("Impact", "Impact"), ("Puncture", "Puncture"), ("Slash", "Slash"),
         ("Damage to Grineer", "vs Grineer"), ("Damage to Corpus", "vs Corpus"), ("Damage to Infested", "vs Infested"))


def family(weapon):
    """Which kind of Riven a weapon takes."""
    if weapon["slot"] == "Primary":
        return "Shotgun" if "Shotgun" in weapon["fits"] else "Rifle"
    return "Pistol" if weapon["slot"] == "Secondary" else "Melee"


def stats(rolls, rank, values, disposition):
    """[[stat, share], ...] from the rolls in an inventory. `values`: {tag: base value} for the weapon's family."""
    bonuses, drawbacks = rolls
    scale = 1.5 * 10 * (rank + 1) * disposition
    count = min(len(bonuses), len(BONUS) - 1)
    found = []
    for entries, factor in ((bonuses, BONUS[count] * (WITH_DRAWBACK if drawbacks else 1)),
                            (drawbacks, -DRAWBACK[count])):
        for tag, value in entries:
            if tag in TAGS and tag in values:
                found.append([TAGS[tag], round(values[tag] * scale * factor * (0.9 + 0.2 * value / FULL), 4)])
    return found
