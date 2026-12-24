"""What one hit does, worked out the way the game does it.

The game does not log or export the damage you deal, so this calculates it from
the weapon, its mods and the enemy. It covers direct hits. Status effects over
time, warframe abilities and set bonuses are not modelled; `extra_damage` and
`multiplier` take what those add.
"""

import math
from dataclasses import dataclass, field

from .enemies import BANES, FACTIONS, armor_lets_through, at_level

SCREEN_LIMIT = 2 ** 31 - 1  # the game shows a negative number above this
PHYSICAL = ("Impact", "Puncture", "Slash")
BASIC = ("Heat", "Cold", "Electricity", "Toxin")
COMBINED = {
    frozenset(("Heat", "Cold")): "Blast", frozenset(("Heat", "Electricity")): "Radiation",
    frozenset(("Heat", "Toxin")): "Gas", frozenset(("Cold", "Electricity")): "Magnetic",
    frozenset(("Cold", "Toxin")): "Viral", frozenset(("Electricity", "Toxin")): "Corrosive",
}
TIERS = ("No crit", "Yellow crit", "Orange crit", "Red crit")


@dataclass
class Setup:
    """Everything that decides a hit. Bonuses are shares: 1.65 is +165%."""

    damage: dict  # {type: amount} for one projectile
    crit_chance: float = 0.0
    crit_damage: float = 1.0
    projectiles: float = 1
    area: bool = False  # explosions have no weak point hits
    mods: list = field(default_factory=list)  # [[stat, amount, only sometimes]], in slot order
    all_bonuses: bool = True  # count the ones that apply only sometimes, at full stacks
    statuses: int = 0  # different status effects on the enemy
    combo: float = 1  # melee combo multiplier
    heavy: bool = False  # heavy attacks are multiplied by the combo
    extra_damage: float = 0.0
    multiplier: float = 1.0


@dataclass
class Hit:
    name: str
    chance: float
    body: float
    weak_point: float  # 0: cannot hit one


@dataclass
class Result:
    types: dict  # {type: damage} before the enemy is taken into account
    crit_chance: float
    crit_damage: float
    projectiles: float
    hits: list
    average: float  # one shot, body, all projectiles
    health: float
    shields: float
    armor: float
    lets_through: float

    @property
    def shots_to_kill(self):
        return math.ceil(self.health / self.average) if self.average > 0 else 0

    @property
    def off_screen(self):
        return any(max(h.body, h.weak_point) > SCREEN_LIMIT for h in self.hits)


def total(setup, stat):
    return sum(amount for name, amount, sometimes in setup.mods
               if name == stat and (setup.all_bonuses or not sometimes))


def combine(elements):
    """Pair basic elements in order: [(type, amount)] to {type: amount}."""
    out, waiting = {}, None
    for kind, amount in elements:
        if kind not in BASIC:
            out[kind] = out.get(kind, 0) + amount
        elif waiting is None:
            waiting = (kind, amount)
        else:
            both = COMBINED[frozenset((waiting[0], kind))]
            out[both] = out.get(both, 0) + waiting[1] + amount
            waiting = None
    if waiting:
        out[waiting[0]] = out.get(waiting[0], 0) + waiting[1]
    return out


def modded_types(setup):
    """{type: damage} with all mods, in the 1/32 steps the game rounds to."""
    base = sum(setup.damage.values())
    if not base:
        return {}
    amounts = {kind: setup.damage[kind] * (1 + total(setup, kind)) for kind in PHYSICAL if kind in setup.damage}
    order = []
    for stat, _, sometimes in setup.mods:
        if stat in BASIC and stat not in order and (setup.all_bonuses or not sometimes):
            order.append(stat)
    # The weapon's own element comes after the ones from mods.
    order += [kind for kind in BASIC if kind in setup.damage and kind not in order]
    elements = [(kind, setup.damage.get(kind, 0) + base * total(setup, kind)) for kind in order]
    for kind in setup.damage.keys() | {stat for stat, _, _ in setup.mods}:
        if kind not in PHYSICAL and kind not in BASIC and (kind in setup.damage or kind in KINDS):
            elements.append((kind, setup.damage.get(kind, 0) + base * total(setup, kind)))
    amounts.update(combine(elements))
    step = base / 32
    more = 1 + total(setup, "damage") + total(setup, "per_status") * setup.statuses + setup.extra_damage
    rounded = {kind: math.floor(amount / step + 0.5) * step * max(0.0, more) for kind, amount in amounts.items()}
    return {kind: amount for kind, amount in rounded.items() if amount > 0}


KINDS = frozenset(COMBINED.values()) | {"Void", "Tau"}


def calculate(setup, enemy, level, steel_path=False):
    types = modded_types(setup)
    health, shields, armor = at_level(enemy, level, steel_path)
    through = armor_lets_through(armor)
    weakness = FACTIONS.get(enemy.faction, {})
    chance = setup.crit_chance * (1 + total(setup, "crit_chance")
                                  + total(setup, "crit_per_combo") * (setup.combo - 1))
    crit = setup.crit_damage * (1 + total(setup, "crit_damage"))
    projectiles = setup.projectiles * (1 + total(setup, "multishot"))
    times = setup.multiplier * (1 + total(setup, "vs " + BANES.get(enemy.faction, "-")))
    if setup.heavy:
        times *= setup.combo
    plain = sum(amount * weakness.get(kind, 1) for kind, amount in types.items()) * through * times
    spot = enemy.weak_point + total(setup, "weak_point")
    chance = max(0.0, chance)
    low = math.floor(chance + 1e-9)
    odds = {low: 1 - (chance - low), low + 1: chance - low}
    hits = []
    for tier, odd in odds.items():
        if odd <= 1e-6:
            continue
        name = TIERS[tier] if tier < len(TIERS) else f"Red crit, tier {tier}"
        body = plain * (1 + tier * (crit - 1))
        head = plain * spot * (1 + tier * (crit * (2 if enemy.crit_spot else 1) - 1))
        hits.append(Hit(name, odd, body, 0 if setup.area or enemy.weak_point <= 1 else head))
    average = sum(h.body * h.chance for h in hits) * projectiles
    return Result(types, chance, crit, projectiles, hits, average, health, shields, armor, through)
