"""What one hit does, worked out the way the game does it.

The game does not log or export the damage you deal, so this calculates it from
the weapon, its mods and the enemy. The rules, and the examples in the tests,
come from the Warframe wiki. kill.py plays out a whole fight with the numbers
from here, and explain.py takes them apart again.
"""

import math
from dataclasses import dataclass, field
from typing import NamedTuple

from .enemies import BANES, FACTIONS, Enemy, Toughness, armor_lets_through

SCREEN_LIMIT = 2 ** 31 - 1  # the game shows a negative number above this
PHYSICAL = ("Impact", "Puncture", "Slash")
BASIC = ("Heat", "Cold", "Electricity", "Toxin")
COMBINED = {
    frozenset(("Heat", "Cold")): "Blast", frozenset(("Heat", "Electricity")): "Radiation",
    frozenset(("Heat", "Toxin")): "Gas", frozenset(("Cold", "Electricity")): "Magnetic",
    frozenset(("Cold", "Toxin")): "Viral", frozenset(("Electricity", "Toxin")): "Corrosive",
}
WITH_TAU = {"Impact": "Bind", "Puncture": "Marrow", "Slash": "Rend"}
OTHER_KINDS = frozenset(COMBINED.values()) | {"Void", "Tau"}
# Share of the base damage that each tick of a status effect deals.
TICKS = {"Slash": 0.35, "Heat": 0.5, "Toxin": 0.5, "Electricity": 0.5, "Gas": 0.5}
SECONDS = 6  # one tick each
BLAST = 0.3  # dealt once
# Status effects that change what later hits do: (seconds, most at once)
STACKS = {"Viral": (6, 10), "Magnetic": (6, 10), "Corrosive": (8, 10), "Cold": (6, 9), "Puncture": (10, 5)}
LASTS = {"Corrosive": 8, "Puncture": 10, "Radiation": 12, "Tau": 8, "Bind": 8, "Marrow": 8, "Rend": 8, "Void": 3,
         "Blast": 1.5}  # seconds, 6 for all others
TIERS = ("No crit", "Yellow crit", "Orange crit", "Red crit")
MOST_AMMO_SAVED = 0.75
FASTEST_CLICKS = 10  # shots a second with a semi-automatic weapon
FEW = 3  # status types, for Spiteful Defilement
SLOW = 2.5  # Internal Bleeding works twice as often below this fire rate


class Bonus(NamedTuple):
    """One line of a mod. The amount is a share: 1.65 is +165%."""

    stat: str
    amount: float
    sometimes: bool = False
    source: str = ""


@dataclass
class Part:
    """Something that hits: a bullet, the explosion where it lands, a swing."""

    damage: dict  # {type: amount} for one projectile
    crit_chance: float = 0.0
    crit_damage: float = 1.0
    projectiles: float = 1
    status: float = 0.0  # chance for each projectile
    area: bool = False  # explosions have no weak point hits
    beam: bool = False  # all beams of a shot hit as one
    forced: dict = field(default_factory=dict)  # {status effect: how often a hit causes it whatever the chance}
    per_status: float = None  # how much of its damage bonuses for each status effect count for; None: all of a hit
    own_per_status: bool = False  # those bonuses multiply with damage mods instead of adding to them
    head: float = 0  # its own multiplier for heads, 0: that of the enemy
    single: bool = False  # one for each shot, whatever the multishot
    lasts: int = 0  # hits once a second for this long, like a cloud
    delay: float = 0  # seconds until it goes off
    name: str = ""

    def __post_init__(self):
        if self.per_status is None:
            self.per_status = 0 if self.area else 1


@dataclass
class Timing:
    """How often a weapon fires. A rate of 0: not known."""

    rate: float = 0.0
    magazine: float = 0  # 0: endless
    reload: float = 0.0
    ammo: float = 1  # for each shot
    charge: float = 0.0
    burst: tuple = ()  # (shots, seconds between them)
    semi: bool = False
    bow: bool = False  # draws and reloads for every arrow; fire rate bonuses count twice
    waits: bool = True  # for the last shot to finish before it reloads
    ramp: float = 1.0  # what a beam starts with; full damage after RAMP seconds
    once: bool = False  # charges instead of a magazine: no reload


RAMP = 0.6


@dataclass
class Setup:
    """A weapon in one of its modes, with everything that is fitted."""

    parts: list
    bonuses: list = field(default_factory=list)  # in slot order
    timing: Timing = field(default_factory=Timing)
    kind: str = "shot"  # or melee, heavy, slide, slam, heavy slam, throw
    stance: float = 1.0  # average multiplier of the hits of a melee combo, for the weapon's own damage
    all_bonuses: bool = True  # count the ones that apply only sometimes, at full stacks
    combo: float = 1  # melee combo multiplier
    statuses: int = 0  # different status effects on the enemy, from other sources
    roar: float = 0.0  # adds to bonuses against a faction
    extra_damage: float = 0.0
    multiplier: float = 1.0

    @property
    def heavy(self):
        return self.kind.startswith("heavy")

    def active(self, *stats):
        return [b for b in self.bonuses if b.stat in stats and (self.all_bonuses or not b.sometimes)]

    def total(self, *stats):
        return sum(b.amount for b in self.active(*stats))

    def times(self, stat):
        return math.prod(1 + b.amount for b in self.active(stat))


@dataclass
class State:
    """What status effects have done to the enemy so far."""

    viral: float = 1.0
    magnetic: float = 1.0
    through: float = 1.0  # share of the damage that armor lets through
    crit_chance: float = 0.0
    crit_damage: float = 0.0
    kinds: float = 0  # different status effects, also from other sources
    cold: float = 0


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


def modded_types(damage, bonuses):
    """{type: damage} with the mods for single types, in the 1/32 steps the game rounds to."""
    base = sum(damage.values())
    if not base:
        return {}
    total = {}
    for b in bonuses:
        total[b.stat] = total.get(b.stat, 0) + b.amount
    amounts = {kind: damage[kind] * (1 + total.get(kind, 0)) for kind in PHYSICAL if kind in damage}
    order = [stat for stat in total if stat in BASIC]
    # The weapon's own element comes after the ones from mods.
    order += [kind for kind in BASIC if kind in damage and kind not in order]
    order += [kind for kind in {**damage, **total} if kind in OTHER_KINDS]
    amounts.update(combine((kind, damage.get(kind, 0) + base * total.get(kind, 0)) for kind in order))
    if "Tau" in amounts:  # joins the first physical type that a mod changes
        with_tau = next((stat for stat in total if stat in WITH_TAU and amounts.get(stat)), None)
        if with_tau:
            amounts[WITH_TAU[with_tau]] = amounts.pop(with_tau) + amounts.pop("Tau")
    step = base / 32
    rounded = {kind: math.floor(amount / step + 0.5) * step for kind, amount in amounts.items()}
    return {kind: amount for kind, amount in rounded.items() if amount > 0}


def crit_steps(multiplier):
    """The game stores critical damage in 12 bits, from 0 to 32."""
    return math.floor(min(32, max(0, multiplier)) * 4095 / 32 + 0.5) * 32 / 4095


def odds(chance):
    """{crit tier: how often}"""
    low = math.floor(chance + 1e-9)
    return {tier: share for tier, share in ((low, 1 - (chance - low)), (low + 1, chance - low)) if share > 1e-6}


def enervate(chance):
    """Average critical chance with Secondary Enervate: +10 points a hit until the sixth orange crit."""
    for below, start, slope in ((1.1, 1.0245, 0.5), (1.5, 0.775, 0.7), (1.6, 0.7, 0.75), (1.7, 0.62, 0.8),
                                (1.8, 0.535, 0.85), (1.9, 0.445, 0.9), (2.0, 0.35, 0.95)):
        if chance <= below:
            return start + slope * chance
    return chance + 0.25


class Sheet:
    """One part of an attack with every bonus counted, against one kind of enemy."""

    def __init__(self, setup, part, enemy):
        self.setup, self.part, self.enemy = setup, part, enemy
        self.weakness = FACTIONS.get(enemy.faction, {})
        self._damage(setup, part, enemy)
        self._crits_and_status(setup, part, enemy)
        self._extras(setup, part, enemy)

    def _damage(self, setup, part, enemy):
        total = setup.total
        plain = sum(part.damage.values()) * setup.stance
        # Bonuses to base damage are not multiplied by the moves of a stance.
        self.base = max(0.0, plain + total("base_damage")) if plain else 0.0
        damage = {kind: amount * setup.stance * self.base / plain for kind, amount in part.damage.items()} if plain else {}
        if total("impact_to_puncture") and "Impact" in damage:
            damage["Puncture"] = damage.get("Puncture", 0) + damage.pop("Impact")
        self.types = modded_types(damage, setup.active(*PHYSICAL, *BASIC, *OTHER_KINDS))
        best = total("best_type")  # Sentient Incision: extra damage of a type the enemy is weak to
        if best and self.weakness and setup.kind != "slam":
            kind = max(self.weakness, key=self.weakness.get)
            self.types[kind] = self.types.get(kind, 0) + self.base * best

        more = setup.extra_damage + total("damage") + (total("heavy") if setup.heavy else 0)
        if total("damage_per_round"):  # Primary Plated Round
            more += total("damage_per_round") * math.sqrt(5 * magazine(setup))
        self.damage = max(0.0, 1 + more)
        # They do not count for what evolutions add to the base damage.
        self.status_share = part.per_status if part.own_per_status or not self.base else part.per_status * plain / self.base
        self.per_status = total("per_status") if part.per_status else 0
        self.per_cold = total("per_cold") if part.per_status else 0
        self.slot = setup.combo if setup.heavy else 1
        for kind in ("slam", "throw", "finisher"):
            if setup.kind.endswith(kind):
                self.slot *= 1 + total(kind)
        self.faction = 1 + setup.roar + total("vs " + BANES.get(enemy.faction, "-"))

        fixed = part.projectiles + total("base_multishot")
        self.count = fixed if total("one_shot") else fixed * max(0.0, 1 + total("multishot")) + total("multishot_flat")
        if part.single:
            self.count = part.projectiles
        self.other = setup.multiplier * setup.times("times")
        extra = total("extra_shots") + (total("extra_shots_flat") / self.base if self.base else 0)
        if extra and self.count > fixed:  # the shots that multishot adds are stronger
            self.other *= (fixed + (1 + extra) * (self.count - fixed)) / self.count
        # Against an enemy that has lost half its health
        low = total("low_health") + (total("low_health_own") * plain / self.base if self.base else 0)
        self.finishing = (1 + low / self.damage if self.damage else 1) * (1 + total("low_health_times"))

    def _crits_and_status(self, setup, part, enemy):
        total, combo = setup.total, setup.combo - 1
        more = total("status_chance") + total("status_per_combo") * combo
        after = total("status_flat")

        def status(base):
            return max(0.0, base * (1 + more) * setup.times("status_times")) + after

        more_crit = total("crit_chance") + total("crit_per_combo") * combo
        if setup.heavy:
            more_crit += total("crit_chance_heavy")
        if setup.kind == "slide":
            more_crit += total("slide_crit")

        def crit(base, extra=0):
            return max(0.0, (max(0.0, base * (1 + more_crit + extra)) + total("crit_flat")) * setup.times("crit_times"))

        base_crit, base_status = part.crit_chance + total("base_crit_chance"), part.status + total("base_status")
        # Some evolutions turn a share of one chance into the other.
        base_crit, base_status = (
            base_crit + min(total("crit_from_status_top"), total("crit_from_status") * status(base_status)),
            base_status + min(total("status_from_crit_top"), total("status_from_crit") * crit(base_crit)))
        self.status = max(0.0, status(base_status))
        self.crit_chance, self.weak_crit = crit(base_crit), crit(base_crit, total("weak_crit"))
        if total("enervate"):
            self.crit_chance, self.weak_crit = enervate(self.crit_chance), enervate(self.weak_crit)
        base = part.crit_damage + total("base_crit_damage")
        if self.crit_chance < total("low_crit_below"):
            base += total("low_crit_damage")
        if setup.kind == "slide":
            base = max(base, total("slide_base_crit"))

        def crit_damage(base):
            return max(1.0, (crit_steps(base) * (1 + total("crit_damage")) + total("crit_damage_flat"))
                       * setup.times("crit_damage_times"))

        self.crit_damage = crit_damage(base)
        self.few_statuses = total("few_statuses_crit")
        self.first_hit = None  # (critical chance, on weak points, critical damage) against an undamaged enemy
        if total("undamaged_crit_chance") or total("undamaged_crit_damage"):
            chance = base_crit + total("undamaged_crit_chance")
            self.first_hit = crit(chance), crit(chance, total("weak_crit")), crit_damage(base + total("undamaged_crit_damage"))
        if total("no_body_crits"):
            self.crit_chance = 0.0
        self.crit_up = total("crit_up")
        self.non_crit = 0 if part.area and part.status == 0 else total("non_crit")

        whole = sum(amount for kind, amount in self.types.items() if kind not in enemy.immune)
        self.shares = {kind: amount / whole for kind, amount in self.types.items()
                       if kind not in enemy.immune} if whole else {}
        if total("puncture_crit"):  # Melee Doughty, for each 10% chance of a Puncture effect
            self.crit_damage += min(50, round(total("puncture_crit") * self.status * self.shares.get("Puncture", 0) * 10, 1))

        self.merged = self.merged_squared = 1.0  # beams that hit as one
        if part.beam:
            whole, extra = math.floor(self.count), self.count % 1
            self.merged, self.count = self.count, 1
            self.merged_squared = whole ** 2 * (1 - extra) + (whole + 1) ** 2 * extra
            self.types = {kind: amount * self.merged for kind, amount in self.types.items()}
            self.status *= self.merged

    def _extras(self, setup, part, enemy):
        total = setup.total
        self.time = max(0.0, 1 + total("status_time"))
        self.burn = max(0.0, 1 + total("status_damage")) * setup.times("status_damage_times")
        self.first, self.last = total("first_shot"), 0 if part.beam else total("last_shot")
        if total("last_shot_multishot") and self.count:
            self.last += total("last_shot_multishot") / self.count
        self.last += total("last_burst") * (setup.timing.burst or (1,))[0]
        self.on_crit = total("slash_on_crit")
        doubled = 2 if 0 < fire(setup).rate < SLOW else 1
        self.on_impact = {kind: min(1, total(f"{kind.lower()}_on_impact") * doubled + total(f"{kind.lower()}_always_on_impact"))
                          for kind in ("Slash", "Magnetic")}
        self.extra_status = total("extra_status")
        self.duplicate = min(1, total("duplicate"))
        self.empowered = total("empowered")
        self.overguard = 1 + total("overguard")
        self.sunder = total("armor_per_hit") if self.types.get("Impact") else 0
        self.strip = total("strip_per_puncture")

        spot = (part.head if part.head and enemy.head else enemy.weak_point) + total("weak_point") * (1.5 if enemy.head else 1)
        if enemy.head:
            spot *= 1 + total("headshot")
        self.spot = 0 if part.area or not enemy.weak_point else spot
        self.body = max(0.0, 1 + total("body"))
        self.repeats = max(1, part.lasts)

    # Single hits

    @property
    def scale(self):
        """What all damage types are multiplied by."""
        return self.damage * self.slot * self.faction * self.other

    def for_statuses(self, state):
        """The bonus for each status effect on the enemy, as a multiplier."""
        more = self.per_status * state.kinds + self.per_cold * state.cold
        if not more or not self.damage:
            return 1.0
        return 1 + self.status_share * more / (1 if self.part.own_per_status else self.damage)

    def crit(self, tier, state, weak=False):
        each = self.crit_damage + (0 if self.part.area else state.crit_damage)
        if state.kinds < FEW:
            each += self.few_statuses
        return 1 + tier * (each * (2 if weak and self.enemy.head_crit else 1) - 1)

    def chance(self, state, weak=False):
        return (self.weak_crit if weak else self.crit_chance) + (0 if self.part.area else state.crit_chance)

    def place(self, weak):
        return self.spot if weak and self.spot else self.body

    def crit_average(self, state, weak=False):
        """(over all hits, over critical hits only)"""
        chance, step = self.chance(state, weak), self.crit(1, state, weak) - 1
        tier = chance + self.crit_up * min(1, chance)
        crits = min(1, chance)
        average = 1 + tier * step
        return average + (1 - crits) * self.non_crit, (average - (1 - crits)) / crits if crits else 1.0

    def resisted(self):
        """The damage of one projectile after the enemy's weaknesses."""
        return sum(amount * self.weakness.get(kind, 1) for kind, amount in self.types.items())

    def hit(self, tier, state, weak=False):
        """One projectile against health."""
        return (self.resisted() * self.scale * self.for_statuses(state) * self.crit(tier, state, weak)
                * self.place(weak) * state.through * state.viral)

    def average(self, state, weak=False):
        """All projectiles of one shot."""
        weak = weak and bool(self.spot)
        plain = self.hit(0, state, weak) * self.crit_average(state, weak)[0] * self.count * self.repeats
        if self.duplicate:
            plain *= 1 + self.duplicate * max(0.0, 1 - abs(1 - self.chance(state, weak)))
        if self.empowered:
            for kind, chance, _ in self.causes(state, weak):
                plain += (chance * self.count * self.repeats * self.empowered * self.faction * self.weakness.get(kind, 1)
                          * state.through * state.viral)
        return plain

    # Status effects

    def causes(self, state, weak=False):
        """(status effect, how many a projectile causes, average crit of the hits that cause it)"""
        weak = weak and bool(self.spot)
        average, crits = self.crit_average(state, weak)
        chance = min(1, self.chance(state, weak))
        out = {}
        extra = 0
        if self.extra_status and self.count:
            extra = (1 - (1 - self.extra_status * min(1, self.status)) ** self.count) / self.count
        for kind, share in self.shares.items():
            out[kind] = share * (self.status + extra)
        for kind, often in self.part.forced.items():
            out[kind] = out.get(kind, 0) + often
        impact = min(1, self.status * self.shares.get("Impact", 0) + self.part.forced.get("Impact", 0))
        for kind, often in self.on_impact.items():
            if often:
                out[kind] = out.get(kind, 0) + often * impact
        found = [(kind, often, average) for kind, often in out.items() if often > 0]
        if self.on_crit and chance:
            # At most one extra bleed a hit.
            found.append(("Slash", self.on_crit * chance * (1 - self.on_impact["Slash"] * impact), crits))
        return found

    def seed(self, state, crit, weak=False):
        """What the ticks of a status effect are a share of."""
        merged = self.merged_squared / self.merged if self.part.beam and self.merged else 1
        return (self.base * self.scale * self.for_statuses(state) * crit * self.place(weak and bool(self.spot))
                * self.burn * self.faction * merged)

    def element(self, kind):
        return max(0.0, 1 + self.setup.total(kind)) if kind in ("Heat", "Toxin", "Electricity", "Gas") else 1

    def ticks(self, kind):
        time = SECONDS * self.time
        if kind == "Blast":
            return 1
        return math.ceil(time - 1e-9) if kind in ("Electricity", "Gas") else math.floor(time + 1e-9)

    def tick(self, kind, seed, state):
        # Slash effects ignore armor and have no damage type for an enemy to resist.
        through = 1 if kind == "Slash" else state.through * self.weakness.get(kind, 1)
        return seed * TICKS.get(kind, BLAST) * self.element(kind) * through * state.viral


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
class Fire:
    """How fast the weapon fires with its mods."""

    rate: float = 0.0  # shots a second until the magazine is empty
    shots: float = 0  # in a magazine, 0: endless
    reload: float = 0.0
    timing: Timing = field(default_factory=Timing)
    charge: float = 0.0

    @property
    def share(self):
        """Of the time, how much is spent firing."""
        if not self.rate or not self.shots or not self.reload:
            return 1.0
        firing = (self.shots if self.timing.waits else self.shots - 1) / self.rate
        return self.shots / self.rate / (firing + self.reload)


def magazine(setup):
    size = (setup.timing.magazine + setup.total("base_magazine")) if setup.timing.magazine else 0
    return math.ceil(size * (1 + setup.total("magazine")) + setup.total("magazine_flat") - 1e-9) if size else 0


def fire(setup):
    t, total = setup.timing, setup.total
    if not t.rate and not t.charge:
        return Fire(timing=t)
    faster = 0 if total("fixed_rate") else total("fire_rate") + (total("fire_rate_bow") if t.bow else 0)
    faster = max(0.05, 1 + faster) * setup.times("fire_rate_times")
    reload = t.reload / max(0.05, 1 + total("reload_speed"))
    charge, rate = t.charge / (1 + total("wind_up") if setup.heavy else faster), t.rate * faster
    if t.bow:
        return Fire(1 / (charge + reload) if charge + reload else 0, 0, 0, t, charge)
    if t.semi:
        rate = min(FASTEST_CLICKS, rate)
    if t.charge:
        rate = 1 / (charge + (1 / rate if rate else 0))
    if t.once:  # charges: no reload, and nothing makes them last longer
        return Fire(rate, t.magazine / t.ammo, 0, t, charge)
    ammo = t.ammo * (1 - min(MOST_AMMO_SAVED, total("ammo_efficiency")))
    return Fire(rate, magazine(setup) / ammo, reload, t, charge)


@dataclass
class Result:
    sheets: list
    hits: list
    average: float  # one shot, body, all projectiles, before any status effect
    weak_average: float  # the same for a weak point; 0 when it cannot hit one
    effects: list
    weak_effects: list
    fire: Fire
    toughness: Toughness
    through: float

    @property
    def from_status(self):
        """Damage over time that one shot causes on average."""
        return sum(e.per_shot * e.total for e in self.effects)

    @property
    def weak_from_status(self):
        return sum(e.per_shot * e.total for e in self.weak_effects)

    @property
    def off_screen(self):
        return any(max(h.body, h.weak_point) > SCREEN_LIMIT for h in self.hits)


def status_effects(sheets, state, weak=False):
    """The damaging effects one shot can cause, strongest first."""
    found = {}
    for sheet in sheets:
        for kind, often, crit in sheet.causes(state, weak):
            if kind in TICKS or kind == "Blast":
                tick = sheet.tick(kind, sheet.seed(state, crit, weak), state)
                often *= sheet.count * sheet.repeats
                count, all_of_them, _ = found.get(kind, (0, 0, 0))
                found[kind] = count + often, all_of_them + often * tick, sheet.ticks(kind)
    effects = [Effect(kind, count, summed / count, ticks) for kind, (count, summed, ticks) in found.items() if count]
    return sorted(effects, key=lambda e: -e.per_shot * e.total)


def hits_of(sheet, state):
    on_body = odds(sheet.chance(state))
    on_spot = odds(sheet.chance(state, True)) if sheet.spot else {}
    name = sheet.part.name + ", " if sheet.part.name else ""
    for tier in sorted(on_body.keys() | on_spot.keys()):
        if not tier and sheet.non_crit:  # half of these hits are far stronger
            for text, times in (("No crit", 1), ("No crit, attrition", 1 + 2 * sheet.non_crit)):
                yield Hit(name + (text.lower() if name else text), on_body.get(0, 0) / 2, sheet.hit(0, state) * times,
                          sheet.hit(0, state, True) * times if sheet.spot else 0, on_spot.get(0, 0) / 2)
            continue
        text = TIERS[tier] if tier < len(TIERS) else f"Red crit, tier {tier}"
        yield Hit(name + (text.lower() if name else text), on_body.get(tier, 0), sheet.hit(tier, state),
                  sheet.hit(tier, state, True) if sheet.spot else 0, on_spot.get(tier, 0))


def calculate(setup, enemy: Enemy, toughness: Toughness):
    """The numbers for an enemy that nothing has happened to yet."""
    sheets = [Sheet(setup, part, enemy) for part in setup.parts]
    state = State(through=armor_lets_through(toughness.armor), kinds=setup.statuses)
    return Result(sheets, [hit for sheet in sheets for hit in hits_of(sheet, state)],
                  sum(s.average(state) for s in sheets),
                  sum(s.average(state, True) for s in sheets) if any(s.spot for s in sheets) else 0,
                  status_effects(sheets, state), status_effects(sheets, state, True), fire(setup), toughness, state.through)


# While the fight goes on

HEAT_STRIP = tuple(1 - 0.5 ** (step / 4) for step in range(5))  # share of the armor, every half second


def viral(stacks):
    """Also what Magnetic does to shields and Overguard."""
    return 1.75 + 0.25 * stacks if stacks else 1.0


def corrosive(stacks):
    """Share of the armor that is left."""
    return 1 - (0.2 + 0.06 * stacks) if stacks else 1.0


def cold(stacks):
    return 0.05 + 0.05 * stacks if stacks else 0.0


def expected(average, most):
    """(average number of stacks, chance of none) when effects arrive at random."""
    chance = none = math.exp(-average)
    mean, so_far = 0.0, chance
    for n in range(1, most):
        chance *= average / n
        mean += n * chance
        so_far += chance
    return mean + most * max(0.0, 1 - so_far), none


def worn_down(result, weak=False):
    """What the enemy looks like once status effects have built up, on average."""
    fresh = State(through=result.through)
    each = {}  # {effect: how many are on the enemy at any time}
    pace = result.fire.rate * result.fire.share
    for sheet in result.sheets:
        for kind, often, _ in sheet.causes(fresh, weak):
            time = STACKS[kind][0] if kind in STACKS else LASTS.get(kind, SECONDS)
            each[kind] = each.get(kind, 0) + pace * sheet.count * sheet.repeats * often * time * sheet.time
    stacks = {kind: expected(each.get(kind, 0), most) for kind, (_, most) in STACKS.items()}

    def step(kind, first, more):
        mean, none = stacks[kind]
        return first * (1 - none) + more * mean

    armor = result.toughness.armor * (1 - step("Corrosive", 0.2, 0.06))
    armor *= 1 - 0.5 * (1 - math.exp(-each.get("Heat", 0)))
    armor *= max(0.0, 1 - result.sheets[0].strip * stacks["Puncture"][0])
    return State(1 + step("Viral", 0.75, 0.25), 1 + step("Magnetic", 0.75, 0.25), armor_lets_through(armor),
                 step("Puncture", 0, 0.05), step("Cold", 0.05, 0.05),
                 sum(1 - math.exp(-n) for n in each.values()) + sum(s.setup.statuses for s in result.sheets[:1]),
                 stacks["Cold"][0])


def one_shot(result, state, weak=False):
    """Damage to health of one shot, with the status effects it causes."""
    return (sum(s.average(state, weak) for s in result.sheets)
            + sum(e.per_shot * e.total for e in status_effects(result.sheets, state, weak)))


def special_shots(result):
    """What bonuses for the first and last shot of a magazine come to on average."""
    if not result.sheets or not (result.fire.shots or result.fire.timing.bow):
        return 1.0
    return 1 + (result.sheets[0].first + result.sheets[0].last) / max(1, result.fire.shots)


def finishing(result):
    """What bonuses against enemies below half health come to over a whole fight."""
    return 2 / (1 + 1 / result.sheets[0].finishing) if result.sheets else 1.0


def per_second(result, weak=False, reloading=True):
    """Damage to health while the fight goes on, with status effects and what they do to later hits."""
    return (one_shot(result, worn_down(result, weak), weak) * special_shots(result) * finishing(result) * result.fire.rate
            * (result.fire.share if reloading else 1))
