"""Everything owned, and what it sells for."""

from dataclasses import dataclass

from PyQt6.QtWidgets import QHBoxLayout

from ...core import advice
from ...text import counted, number, plat
from ..widgets import Column, SearchBox, Table, choice, label
from .base import Page

KINDS = (("All types", None), ("Prime parts", "Prime part"), ("Mods", "Mod"), ("Arcanes", "Arcane"),
         ("Relics", "Relic"), ("Resources", "Resource"), ("Everything else", "other"))
NAMED = {kind for _, kind in KINDS}


@dataclass
class Item:
    path: str
    name: str
    kind: str
    owned: int
    spare: int
    price: float
    per_day: float
    trend: float
    ducats: int
    total: float
    tradable: bool


class CollectionPage(Page):
    key, title = "collection", "Collection"

    def build(self):
        self.had_inventory = None
        bar = QHBoxLayout()
        self.search = SearchBox("Search items")
        self.which = choice([("Owned", "owned"), ("Spare", "spare"), ("Everything tradable", "tradable")],
                            "Spare: copies you can sell without losing anything you still need")
        self.kind = choice(KINDS)
        self.count = label(muted=True)
        for widget, share in ((self.search, 1), (self.which, 0), (self.kind, 0), (self.count, 0)):
            bar.addWidget(widget, share)
        self.box.addLayout(bar)
        self.table = Table([
            Column("Item", lambda r: r.name.casefold(), lambda r: r.name),
            Column("Type", lambda r: r.kind, width=110),
            Column("Owned", lambda r: r.owned, lambda r: number(r.owned), width=80, number=True),
            Column("Spare", lambda r: r.spare, lambda r: number(r.spare), width=70, number=True,
                   tip="Copies you can sell without losing anything you still need"),
            Column("Price", lambda r: r.price, lambda r: plat(r.price), width=80, number=True,
                   color=lambda r: "muted" if r.per_day < 1 else "",
                   tip="Middle price of the latest sales, but no more than it is generally offered for.\n"
                       "Grey: less than one is sold a day, so the price says little"),
            Column("Sold a day", lambda r: r.per_day, self._per_day, width=95, number=True,
                   tip="Copies sold a day on warframe.market, by everyone together"),
            Column("Trend", lambda r: r.trend, self._trend, width=75, number=True,
                   color=lambda r: "good" if r.trend >= 0.1 else "bad" if r.trend <= -0.1 else "",
                   tip="Compared with the last seven days"),
            Column("Ducats", lambda r: r.ducats, lambda r: number(r.ducats), width=75, number=True),
            Column("Worth", lambda r: r.total, lambda r: plat(r.total), width=85, number=True,
                   tip="Your copies times the price, but no more copies than are sold in a day.\n"
                       "Ranked mods count at the price for their rank"),
        ], lambda r: f"{r.name} {r.kind}", key=lambda r: r.path, sort=8)
        self.box.addWidget(self.table, 1)
        self.search.textChanged.connect(lambda text: (self.table.search(text), self._count()))
        self.which.currentIndexChanged.connect(self._filter)
        self.kind.currentIndexChanged.connect(self._filter)

    @staticmethod
    def _per_day(row):
        return "–" if not row.per_day else f"{row.per_day:,.0f}" if row.per_day >= 10 else f"{row.per_day:.1f}"

    @staticmethod
    def _trend(row):
        return f"{row.trend * 100:+.0f}%" if abs(row.trend) >= 0.005 else "–"

    def refresh(self):
        c = self.controller
        if bool(c.inventory) != self.had_inventory:
            self.had_inventory = bool(c.inventory)
            self.which.setCurrentIndex(self.which.findData("owned" if c.inventory else "tradable"))
            self.table.sort_by(8 if c.inventory else 4)
        self.table.set_rows([row for path, item in c.catalog.items.items() if (row := self._row(path, item))])
        self._filter()

    def _row(self, path, item):
        c, name = self.controller, item.get("p")
        owned = c.inventory.count(path) if c.inventory else 0
        relic = c.catalog.relics.get(path)
        if not owned and (not name or relic and relic["q"] != "Intact"):
            return None
        variant = relic["q"].lower() if relic else "0" if item["k"] in ("Mod", "Arcane") else ""
        quote = c.prices.quote(name, variant) if name else None
        return Item(path, item["n"] + (f" ({relic['q']})" if relic and relic["q"] != "Intact" else ""), item["k"],
                    owned, sum(n for _, n in c.inventory.spare(path)) if owned else 0,
                    quote.price if quote else 0, quote.per_day if quote else 0,
                    quote.trend if quote else 0.0, item.get("d", 0),
                    advice.owned_value(c.inventory, c.prices, path, name) if owned else 0, bool(name))

    def _filter(self):
        kind, which = self.kind.currentData(), self.which.currentData()

        def accept(row):
            if kind and (row.kind in NAMED if kind == "other" else row.kind != kind):
                return False
            return row.tradable if which == "tradable" else row.spare > 0 if which == "spare" else row.owned > 0

        self.table.show_only(accept)
        self._count()

    def _count(self):
        self.count.setText(counted(self.table.shown(), "item"))
