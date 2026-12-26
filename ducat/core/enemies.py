"""How tough enemies are at a given level, and what they are weak to."""

from dataclasses import dataclass

MIN_ARMOR, MAX_ARMOR = 200, 2700  # what an enemy with armor starts out with
STEEL_PATH = 2.5  # times health and shields

# faction: ({damage type: multiplier}, health curve, mods that name it)
WEAK, STRONG = 1.5, 0.5
FACTIONS = {
    "Grineer": {"Impact": WEAK, "Corrosive": WEAK},
    "Kuva Grineer": {"Impact": WEAK, "Corrosive": WEAK, "Heat": STRONG},
    "Scaldra": {"Impact": WEAK, "Corrosive": WEAK, "Gas": STRONG},
    "Corpus": {"Puncture": WEAK, "Magnetic": WEAK},
    "Corpus Amalgam": {"Electricity": WEAK, "Magnetic": WEAK, "Blast": STRONG},
    "Infested": {"Slash": WEAK, "Heat": WEAK},
    "Deimos Infested": {"Blast": WEAK, "Gas": WEAK, "Viral": STRONG},
    "Techrot": {"Gas": WEAK, "Magnetic": WEAK, "Cold": STRONG},
    "Corrupted": {"Puncture": WEAK, "Viral": WEAK, "Radiation": STRONG},
    "Sentient": {"Cold": WEAK, "Radiation": WEAK, "Corrosive": STRONG},
    "Narmer": {"Slash": WEAK, "Toxin": WEAK, "Magnetic": STRONG},
    "Murmur": {"Electricity": WEAK, "Radiation": WEAK, "Viral": STRONG},
    "Anarchs": {"Impact": WEAK, "Electricity": WEAK, "Radiation": STRONG},
}
# Which faction mods work on them.
BANES = {"Grineer": "Grineer", "Kuva Grineer": "Grineer", "Corpus": "Corpus", "Corpus Amalgam": "Corpus",
         "Infested": "Infested", "Deimos Infested": "Infested", "Corrupted": "Orokin", "Sentient": "Sentients",
         "Murmur": "Murmur", "Scaldra": "Scaldra", "Techrot": "Techrot"}

# Growth is 1 + a·d^b for the first 70 levels above the base level and 1 + c·d^e
# from 80 on, with a smooth change from one to the other: (a, b, c, e).
GRINEER = (0.015, 2.12, 10.7332, 0.72)
INFESTED = (0.0225, 2.12, 16.0998, 0.72)
CORPUS = (0.015, 2.12, 13.4165, 0.55)
CORRUPTED = (0.015, 2.1, 10.7332, 0.685)
OTHERS = (0.015, 2.0, 10.7332, 0.5)
HEALTH = {"Grineer": GRINEER, "Kuva Grineer": GRINEER, "Scaldra": GRINEER, "Corpus": CORPUS,
          "Corpus Amalgam": CORPUS, "Infested": INFESTED, "Deimos Infested": INFESTED,
          "Corrupted": CORRUPTED, "Anarchs": CORRUPTED,
          "Techrot": (0.02, 2.12, 15.0998, 0.7)}
SHIELDS = {"Corpus": (0.02, 1.76, 2.0, 0.76), "Corpus Amalgam": (0.02, 1.76, 2.0, 0.76),
           "Corrupted": (0.02, 1.75, 2.0, 0.75), "Anarchs": (0.02, 1.75, 2.0, 0.75), "Techrot": (0.02, 1.76, 3.5, 0.76)}
OTHER_SHIELDS = (0.02, 1.75, 1.6, 0.75)
ARMOR = (0.005, 1.75, 0.4, 0.75)
OVERGUARD = (0.0015, 4, 260, 0.9)
OVERGUARD_BASE = 12


@dataclass(frozen=True)
class Enemy:
    name: str
    faction: str
    base_level: int
    health: float
    shields: float = 0
    armor: float = 0
    weak_point: float = 3.0  # damage multiplier of its best spot, usually the head
    head: bool = True  # whether that spot is a head, for bonuses to headshots
    head_crit: bool = True  # critical hits there count double
    immune: tuple = ()  # status effects that do nothing to it


ENEMIES = (
    Enemy("Lancer", "Grineer", 1, 100, armor=100),
    Enemy("Elite Lancer", "Grineer", 1, 150, armor=200),
    Enemy("Bombard", "Grineer", 4, 300, armor=500),
    Enemy("Heavy Gunner", "Grineer", 8, 300, armor=500),
    Enemy("Demolisher Bailiff", "Grineer", 1, 2000, armor=200),
    Enemy("Kuva Bombard", "Kuva Grineer", 4, 300, armor=500),
    Enemy("Kuva Heavy Gunner", "Kuva Grineer", 8, 300, armor=500),
    Enemy("Scaldra Eradicator", "Scaldra", 1, 325, armor=500),
    Enemy("Crewman", "Corpus", 1, 90, 120, head_crit=False),
    Enemy("Elite Crewman", "Corpus", 1, 110, 150, head_crit=False),
    Enemy("Corpus Tech", "Corpus", 15, 700, 250, head_crit=False),
    Enemy("Amalgam Kucumatz", "Corpus Amalgam", 1, 500, 100),
    Enemy("Charger", "Infested", 1, 80, weak_point=1),
    Enemy("Ancient Healer", "Infested", 1, 400),
    Enemy("Deimos Carnis", "Deimos Infested", 1, 600, armor=50, weak_point=1, immune=("Viral",)),
    Enemy("Corrupted Lancer", "Corrupted", 1, 100, armor=200),
    Enemy("Corrupted Bombard", "Corrupted", 4, 300, armor=500),
    Enemy("Corrupted Heavy Gunner", "Corrupted", 8, 700, armor=500),
    Enemy("Anarch Libritor", "Anarchs", 1, 325, armor=150),
    Enemy("Conculyst", "Sentient", 1, 1150, armor=150),
    Enemy("Narmer Heavy Gunner", "Narmer", 1, 300, armor=500),
    Enemy("Rogue Culverin", "Murmur", 1, 500, armor=175, head=False, head_crit=False),
    Enemy("Techrot Babau", "Techrot", 1, 10000, 500, weak_point=1.5, head=False, head_crit=False),
)


def growth(levels, curve, start=70, end=80):
    a, b, c, e = curve
    levels = max(0, levels)
    early, late = a * levels ** b, c * levels ** e
    t = min(1.0, max(0.0, (levels - start) / (end - start)))
    return 1 + early + (late - early) * t * t * (3 - 2 * t)


def eximus_health(base, level, tough):
    """What an Eximus starts from. `tough`: it has shields or armor as well."""
    steps = ((15, 1), (25, 1.25), (35, 2.5), (50, 4.5), (100, 6))
    times = steps[-1][1]
    if level <= steps[0][0]:
        times = 1
    for (low, start), (high, end) in zip(steps, steps[1:]):
        if low < level <= high:
            times = start + (end - start) * (level - low) / (high - low)
    return max(1.1 * base, (0.25 if tough else 0.375) * (base + 900) * times), times


@dataclass
class Toughness:
    health: float
    shields: float = 0
    armor: float = 0
    overguard: float = 0


def at_level(enemy, level, steel_path=False, eximus=False):
    up, times = level - enemy.base_level, STEEL_PATH if steel_path else 1
    health, shields = enemy.health, enemy.shields
    if eximus:
        health, more = eximus_health(health, level, enemy.shields or enemy.armor)
        shields = max(1.1 * shields, shields * more)
    armor = min(MAX_ARMOR, max(MIN_ARMOR, enemy.armor * growth(up, ARMOR))) if enemy.armor else 0
    return Toughness(health * growth(up, HEALTH.get(enemy.faction, OTHERS)) * times,
                     shields * growth(up, SHIELDS.get(enemy.faction, OTHER_SHIELDS)) * times, armor,
                     OVERGUARD_BASE * growth(level - 1, OVERGUARD, 45, 50) if eximus else 0)


def armor_lets_through(armor):
    """Share of the damage that gets through: 10% at the 2,700 cap."""
    return 1 - 0.9 * (min(armor, MAX_ARMOR) / MAX_ARMOR) ** 0.5
