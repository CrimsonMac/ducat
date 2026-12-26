"""What one hit does, worked out the way the game does it.

The game does not log or export the damage you deal, so this calculates it from
the weapon, its mods and the enemy: direct hits, and the status effects that
keep dealing damage. Warframe abilities and set bonuses are not modelled;
`extra_damage` and `multiplier` take what those add.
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
# Share of the modded base damage that each tick of a status effect deals.
TICKS = {"Slash": 0.35, "Heat": 0.5, "Toxin": 0.5, "Electricity": 0.5, "Gas": 0.5}
SECONDS = 6  # one tick each
BLAST = 0.3  # dealt once
TIERS = ("No crit", "Yellow crit", "Orange crit", "Red crit")


@dataclass
class Setup:
    """Everything that decides a hit. Bonuses are shares: 1.65 is +165%."""

    damage: dict  # {type: amount} for one projectile
    crit_chance: float = 0.0
    crit_damage: float = 1.0
    projectiles: float = 1
    status: float = 0.0  # chance for each projectile
    area: bool = False  # explosions have no weak point hits
    mods: list = field(default_factory=list)  # [[stat, amount, only sometimes]], in slot order
    all_bonuses: bool = True  # count the ones that apply only sometimes, at full stacks
    statuses: int = 0  # different status effects on the enemy
    combo: float = 1  # melee combo multiplier
    heavy: bool = False  # heavy attacks are multiplied by the combo
    beam: bool = False  # all beams of a shot hit as one
    rate: float = 0.0  # shots a second, 0 when that is not known
    extra_damage: float = 0.0
    multiplier: float = 1.0


@dataclass
class Hit:
    name: str
    chance: float
    body: float
    weak_point: float  # 0: cannot hit one
    weak_chance: float = 0.0  # weak points can have a critical chance of their own


@dataclass
class Effect:
    """A status effect that deals damage."""

    kind: str
    per_shot: float  # how many a shot causes on average
    tick: float
    ticks: int

    @property
    def total(self):
        return self.tick * self.ticks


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
    status_chance: float = 0.0  # for each projectile
    effects: list = field(default_factory=list)
    weak_average: float = 0.0  # like average, for a weak point
    weak_crit: float = 0.0
    rate: float = 0.0

    @property
    def per_second(self):
        """Damage to the body while firing, status effects included."""
        return (self.average + self.from_status) * self.rate

    @property
    def from_status(self):
        """Damage over time that one shot causes on average."""
        return sum(e.per_shot * e.total for e in self.effects)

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


def more_damage(setup):
    """What the base damage is multiplied by."""
    heavy = total(setup, "heavy") if setup.heavy else 0
    return max(0.0, 1 + total(setup, "damage") + heavy + total(setup, "per_status") * setup.statuses + setup.extra_damage)


def status_effects(setup, types, status, projectiles, crit, through, weakness, faction):
    """The effects one shot can cause, with armor, bonuses and average crits counted."""
    whole = sum(types.values())
    # Bonuses against a faction, and the likes of Roar, count for the hit and again for its status effect.
    base = (sum(setup.damage.values()) * more_damage(setup) * crit * (faction * setup.multiplier) ** 2
            * max(0.0, 1 + total(setup, "status_damage")) * (setup.combo if setup.heavy else 1))
    ticks = max(1, math.floor(SECONDS * (1 + total(setup, "status_time")) + 1e-9))
    effects = []
    for kind, amount in types.items():
        if kind not in TICKS and kind != "Blast":
            continue
        # Slash effects ignore armor and have no damage type for an enemy to resist.
        tick = base * TICKS.get(kind, BLAST) * (1 if kind == "Slash" else through * weakness.get(kind, 1))
        if kind in ("Heat", "Toxin", "Electricity", "Gas"):
            tick *= max(0.0, 1 + total(setup, kind))
        effects.append(Effect(kind, projectiles * status * amount / whole, tick, 1 if kind == "Blast" else ticks))
    return sorted(effects, key=lambda e: -e.per_shot * e.total)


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
    more = more_damage(setup)
    rounded = {kind: math.floor(amount / step + 0.5) * step * more for kind, amount in amounts.items()}
    return {kind: amount for kind, amount in rounded.items() if amount > 0}


KINDS = frozenset(COMBINED.values()) | {"Void", "Tau"}


def odds(chance):
    """{crit tier: how often}"""
    low = math.floor(chance + 1e-9)
    return {tier: share for tier, share in ((low, 1 - (chance - low)), (low + 1, chance - low)) if share > 1e-6}


def calculate(setup, enemy, level, steel_path=False):
    types = modded_types(setup)
    health, shields, armor = at_level(enemy, level, steel_path)
    through = armor_lets_through(armor)
    weakness = FACTIONS.get(enemy.faction, {})
    more_crit = 1 + total(setup, "crit_chance") + total(setup, "crit_per_combo") * (setup.combo - 1)
    chance = max(0.0, setup.crit_chance * more_crit)
    weak_chance = max(0.0, setup.crit_chance * (more_crit + total(setup, "weak_crit")))
    crit = setup.crit_damage * (1 + total(setup, "crit_damage"))
    projectiles = setup.projectiles * (1 if total(setup, "one_shot") else max(0.0, 1 + total(setup, "multishot")))
    status = max(0.0, setup.status * (1 + total(setup, "status_chance")
                                      + total(setup, "status_per_combo") * (setup.combo - 1)))
    if setup.beam:
        # The beams of one shot add up to a single hit, with the status chance of all of them.
        types = {kind: amount * projectiles for kind, amount in types.items()}
        status, merged, projectiles = status * projectiles, projectiles, 1
    else:
        merged = 1
    faction = 1 + total(setup, "vs " + BANES.get(enemy.faction, "-"))
    times = setup.multiplier * faction
    if setup.heavy:
        times *= setup.combo
    plain = sum(amount * weakness.get(kind, 1) for kind, amount in types.items()) * through * times
    # On a head, bonuses to weak point damage count one and a half times.
    spot = enemy.weak_point + total(setup, "weak_point") * (1.5 if enemy.crit_spot else 1)
    if enemy.crit_spot:
        spot *= 1 + total(setup, "headshot")
    no_spot = setup.area or enemy.weak_point <= 1
    on_body, on_spot = odds(chance), {} if no_spot else odds(weak_chance)
    hits = []
    for tier in sorted(on_body.keys() | on_spot.keys()):
        name = TIERS[tier] if tier < len(TIERS) else f"Red crit, tier {tier}"
        head = plain * spot * (1 + tier * (crit * (2 if enemy.crit_spot else 1) - 1))
        hits.append(Hit(name, on_body.get(tier, 0), plain * (1 + tier * (crit - 1)), 0 if no_spot else head,
                        on_spot.get(tier, 0)))
    average = sum(h.body * h.chance for h in hits) * projectiles
    weak_average = sum(h.weak_point * h.weak_chance for h in hits) * projectiles
    effects = status_effects(setup, types, status, projectiles, merged * (1 + chance * (crit - 1)), through, weakness,
                             faction)
    return Result(types, chance, crit, projectiles, hits, average, health, shields, armor, through, status, effects,
                  weak_average, 0 if no_spot else weak_chance, setup.rate * max(0.0, 1 + total(setup, "fire_rate")))
