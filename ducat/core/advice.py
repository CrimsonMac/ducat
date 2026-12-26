"""Turns inventory, prices and live missions into a short list of what to do."""

import time
from dataclasses import dataclass, field

from ..text import counted, listed, percent

# Chance of one particular reward of each rarity (three commons, two uncommons, one rare).
CHANCES = {
    "Intact": {"COMMON": 0.7600 / 3, "UNCOMMON": 0.11, "RARE": 0.02},
    "Exceptional": {"COMMON": 0.70 / 3, "UNCOMMON": 0.13, "RARE": 0.04},
    "Flawless": {"COMMON": 0.60 / 3, "UNCOMMON": 0.17, "RARE": 0.06},
    "Radiant": {"COMMON": 0.50 / 3, "UNCOMMON": 0.20, "RARE": 0.10},
}
# Quick missions first when several fissures take the same relic.
QUICK = ("MT_CAPTURE", "MT_EXTERMINATION", "MT_RESCUE", "MT_SABOTAGE")
MIN_SALES = 3  # a day; what sells less often is not worth waiting for
MIN_PRICE = 5
JUNK_PRICE = 8
SOON = 5 * 60
GOAL_BONUS = 60  # platinum a part for a goal counts for on top of its price


def fair_price(prices, name, variant=""):
    return prices.price(name, variant)


def worth(price, per_day, count):
    """Platinum for the copies that can really be sold: no more than everyone together sells in a day."""
    return price * min(count, max(1, int(per_day)))


def owned_value(inventory, prices, path, name):
    """What the copies of something can be sold for. Ranked mods and arcanes count at the price for their rank."""
    def value(count, *variants):
        quotes = [quote for variant in variants if (quote := prices.quote(name, variant))]
        best = max(quotes, key=lambda quote: quote.price, default=None)
        return worth(best.price, best.per_day, count) if best else 0

    ranks = inventory.upgrades.get(path)
    if ranks:
        return sum(value(count, "0", rank) for rank, count in ranks.items())
    relic = inventory.catalog.relics.get(path)
    return value(inventory.count(path), relic["q"].lower() if relic else "")


def worth_selling(inventory, prices):
    """The sales worth the trouble of a trade, of things that people do buy."""
    return [s for s in sales(inventory, prices) if s.price >= MIN_PRICE and s.per_day >= MIN_SALES]


@dataclass
class RelicPlan:
    path: str
    name: str
    era: str
    quality: str
    count: int
    vaulted: bool
    value: float  # platinum one run is worth on average
    wanted: list = field(default_factory=list)  # [(part, chance)] still needed
    rewards: list = field(default_factory=list)  # [(path, count, rarity, chance, price)]
    for_goals: set = field(default_factory=set)  # parts of these that a goal needs

    @property
    def wanted_chance(self):
        return sum(chance for _, chance in self.wanted)

    @property
    def score(self):
        prices = {path: price for path, _, _, _, price in self.rewards}
        # A part you need saves its price and the trade for it.
        return self.value + sum(chance * (prices[path] + (GOAL_BONUS if path in self.for_goals else 10))
                                for path, chance in self.wanted)


def relic_plans(inventory, prices):
    plans = []
    catalog = inventory.catalog
    goals = {part for goal in inventory.goals if not inventory.reached(goal)
             for part, count, have, _ in inventory.to_build(goal) if have < count}
    for path, count in inventory.stacks.items():
        relic = catalog.relics.get(path)
        if not relic:
            continue
        rewards, wanted, value = [], [], 0.0
        for reward, amount, rarity in relic["rw"]:
            chance = CHANCES[relic["q"]][rarity]
            price = fair_price(prices, catalog.price_name(reward)) * amount
            value += chance * price
            rewards.append((reward, amount, rarity, chance, price))
            if inventory.missing(reward):
                wanted.append((reward, chance))
        rewards.sort(key=lambda r: r[3])
        wanted.sort(key=lambda w: w[1])
        plans.append(RelicPlan(path, relic["n"], relic["era"], relic["q"], count, bool(relic["v"]),
                               value, wanted, rewards, goals.intersection(p for p, _ in wanted)))
    plans.sort(key=lambda p: -p.score)
    return plans


@dataclass
class Sale:
    path: str
    name: str
    count: int
    price: float
    per_day: float  # copies sold a day, by everyone
    trend: float
    ducats: int = 0
    is_set: bool = False

    @property
    def total(self):
        return worth(self.price, self.per_day, self.count)


def sales(inventory, prices):
    """Everything spare that sells, best first. Full sets are offered as sets when that pays more."""
    catalog, spare = inventory.catalog, {}
    for path in list(inventory.stacks) + list(inventory.upgrades):
        for variant, count in inventory.spare(path):
            spare[path, variant] = count
    found = []

    def offer(path, name, variant, count, is_set=False):
        quote = prices.quote(name, variant) if name else None
        if quote and quote.price and count > 0:
            found.append(Sale(path, name, count, quote.price, quote.per_day, quote.trend, catalog.ducats(path), is_set))

    for result, set_name in catalog.sets.items():
        parts = inventory.parts_of(result)
        if len(parts) < 2 or any(catalog.items[p]["k"] != "Prime part" for p, _, _ in parts):
            continue
        # A set made from other finished primes cannot be put together from parts.
        if any(catalog.items.get(p, {}).get("m") for p, _ in catalog.recipes[catalog.made_by[result]]["in"]):
            continue
        whole = min(spare.get((p, ""), 0) // each for p, each, _ in parts)
        apart = sum(fair_price(prices, catalog.price_name(p)) * each for p, each, _ in parts)
        if whole and fair_price(prices, set_name) > apart:
            offer(result, set_name, "", whole, True)
            for p, each, _ in parts:
                spare[p, ""] -= whole * each
    for (path, variant), count in spare.items():
        offer(path, catalog.price_name(path), variant, count)
    # What sells quickly for a decent price comes before a rare item nobody asks for.
    found.sort(key=lambda s: -s.price * min(s.count, 3) * min(1.0, 0.25 + s.per_day / 20))
    return found


@dataclass
class Tip:
    kind: str  # relic, claim, build, sell, baro, rank
    title: str
    detail: str
    page: str = ""
    until: float = 0.0
    extra: list = field(default_factory=list)


def best_fissure(fissures, era, now):
    fits = [f for f in fissures if f.takes(era) and not f.storm and f.closes - now > SOON]
    # Normal before Steel Path: the same reward for less time.
    return min(fits, default=None, key=lambda f: (
        f.kind not in QUICK, f.steel_path, QUICK.index(f.kind) if f.kind in QUICK else 0, -f.closes))


def place(catalog, fissure):
    name, planet, kind = catalog.node(fissure.node, fissure.kind)
    where = ", ".join(x for x in (name, planet) if x)
    return f"{kind or 'Mission'} on {where}" if where else kind


def _offers(inventory, prices, world):
    """What he has that is still missing, as a line for his tip."""
    from .baro import on_sale
    wanted = sorted((w for w in on_sale(world, inventory.catalog, prices, inventory) if w.score >= 80),
                    key=lambda w: -w.score)
    return [f"He has {listed(w.name for w in wanted)}, which you don't have."] if wanted else []


def tips(inventory, prices, world, now=None):
    now = now or time.time()
    catalog, out = inventory.catalog, []

    ready = [r for r, done in inventory.building.items() if done and done <= now]
    if ready:
        out.append(Tip("claim", f"Claim {counted(len(ready), 'finished item')} in the Foundry",
                       listed(catalog.name(r) for r in ready)))

    if world:
        seen = set()
        for plan in relic_plans(inventory, prices):
            if plan.era in seen or len(seen) == 3:
                continue
            fissure = best_fissure(world.open_fissures(now), plan.era, now)
            if not fissure or (plan.value < 1 and not plan.wanted):
                continue
            seen.add(plan.era)
            steel = " (Steel Path)" if fissure.steel_path else ""
            if plan.wanted:
                for_goal = [w for w in plan.wanted if w[0] in plan.for_goals]
                part, chance = max(for_goal or plan.wanted, key=lambda w: w[1])
                if for_goal:
                    why = f"{percent(chance)} chance of {catalog.name(part)}, for one of your goals."
                else:
                    why = f"{percent(plan.wanted_chance)} chance of a part you need, like {catalog.name(part)}."
            else:
                why = f"Worth about {plan.value:.0f} platinum a run."
            out.append(Tip("relic", f"Open {plan.name} {plan.quality}", f"{why} You have {plan.count}.", "relics",
                           fissure.closes, [f"{fissure.era} fissure: {place(catalog, fissure)}{steel}"]))

    craftable = [p for p, item in catalog.items.items()
                 if item.get("m") and item["k"] != "Weapon part" and inventory.state(p) == "missing"
                 and inventory.can_build(p)]
    if craftable:
        craftable.sort(key=lambda p: ("Prime" not in catalog.name(p), catalog.name(p)))
        out.append(Tip("build", f"Build {catalog.name(craftable[0])}" if len(craftable) == 1
                       else f"Build {len(craftable)} new items for mastery",
                       f"You have everything for {listed(catalog.name(p) for p in craftable)}.", "mastery"))

    selling = worth_selling(inventory, prices)
    if selling:
        rising = [s for s in selling if s.trend >= 0.2 and s.price >= 2 * MIN_PRICE and s.per_day >= 10]
        if rising:
            top = max(rising, key=lambda s: s.price * s.trend)
            out.append(Tip("sell", f"Sell {top.name} now",
                           f"{top.price:.0f} platinum, {percent(top.trend)} above its usual price. "
                           f"You have {top.count} spare.", "collection"))
        out.append(Tip("sell", f"Sell spares worth {sum(s.total for s in selling):,.0f} platinum",
                       "Start with " + listed(f"{s.name} ({s.price:.0f}p)" for s in selling) + ".", "collection"))

    if world and world.baro and now < world.baro[1]:
        junk = [s for s in sales(inventory, prices) if s.ducats and not s.is_set and s.price < JUNK_PRICE]
        ducats = sum(s.ducats * s.count for s in junk)
        here = world.baro[0] <= now
        name, planet, _ = catalog.node(world.baro[2])
        where = ", ".join(x for x in (name, planet) if x) or "a relay"
        if here or world.baro[0] - now < 3 * 86400:
            out.append(Tip("baro", f"Baro Ki'Teer is at {where}" if here else f"Baro Ki'Teer is coming to {where}",
                           (f"Your spares under {JUNK_PRICE} platinum are worth {ducats:,} ducats." if ducats
                            else "You have no cheap spare parts to trade in."), "baro",
                           world.baro[1] if here else world.baro[0], _offers(inventory, prices, world) if here else []))

    close = []
    for path in inventory.owned:
        item = catalog.items.get(path)
        if item and item.get("m") and not inventory.mastered(path):
            rank, cap = inventory.rank(path)
            close.append((cap - rank, catalog.name(path), rank, cap))
    if close:
        close.sort()
        out.append(Tip("rank", f"Rank up {counted(len(close), 'item')} you already own",
                       "Closest: " + listed(f"{name} ({rank}/{cap})" for _, name, rank, cap in close) + ".", "mastery"))
    return out
