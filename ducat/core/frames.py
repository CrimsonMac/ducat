"""What a Warframe's build adds up to: health, shields, armor, energy and the ability stats.

Only what always applies is counted. Bonuses that need something to happen first,
like kills or a status effect, are named instead.
"""

import re
from dataclasses import dataclass, field

ABILITY = {"strength": "Ability Strength", "duration": "Ability Duration", "range": "Ability Range",
           "efficiency": "Ability Efficiency"}
POOLS = ("health", "shield", "armor", "energy")
STATS = {
    "Health": "health", "Maximum Health": "health", "Shield Capacity": "shield", "Armor": "armor", "Energy Max": "energy",
    **{name: stat for stat, name in ABILITY.items()}, "Ability Strength for your 4th Ability": "strength 4",
    "Sprint Speed": "sprint", "Casting Speed": "casting", "Parkour Velocity": "parkour", "Health Regen/s": "health regen",
    "Energy Regen/s": "energy regen", "Maximum Energy is filled on Spawn": "start", "Shield Recharge": "recharge",
    "Shield Recharge Delay": "delay",
}
BY_NAME = {name.casefold(): stat for name, stat in STATS.items()}
BONUS = re.compile(r"(?P<squad>Squad (?:receives|gains) )?(?:Warframe receives )?(?P<amount>[+-]?[\d.]+)(?P<percent>%?) "
                   r"(?:to )?(?P<stat>.+?)\.?$", re.I)
AND = re.compile(r" and (?=[+-]?\d)")
LOSS = re.compile(r"You lose ([\d.]+)% Ability Strength$")
AURAS = re.compile(r"(?:Squad benefits|You benefit an additional) \+?([\d.]+)% (?:more )?from Auras$")
SHIELDS_TIMES = re.compile(r"x([\d.]+) Max Shield Capacity$")
NO_SHIELDS = "Remove all Shields"
# Arcanes that turn one stat into another
STRENGTH_TO_SHIELDS = re.compile(r"([\d.]+)% of Ability Strength modifiers are also applied to Max Shields")
HEALTH_TO_STRENGTH = re.compile(r"Gain ([\d.]+)% Ability Strength for every ([\d,]+) Max Health up to ([\d.]+)%")
ARMOR_TO_ENERGY = re.compile(r"Gain ([\d.]+) maximum Energy per Armor point, up to ([\d,]+) Energy")
CONVERT = (STRENGTH_TO_SHIELDS, HEALTH_TO_STRENGTH, ARMOR_TO_ENERGY)
# What would change one of the stats above if its condition was met, and what is only about others
SOMETIMES = re.compile(r"Ability (?:Strength|Duration|Range|Efficiency)|\d%? (?:Max(?:imum)? Health|Armor\b|Sprint Speed)"
                       r"|increasing Max Health")
ON_OTHERS = re.compile(r"Enemies lose|Squadmates gain|Squad's Companions|.*\bfor Companions")

UMBRA = "/UmbraSetMod"
# How much stronger two or three Umbral mods make each other
UMBRAL = {"strength": {2: 0.25, 3: 0.75}, "": {2: 0.3, 3: 0.8}}
EFFICIENCY_CAP = 1.75
CHEAPEST = 0.25  # share of its cost an ability always keeps

# {end of the internal name: (colour, text, its numbers, the stat it changes)}. A Tauforged shard is half as strong
# again, unless its numbers are given as well.
SHARD = "/Lotus/Upgrades/Invigorations/ArchonCrystalUpgrades/ArchonCrystalUpgrade"
SHARDS = {
    "MeleeCritDamage": ("Crimson", "+{}% Melee Critical Damage", (25,), ""),
    "PrimaryStatusChance": ("Crimson", "+{}% Primary Status Chance", (25,), ""),
    "SecondaryCritChance": ("Crimson", "+{}% Secondary Critical Chance", (25,), ""),
    "WarframeAbilityStrength": ("Crimson", "+{}% Ability Strength", (10,), "strength"),
    "WarframeAbilityDuration": ("Crimson", "+{}% Ability Duration", (10,), "duration"),
    "WarframeStartingEnergy": ("Amber", "+{}% Maximum Energy is filled on Spawn", (30,), "start"),
    "WarframeGlobeEffectHealth": ("Amber", "Health Orbs give {}% more", (100,), ""),
    "WarframeGlobeEffectEnergy": ("Amber", "Energy Orbs give {}% more", (50,), ""),
    "WarframeCastingSpeed": ("Amber", "+{}% Casting Speed", (25,), "casting"),
    "WarframeParkourVelocity": ("Amber", "+{}% Parkour Velocity", (15,), "parkour"),
    "WarframeHealthMax": ("Azure", "+{} Health", (150,), "health"),
    "WarframeShieldMax": ("Azure", "+{} Shield Capacity", (150,), "shield"),
    "WarframeEnergyMax": ("Azure", "+{} Energy Max", (50,), "energy"),
    "WarframeArmourMax": ("Azure", "+{} Armor", (150,), "armor"),
    "WarframeRegen": ("Azure", "+{} Health Regen/s", (5,), "health regen"),
    "WarframeToxinDamage": ("Emerald", "Toxin Status Effects deal {}% more damage", (30,), ""),
    "WarframeToxinHeal": ("Emerald", "+{} Health each time a Toxin Status Effect damages an enemy", (2,), ""),
    "WarframeCorrosiveDamageBoost": ("Emerald", "+{}% Ability Damage to enemies with Corrosive on them", (10,), ""),
    "WarframeCorrosiveStack": ("Emerald", "Corrosive can stack {} more times", (2,), ""),
    "WarframeHPBoostFromImpact": ("Topaz", "+{} Max Health for each kill with Blast, up to {}", ((1, 300), (2, 450)), ""),
    "WarframeBlastProc": ("Topaz", "+{} Shields for each kill with Blast", (5,), ""),
    "WeaponCritBoostFromHeat": ("Topaz", "+{}% Secondary Critical Chance for each kill of an enemy with Heat on it, "
                                         "up to {}%", (1, 50), ""),
    "WarframeRadiationDamageBoost": ("Topaz", "+{}% Ability Damage to enemies with Radiation on them", (10,), ""),
    "WarframeElectricDamageBoost": ("Violet", "+{}% Ability Damage to enemies with Electricity on them", (10,), ""),
    "WarframeElectricDamage": ("Violet", "+{}% Primary Electricity Damage, and {}% more for each Crimson, Azure or "
                                         "Violet shard", (30, 10), ""),
    "WarframeCritDamageBoost": ("Violet", "+{}% Melee Critical Damage, twice that with more than 500 maximum energy",
                                (25,), ""),
    "Equilibrium": ("Violet", "Health pickups give {}% energy, energy pickups {}% health", (20, 20), ""),
}


def number(value, places=1):
    """Without needless zeros: 77, 19.8, 1,005"""
    text = f"{value:,.{places}f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


@dataclass
class Shard:
    name: str
    text: str
    stat: str = ""
    amount: float = 0
    percent: bool = False


def shard(path):
    end = path.removeprefix(SHARD)
    strong = end.endswith("Mythic")
    known = SHARDS.get(end.removesuffix("Mythic"))
    if not known:
        return Shard("Archon", "Ducat does not know this one yet")
    colour, text, numbers, stat = known
    if isinstance(numbers[0], tuple):
        numbers = numbers[strong]
    elif strong:
        numbers = [n * 1.5 for n in numbers]
    percent = "{}%" in text
    return Shard(f"Tauforged {colour}" if strong else colour, text.format(*map(number, numbers)), stat,
                 numbers[0] / 100 if percent else numbers[0], percent)


@dataclass
class Card:
    """A mod or arcane as it is fitted, with its lines at that rank."""
    name: str
    lines: list
    set: str = ""
    own: bool = False  # made for one Warframe, so its text is about that one's abilities


@dataclass
class Total:
    """One stat of the finished build."""
    base: float = 0
    percent: list = field(default_factory=list)  # [(source, share), ...], added together
    flat: list = field(default_factory=list)  # [(source, amount), ...], added after that
    other: list = field(default_factory=list)  # changes of another kind, in words
    value: float = 0

    @property
    def share(self):
        return sum(amount for _, amount in self.percent)

    def sources(self):
        """Every source with what it adds, equal ones together."""
        found = [f"{source} {signed(amount * 100)}%" for source, amount in self.percent]
        found += [f"{source} {signed(amount)}" for source, amount in self.flat]
        return [f"{found.count(text)} × {text}" if found.count(text) > 1 else text for text in dict.fromkeys(found)
                ] + self.other


def signed(amount):
    return ("+" if amount >= 0 else "-") + number(abs(amount), 2 if abs(amount) < 10 else 1)


def read(line):
    """[(stat, amount, is it a share, is it an aura for the squad), ...] for a line that always applies, or None."""
    if loss := LOSS.match(line):
        return [("strength", -float(loss[1]) / 100, True, False)]
    found, squad = [], False
    for part in AND.split(line):
        bonus = BONUS.match(part)
        stat = bonus and BY_NAME.get(bonus["stat"].casefold())
        if not stat:
            return None
        squad = squad or bool(bonus["squad"])
        percent = bool(bonus["percent"])
        found.append((stat, float(bonus["amount"]) / (100 if percent else 1), percent, squad))
    return found


def depends(card, line):
    """Whether this line changes a stat, but only when something happens."""
    return bool(not card.own and SOMETIMES.search(line) and not ON_OTHERS.match(line)
                and not any(rule.search(line) for rule in CONVERT))


def calculate(base, sprint, cards, shards=()):
    """({stat: Total}, names of the cards that only count sometimes)

    base: health, shields, armor and energy at rank 30."""
    totals = {stat: Total() for stat in STATS.values()}
    for stat, value in (*zip(POOLS, base), *((stat, 1) for stat in ABILITY), ("sprint", sprint)):
        totals[stat].base = value
    lines = [(card, line) for card in cards for line in card.lines]
    umbral = sum(card.set.endswith(UMBRA) for card in cards)
    aura = 1
    for _, line in lines:
        if found := AURAS.match(line):
            aura *= 1 + float(found[1]) / 100

    def add(stat, source, amount, percent):
        if stat not in POOLS or totals[stat].base:  # no mod gives a Warframe what it has none of
            (totals[stat].percent if percent else totals[stat].flat).append((source, amount))

    sometimes = {}
    for card, line in lines:
        bonuses = read(line)
        if bonuses is None and depends(card, line):
            sometimes[card.name] = True
        for stat, amount, percent, squad in bonuses or ():
            if card.set.endswith(UMBRA):
                amount *= 1 + UMBRAL.get(stat, UMBRAL[""]).get(umbral, 0)
            add(stat, card.name, amount * aura if squad else amount, percent)
    for piece in shards:
        if piece.stat:
            add(piece.stat, f"{piece.name} shard", piece.amount, piece.percent)

    def add_up(stat):
        total = totals[stat]
        total.value = (total.base * (1 + total.share) if total.base else total.share) + sum(n for _, n in total.flat)

    for stat in totals:
        add_up(stat)
    # Arcanes that turn one stat into another, in an order that lets them build on each other
    for rule, stat in ((HEALTH_TO_STRENGTH, "strength"), (STRENGTH_TO_SHIELDS, "shield"), (ARMOR_TO_ENERGY, "energy")):
        for card, line in lines:
            if found := rule.search(line):
                numbers = [float(n.replace(",", "")) for n in found.groups()]
                if stat == "strength":
                    each, health, most = numbers
                    add(stat, card.name, min(round(totals["health"].value / health * each), most) / 100, True)
                elif stat == "shield":
                    add(stat, card.name, (totals["strength"].value - 1) * numbers[0] / 100, True)
                else:
                    add(stat, card.name, min(totals["armor"].value * numbers[0], numbers[1]), False)
                add_up(stat)
    for card, line in lines:
        if totals["shield"].base and (found := SHIELDS_TIMES.match(line)):
            totals["shield"].value *= float(found[1])
            totals["shield"].other.append(f"{card.name} ×{number(float(found[1]), 2)}")
        if totals["shield"].base and line.startswith(NO_SHIELDS):
            totals["shield"] = Total(other=[f"{card.name} removes them"])
    if totals["strength 4"].percent:
        totals["strength 4"].value += totals["strength"].value
    return totals, list(sometimes)


def effective_health(totals):
    """Damage it takes to use up health and shields: armor protects health, shields let half of it through."""
    return totals["health"].value * (1 + totals["armor"].value / 300) + totals["shield"].value * 2


def cost(energy, efficiency):
    return energy * max(2 - efficiency, CHEAPEST)
