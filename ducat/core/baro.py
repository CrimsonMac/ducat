"""What Baro Ki'Teer sells, and what of it is worth your ducats."""

import datetime
from dataclasses import dataclass, field

from ..data.world import baro_day
from . import advice

DUCATS = "/Lotus/Types/Items/MiscItems/PrimeBucks"
GOOD_DEAL = 12  # platinum for 100 ducats; cheap prime parts are worth about 10
LONG_AGO = 300  # days
KINDS = {"Primed Mod": "Mod", "Cosmetic": "Cosmetic"}


@dataclass
class Ware:
    name: str
    kind: str
    ducats: int
    credits: int
    path: str = ""
    owned: int = None  # None: not known
    price: float = 0.0  # platinum
    per_day: float = 0.0
    dates: list = field(default_factory=list)  # earlier visits he brought it, oldest first
    always: bool = False
    known: bool = True  # is there a history to compare with?
    why: str = ""
    score: float = 0.0

    @property
    def new(self):
        return self.known and not self.dates and not self.always

    @property
    def last(self):
        return self.dates[-1] if self.dates else ""

    @property
    def deal(self):
        """Platinum for 100 ducats."""
        return self.price / self.ducats * 100 if self.ducats else 0.0

    @property
    def gap(self):
        """Days between two visits with it, on average."""
        if len(self.dates) < 2:
            return 0
        first, last = map(datetime.date.fromisoformat, (self.dates[0], self.dates[-1]))
        return (last - first).days / (len(self.dates) - 1)


def judge(ware, inventory, today):
    """Fill in why something is worth buying, most important reason first, and how much."""
    item = inventory.catalog.items.get(ware.path, {}) if inventory else {}
    away = (datetime.date.fromisoformat(today) - datetime.date.fromisoformat(ware.last)).days if ware.last else 0
    reasons = []
    if item.get("m") and inventory.state(ware.path) == "missing":
        reasons.append(("For mastery", 100))
    elif item.get("k") == "Mod" and not ware.owned:
        reasons.append(("Mod you don't have", 80 + min(15, ware.price / 10)))
    sells = ware.deal >= GOOD_DEAL and ware.per_day >= advice.MIN_SALES
    if sells:
        reasons.append(("Sells well", 30 + min(30, ware.deal)))
    if ware.new:
        reasons.append(("First time", 25))
    elif away >= LONG_AGO and not ware.always:
        reasons.append(("Rarely here", 15 + min(10, away / 200)))
    if ware.owned and not sells:
        reasons = []
    ware.why = reasons[0][0] if reasons else "You have it" if ware.owned else ""
    ware.score = reasons[0][1] + sum(points / 10 for _, points in reasons[1:]) if reasons else -1 if ware.owned else 0


def make(name, path, kind, ducats, credits, catalog, prices, inventory, history, before):
    past = history.item(name) if history else None
    item = catalog.items.get(path, {})
    quote = prices.quote(item["p"], "0" if item["k"] == "Mod" else "") if item.get("p") else None
    if not kind or kind == "Other":
        kind = (past or {}).get("k") or item.get("k") or "Cosmetic"
    ware = Ware(name, KINDS.get(kind, kind), ducats, credits, path, inventory.owns(path) if inventory and path else None,
                quote.price if quote else 0.0, quote.per_day if quote else 0.0,
                history.dates(name, before) if history else [], bool(past and past.get("a")), bool(history))
    judge(ware, inventory, before)
    return ware


def on_sale(world, catalog, prices, inventory=None, history=None):
    """What he has with him now."""
    today = baro_day(world.baro[0]) if world.baro else ""
    return [make(catalog.name(path), path, catalog.items.get(path, {}).get("k", ""), ducats, credits, catalog, prices,
                 inventory, history, today) for path, ducats, credits in world.wares]


def ever_sold(history, catalog, prices, inventory, today, visit=""):
    """Everything he ever brought, or what he had on one visit."""
    paths = {}
    for path, item in catalog.items.items():
        paths.setdefault(item["n"].casefold(), path)
    for path, name in catalog.names.items():
        paths.setdefault(name.casefold(), path)
    return [make(e["n"], paths.get(e["n"].casefold(), ""), e.get("k", ""), e.get("d", 0), e.get("c", 0), catalog, prices,
                 inventory, history, today)
            for e in history.items.values() if not visit or visit in [history.days[i] for i in e["v"]]]


def spare_ducats(inventory, prices):
    """Ducats for the spare parts that sell for little platinum."""
    return sum(s.ducats * s.count for s in advice.sales(inventory, prices)
               if s.ducats and not s.is_set and s.price < advice.JUNK_PRICE)
