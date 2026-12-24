"""How to get the parts that are still missing for something."""

from dataclasses import dataclass, field

from ..text import listed, plat
from . import advice


@dataclass
class Spot:
    """A mission that can give a relic with a missing part in it."""

    place: str
    kind: str
    rotation: str
    chance: float
    relics: list = field(default_factory=list)


@dataclass
class Goal:
    path: str
    name: str
    needs: list  # [(part, how many, how many there are, is it a prime part)]
    reached: bool
    cost: float  # of buying what is missing
    building: bool = False

    @property
    def total(self):
        return sum(count for _, count, _, _ in self.needs)

    @property
    def have(self):
        return sum(min(count, have) for _, count, have, _ in self.needs)

    @property
    def missing(self):
        return [part for part, count, have, _ in self.needs if have < count]

    @property
    def ready(self):
        return bool(self.needs) and not self.missing


def goal(inventory, prices, path):
    catalog = inventory.catalog
    needs = inventory.to_build(path)
    cost = sum(advice.fair_price(prices, catalog.price_name(part)) * (count - have)
               for part, count, have, _ in needs if have < count)
    return Goal(path, catalog.name(path), needs, path in inventory.goals and inventory.reached(path), cost,
                path in inventory.building)


def relics_with(catalog, part):
    """Relics as found (Intact) that can hold the part."""
    return [path for path, relic in catalog.relics.items()
            if relic["q"] == "Intact" and any(reward == part for reward, _, _ in relic["rw"])]


def spots(catalog, parts):
    """Missions by the chance that one reward is a relic with any of the parts, best first."""
    found = {}
    for path in {relic for part in parts for relic in relics_with(catalog, part)}:
        for node, rotation, chance in catalog.drops.get(path, ()):
            name, planet, kind = catalog.node(node)
            if name:
                spot = found.setdefault((node, rotation), (Spot(f"{name}, {planet}", kind, rotation, 0.0), node))[0]
                spot.chance += chance
                spot.relics.append(catalog.relics[path]["n"])
    # The same reward table is used by many missions; one of each kind is enough.
    best = {}
    for spot, _ in found.values():
        spot.relics.sort()
        key = (spot.kind, spot.rotation, tuple(spot.relics), round(spot.chance, 3))
        best.setdefault(key, spot)
    return sorted(best.values(), key=lambda s: (-s.chance, bool(s.rotation), s.place))


def source(inventory, prices, part):
    """A sentence on where a missing prime part comes from, starting with relics already owned."""
    catalog = inventory.catalog
    owned, farmable = set(), set()
    for path, relic in catalog.relics.items():
        if any(reward == part for reward, _, _ in relic["rw"]):
            if inventory.stacks.get(path):
                owned.add(relic["n"])
            elif not relic["v"]:
                farmable.add(relic["n"])
    price = advice.fair_price(prices, catalog.price_name(part))
    buy = f" Sells for {plat(price)}." if price else ""
    if owned:
        return f"In your {listed(sorted(owned))}.{buy}"
    return (f"From {listed(sorted(farmable))}." if farmable else "Only in vaulted relics.") + buy
