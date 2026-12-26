"""How long it takes to kill an enemy, by playing out the fight many times.

Averages would hide what matters for a kill: a lucky crit, damage wasted on the
last hit, the time bleeding needs. So every projectile is rolled for crits and
status effects, and each status effect does to the enemy what it does in the
game. The dice are always the same, so the same build gives the same answer.
"""

import math
import random
from collections import deque
from dataclasses import dataclass

from .damage import (BLAST, FEW, HEAT_STRIP, LASTS, RAMP, SECONDS, STACKS, TICKS, cold, corrosive, viral)
from .enemies import armor_lets_through

LIMIT = 120.0  # seconds; longer fights are given up
PROJECTILES = 4000  # to simulate at most, over all fights
FEWEST, MOST = 7, 200  # fights
GATE = 0.1  # seconds after its shields break in which an enemy takes hardly any damage
GATED = 0.05
COLD_OVERGUARD = 4
FROZEN = 3


@dataclass
class Kill:
    seconds: float = 0.0  # in the middle of all fights
    quick: float = 0.0  # one fight in ten is over sooner
    slow: float = 0.0  # one in ten takes longer
    shots: int = 0
    few: tuple = ()  # ((shots, chance that they are enough), ...) when it takes only a few
    timed: bool = True  # False: how fast the weapon attacks is not known
    failed: str = ""  # "time" or "ammo" when the enemy usually survives
    sources: dict = None  # {what did the damage: share}


def shots(fire, first=0.0, last=0.0):
    """(when, times the damage) for every shot."""
    timing, rate = fire.timing, fire.rate
    if not rate:
        for i in range(int(LIMIT)):  # one a second, to be able to count them
            yield float(i), 1 + first + last if timing.magazine == 1 else 1.0
        return
    count, gap = max(1, round(fire.shots)) if fire.shots else 0, 1 / rate
    now, i, held = fire.charge, 0, 0.0
    in_burst, between = timing.burst or (1, 0)
    speed = rate / timing.rate if timing.rate and timing.burst else 1
    while True:
        i += 1
        times = 1 + (first if i == 1 or timing.bow else 0)
        if count and i == count:
            times *= 1 + last
        if timing.ramp < 1:
            times *= min(1, timing.ramp + (1 - timing.ramp) * held / RAMP)
            held += gap
        yield now, times
        if count and i >= count:
            if timing.once:
                return
            now += (gap if timing.waits else 0) + fire.reload
            i, held = 0, 0.0 if fire.reload > 0.8 else held
        elif in_burst > 1 and i % in_burst:
            now += between / speed
        elif in_burst > 1:
            now += in_burst * gap - (in_burst - 1) * between / speed
        else:
            now += gap


class Bullet:
    """What the simulation needs of a Sheet, worked out once."""

    def __init__(self, sheet, weak):
        weak = weak and bool(sheet.spot)
        self.sheet, self.weak, self.area = sheet, weak, sheet.part.area
        scale, weakness = sheet.scale * sheet.place(weak), sheet.weakness
        self.toxin = sheet.types.get("Toxin", 0) * weakness.get("Toxin", 1) * scale
        self.plain = sheet.resisted() * scale - self.toxin
        self.neutral = scale * sheet.overguard * sum(x * (1.5 if kind == "Void" else 1) for kind, x in sheet.types.items())
        self.chance = sheet.weak_crit if weak else sheet.crit_chance
        self.crit = sheet.crit_damage
        self.double = 2 if weak and sheet.enemy.head_crit else 1
        self.whole, self.extra = int(sheet.count), sheet.count % 1
        if sheet.part.beam:
            self.whole, self.extra = int(sheet.merged), sheet.merged % 1
            self.plain, self.toxin, self.neutral = (x / sheet.merged if sheet.merged else 0
                                                    for x in (self.plain, self.toxin, self.neutral))
        self.status = sheet.status / (sheet.merged or 1)
        self.kinds, self.bounds, so_far = [], [], 0
        for kind, share in sheet.shares.items():
            so_far += share
            self.kinds.append(kind)
            self.bounds.append(so_far)
        self.forced = tuple(sheet.part.forced.items())
        self.on_impact = {kind: often for kind, often in sheet.on_impact.items() if often}
        self.seed = sheet.base * sheet.scale * sheet.place(weak) * sheet.burn * sheet.faction
        self.each = {}  # {effect: (damage of a tick before the enemy's armor, the same for Overguard)}
        for kind in (*TICKS, "Blast"):
            tick = self.seed * TICKS.get(kind, BLAST) * sheet.element(kind)
            self.each[kind] = tick * (1 if kind == "Slash" else weakness.get(kind, 1)), tick
        self.empowered = {kind: (sheet.empowered * sheet.faction * weakness.get(kind, 1), sheet.empowered * sheet.faction)
                          for kind in (*self.kinds, "Slash", "Magnetic", *dict(self.forced))} if sheet.empowered else {}
        self.wait, self.repeats = sheet.part.delay, sheet.repeats
        self.changes = bool(sheet.per_status or sheet.per_cold or sheet.few_statuses)
        self.first_hit = sheet.first_hit and (sheet.first_hit[1 if weak else 0], sheet.first_hit[2])
        self.time = sheet.time
        self.sunder = sheet.sunder / sheet.enemy.armor if sheet.enemy.armor else 0


class Fight:
    def __init__(self, bullets, toughness, roll, statuses=0):
        self.bullets, self.roll = bullets, roll
        self.health, self.shields = toughness.health, toughness.shields
        self.half, self.whole = toughness.health / 2, True
        self.armor, self.overguard = toughness.armor, toughness.overguard
        self.stacks = {kind: deque() for kind in STACKS}
        self.until = {}  # {status effect: when the last one ends}
        self.ticks = {}  # {tenth of a second: {effect: [damage, damage to Overguard]}}
        self.gate = self.frozen = self.heat_until = -1.0
        self.heat_since = self.heat = self.heat_neutral = 0.0
        self.sundered, self.strip = 0.0, bullets[0].sheet.strip
        self.later = []  # [(when, times the damage, bullet)] for clouds and delayed explosions
        self.viral = self.magnetic = 1.0
        self.through = armor_lets_through(self.armor)
        self.done = {}  # {source: damage}

    def hurt(self, source, plain, toxin, bleed, neutral, now, weak=False):
        """Damage before armor and what amplifies it. Goes through Overguard, then shields, then health."""
        self.whole = False
        if self.overguard > 0:
            dealt = neutral * self.magnetic
            if dealt <= self.overguard:
                self.overguard -= dealt
                self.done[source] = self.done.get(source, 0) + dealt
                return
            self.done[source] = self.done.get(source, 0) + self.overguard
            left, self.overguard = 1 - self.overguard / dealt, 0
            plain, toxin, bleed = plain * left, toxin * left, bleed * left
        lost = 0.0
        if self.shields > 0:
            dealt = (plain + bleed) * self.magnetic
            if dealt < self.shields:
                self.shields -= dealt
                lost, plain, bleed = dealt, 0, 0
            else:
                left = (1 - self.shields / dealt) * (1 if weak else GATED)
                lost, self.shields, self.gate = self.shields, 0, now + GATE
                plain, bleed = plain * left, bleed * left
        elif now < self.gate and not weak:
            plain, bleed = plain * GATED, bleed * GATED
        dealt = ((plain + toxin) * self.through + bleed) * self.viral
        self.done[source] = self.done.get(source, 0) + lost + min(dealt, max(0, self.health))
        self.health -= dealt
        if self.health < 1e-6:  # what rounding leaves
            self.health = 0

    def look(self, now):
        """Bring what the status effects do up to date."""
        for line in self.stacks.values():
            while line and line[0] <= now:
                line.popleft()
        self.viral, self.magnetic = viral(len(self.stacks["Viral"])), viral(len(self.stacks["Magnetic"]))
        if self.armor:
            left = corrosive(len(self.stacks["Corrosive"])) * max(0, 1 - self.sundered)
            if self.strip:
                left *= max(0, 1 - self.strip * len(self.stacks["Puncture"]))
            if now < self.heat_until:
                left *= 1 - HEAT_STRIP[min(4, int((now - self.heat_since) * 2))]
            self.through = armor_lets_through(self.armor * left)

    def burn(self, now):
        """Everything that ticks up to now. Returns when the enemy died of it."""
        for at in sorted(at for at in self.ticks if at <= now * 10 + 1e-6):
            when = at / 10
            self.look(when)
            for kind, (amount, neutral) in self.ticks.pop(at).items():
                self.hurt(kind, 0 if kind in ("Slash", "Toxin") else amount, amount if kind == "Toxin" else 0,
                          amount if kind == "Slash" else 0, neutral, when)
            if self.health <= 0:
                return when
        return None

    def add(self, kind, times, bullet, now):
        """A new status effect. It counts from the next shot on."""
        time = bullet.time
        self.until[kind] = max(self.until.get(kind, 0), now + LASTS.get(kind, SECONDS) * time)
        if kind in STACKS:
            seconds, most = STACKS[kind]
            line = self.stacks[kind]
            if kind == "Cold":
                if now < self.frozen:
                    return
                if self.overguard > 0:
                    most = COLD_OVERGUARD
                elif len(line) >= most:
                    self.frozen = now + FROZEN * time
                    line.clear()
                    line.extend([self.frozen + seconds * time] * 3)
                    return
            if len(line) >= most:
                line.popleft()
            line.append(now + seconds * time)
            return
        if kind not in bullet.each:
            return
        amount, neutral = (x * times for x in bullet.each[kind])
        tenth, count = int(now * 10 + 1e-6), bullet.sheet.ticks(kind)
        if kind == "Heat":  # all of them tick together and last as long as the newest
            if now >= self.heat_until:
                self.heat = self.heat_neutral = 0.0
                self.heat_since = now
            for at in [at for at in self.ticks if "Heat" in self.ticks[at]]:
                del self.ticks[at]["Heat"]
            self.heat, self.heat_neutral = self.heat + amount, self.heat_neutral + neutral
            self.heat_until = now + SECONDS * time
            at = int(self.heat_since * 10 + 1e-6) + 10
            while at <= self.heat_until * 10 + 1e-6:
                if at > tenth:
                    self.ticks.setdefault(at, {})["Heat"] = [self.heat, self.heat_neutral]
                at += 10
            return
        first = tenth + (15 if kind == "Blast" else 0 if kind in ("Electricity", "Gas") else 10)
        for at in range(first, first + 10 * count, 10):
            entry = self.ticks.setdefault(at, {}).setdefault(kind, [0.0, 0.0])
            entry[0] += amount
            entry[1] += neutral

    def catch_up(self, now, statuses):
        """Everything that happens up to now by itself. Returns when the enemy died of it."""
        while self.later and self.later[0][0] <= now:
            when, times, bullet = self.later.pop(0)
            died = self.burn(when)
            if died is not None:
                return died
            self.look(when)
            self.shoot(when, times, statuses, (bullet,))
            if self.health <= 0:
                return when
        return self.burn(now)

    def fire(self, now, times, statuses):
        at_once = []
        for bullet in self.bullets:
            if bullet.wait or bullet.repeats > 1:
                self.later += [(now + bullet.wait + i, times, bullet) for i in range(bullet.repeats)]
            else:
                at_once.append(bullet)
        if len(at_once) < len(self.bullets):
            self.later.sort(key=lambda entry: entry[0])
        self.shoot(now, times, statuses, at_once)

    def shoot(self, now, times, statuses, bullets):
        roll, new = self.roll, []
        chance, damage, count = 0.05 * len(self.stacks["Puncture"]), cold(len(self.stacks["Cold"])), len(self.stacks["Cold"])
        if now < self.frozen:
            damage, count = 1.0, 10
        kinds = statuses
        for bullet in bullets:
            if bullet.changes and kinds == statuses:
                kinds += sum(1 for end in self.until.values() if end > now)
        for bullet in bullets:
            sheet, more = bullet.sheet, times
            if bullet.changes:
                bonus = sheet.per_status * kinds + sheet.per_cold * count
                more *= 1 + sheet.status_share * bonus / (1 if sheet.part.own_per_status else sheet.damage or 1)
            if self.health < self.half:
                more *= sheet.finishing
            likely = bullet.chance + (0 if bullet.area else chance)
            cold_or_few = (0 if bullet.area else damage) + (sheet.few_statuses if kinds < FEW else 0)
            step = (bullet.crit + cold_or_few) * bullet.double - 1
            number = bullet.whole + (roll() < bullet.extra)
            merged = 1
            if sheet.part.beam:  # one roll and one hit for all beams
                number, merged = min(1, number), number
            while number > 0:
                number -= 1
                chance_now, step_now = likely, step
                if self.whole and bullet.first_hit:
                    chance_now, step_now = bullet.first_hit[0], (bullet.first_hit[1] + cold_or_few) * bullet.double - 1
                tier = int(chance_now)
                tier += roll() < chance_now - tier
                if tier and sheet.crit_up and roll() < sheet.crit_up:
                    tier += 1
                if tier == 1 and sheet.duplicate and roll() < sheet.duplicate:
                    number += 1
                hit = more * (1 + tier * step_now) * merged
                if not tier and sheet.non_crit and roll() < 0.5:
                    hit *= 1 + 2 * sheet.non_crit
                self.hurt("Explosion" if bullet.area else "Hits", bullet.plain * hit, bullet.toxin * hit, 0,
                          bullet.neutral * hit, now, bullet.weak)
                self.sundered += bullet.sunder
                often = bullet.status * merged
                caused = int(often)
                caused += roll() < often - caused
                if sheet.extra_status and roll() < sheet.extra_status * min(1, often):
                    caused += 1
                found = []
                for _ in range(caused):
                    pick = roll()
                    for kind, bound in zip(bullet.kinds, bullet.bounds):
                        if pick < bound:
                            found.append(kind)
                            break
                for kind, often in bullet.forced:
                    found += [kind] * (int(often) + (roll() < often % 1))
                bleeds = False
                if bullet.on_impact and "Impact" in found:
                    for kind, often in bullet.on_impact.items():
                        if roll() < often:
                            found.append(kind)
                            bleeds |= kind == "Slash"
                if tier and sheet.on_crit and not bleeds and roll() < sheet.on_crit:
                    found.append("Slash")
                for kind in found:
                    new.append((kind, hit, bullet))
                    if bullet.empowered:
                        amount, neutral = bullet.empowered[kind]
                        self.hurt("Cascadia Empowered", amount, 0, 0, neutral, now, bullet.weak)
        for kind, hit, bullet in new:
            self.add(kind, hit, bullet, now)

    def run(self, clock, statuses):
        """(seconds, shots), or (None, shots) when the enemy survives."""
        used, now = 0, 0.0
        for now, times in clock:
            if now > LIMIT:
                return None, used
            died = self.catch_up(now, statuses)
            if died is not None:
                return died, used
            self.look(now)
            used += 1
            self.fire(now, times, statuses)
            if self.health <= 0:
                return now, used
        return self.catch_up(now + 2 * SECONDS, statuses), used


def simulate(setup, result, weak=False, projectiles=PROJECTILES):
    """The Kill of an enemy as tough as in the result."""
    fire = result.fire
    if not result.average and not result.effects:
        return Kill(failed="time", timed=bool(fire.rate))
    bullets = [Bullet(sheet, weak) for sheet in result.sheets]
    first, last = result.sheets[0].first, result.sheets[0].last
    roll, found, spent, done = random.Random(1).random, [], 0, {}
    per_shot = max(1.0, sum(b.whole + b.extra for b in bullets))
    while len(found) < MOST and (len(found) < FEWEST or spent < projectiles):
        fight = Fight(bullets, result.toughness, roll)
        seconds, used = fight.run(shots(fire, first, last), setup.statuses)
        found.append((math.inf if seconds is None else seconds, used))
        spent += used * per_shot
        for source, amount in fight.done.items():
            done[source] = done.get(source, 0) + amount
        if seconds is None and len(found) >= 3 and all(s == math.inf for s, _ in found):
            break
    found.sort()
    seconds, used = found[len(found) // 2]
    whole = sum(done.values()) or 1
    sources = {source: amount / whole for source, amount in sorted(done.items(), key=lambda d: -d[1]) if amount}
    if seconds == math.inf:
        return Kill(timed=bool(fire.rate), failed="ammo" if fire.timing.once and used < LIMIT * fire.rate - 1 else "time",
                    sources=sources)
    few = ()
    if used <= 4:
        needed = sorted(n for s, n in found if s != math.inf)
        few = tuple((n, sum(1 for x in needed if x <= n) / len(found)) for n in sorted(set(needed))[:3])
    return Kill(seconds, found[len(found) // 10][0], found[min(len(found) - 1, len(found) * 9 // 10)][0], used, few,
                bool(fire.rate), "", sources)
