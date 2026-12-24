"""How tough enemies are at a given level, and what they are weak to."""

from dataclasses import dataclass

MAX_ARMOR = 2700
STEEL_PATH = 2.5  # times health and shields

# faction: ({damage type: multiplier}, health curve, mods that name it)
WEAK, STRONG = 1.5, 0.5
FACTIONS = {
    "Grineer": {"Impact": WEAK, "Corrosive": WEAK},
    "Kuva Grineer": {"Impact": WEAK, "Corrosive": WEAK, "Heat": STRONG},
    "Corpus": {"Puncture": WEAK, "Magnetic": WEAK},
    "Infested": {"Slash": WEAK, "Heat": WEAK},
    "Deimos Infested": {"Blast": WEAK, "Gas": WEAK, "Viral": STRONG},
    "Corrupted": {"Puncture": WEAK, "Viral": WEAK, "Radiation": STRONG},
    "Sentient": {"Cold": WEAK, "Radiation": WEAK, "Corrosive": STRONG},
    "Narmer": {"Slash": WEAK, "Toxin": WEAK, "Magnetic": STRONG},
    "Murmur": {"Electricity": WEAK, "Radiation": WEAK, "Viral": STRONG},
    "Techrot": {"Gas": WEAK, "Magnetic": WEAK, "Cold": STRONG},
}
# Which faction mods work on them.
BANES = {"Grineer": "Grineer", "Kuva Grineer": "Grineer", "Corpus": "Corpus", "Infested": "Infested",
         "Deimos Infested": "Infested", "Corrupted": "Orokin", "Sentient": "Sentients", "Murmur": "Murmur"}

# Growth is 1 + a·d^b for the first 70 levels above the base level and 1 + c·d^e
# from 80 on, with a smooth change from one to the other: (a, b, c, e).
GRINEER = (0.015, 2.12, 10.7332, 0.72)
INFESTED = (0.0225, 2.12, 16.0998, 0.72)
OTHERS = (0.015, 2.0, 10.7332, 0.5)
HEALTH = {"Grineer": GRINEER, "Kuva Grineer": GRINEER, "Corpus": (0.015, 2.12, 13.4165, 0.55),
          "Infested": INFESTED, "Deimos Infested": INFESTED, "Corrupted": (0.015, 2.1, 10.7332, 0.685),
          "Techrot": (0.02, 2.12, 15.0998, 0.7)}
SHIELDS = {"Corpus": (0.02, 1.76, 2.0, 0.76), "Techrot": (0.02, 1.76, 3.5, 0.76)}
OTHER_SHIELDS = (0.02, 1.75, 1.6, 0.75)
ARMOR = (0.005, 1.75, 0.4, 0.75)


@dataclass(frozen=True)
class Enemy:
    name: str
    faction: str
    base_level: int
    health: float
    shields: float = 0
    armor: float = 0
    weak_point: float = 3.0  # damage multiplier of its best spot, usually the head
    crit_spot: bool = True  # critical hits there count double


ENEMIES = (
    Enemy("Lancer", "Grineer", 1, 100, armor=100),
    Enemy("Elite Lancer", "Grineer", 1, 150, armor=200),
    Enemy("Bombard", "Grineer", 4, 300, armor=500),
    Enemy("Heavy Gunner", "Grineer", 8, 300, armor=500),
    Enemy("Demolisher Bailiff", "Grineer", 1, 2000, armor=200, weak_point=1, crit_spot=False),
    Enemy("Kuva Bombard", "Kuva Grineer", 4, 300, armor=500),
    Enemy("Kuva Heavy Gunner", "Kuva Grineer", 8, 300, armor=500),
    Enemy("Crewman", "Corpus", 1, 90, 120, crit_spot=False),
    Enemy("Elite Crewman", "Corpus", 1, 110, 150, crit_spot=False),
    Enemy("Corpus Tech", "Corpus", 15, 700, 250, crit_spot=False),
    Enemy("Charger", "Infested", 1, 80, weak_point=1, crit_spot=False),
    Enemy("Ancient Healer", "Infested", 1, 400),
    Enemy("Deimos Carnis", "Deimos Infested", 1, 600, armor=50, weak_point=1, crit_spot=False),
    Enemy("Corrupted Lancer", "Corrupted", 1, 100, armor=200),
    Enemy("Corrupted Bombard", "Corrupted", 4, 300, armor=500),
    Enemy("Corrupted Heavy Gunner", "Corrupted", 8, 700, armor=500),
    Enemy("Conculyst", "Sentient", 1, 1150, armor=150),
    Enemy("Narmer Heavy Gunner", "Narmer", 1, 300, armor=500),
    Enemy("Rogue Culverin", "Murmur", 1, 500, armor=175, crit_spot=False),
    Enemy("Techrot Babau", "Techrot", 1, 10000, 500, weak_point=1.5, crit_spot=False),
)


def growth(levels, curve, start=70, end=80):
    a, b, c, e = curve
    levels = max(0, levels)
    early, late = a * levels ** b, c * levels ** e
    t = min(1.0, max(0.0, (levels - start) / (end - start)))
    return 1 + early + (late - early) * t * t * (3 - 2 * t)


def at_level(enemy, level, steel_path=False):
    """(health, shields, armor)"""
    up, times = level - enemy.base_level, STEEL_PATH if steel_path else 1
    return (enemy.health * growth(up, HEALTH.get(enemy.faction, OTHERS)) * times,
            enemy.shields * growth(up, SHIELDS.get(enemy.faction, OTHER_SHIELDS)) * times,
            min(MAX_ARMOR, enemy.armor * growth(up, ARMOR)))


def armor_lets_through(armor):
    """Share of the damage that gets through: 10% at the 2,700 cap."""
    return 1 - 0.9 * (min(armor, MAX_ARMOR) / MAX_ARMOR) ** 0.5
