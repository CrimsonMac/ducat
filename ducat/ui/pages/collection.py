"""Everything owned, and what it sells for."""

from dataclasses import dataclass

from PyQt6.QtWidgets import QHBoxLayout, QStackedWidget

from ...core import advice, riven
from ...text import counted, number, plat
from ..widgets import Column, Details, SearchBox, Table, beside, choice, label
from .base import Page

RIVEN = "Riven"
KINDS = (("All types", None), ("Prime parts", "Prime part"), ("Mods", "Mod"), ("Rivens", RIVEN), ("Arcanes", "Arcane"),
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
    card: riven.Riven = None  # only for Rivens


class CollectionPage(Page):
    key, title = "collection", "Collection"

    def build(self):
        self.had_inventory = None
        self.rivens = None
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
        self.riven_table = Table([
            Column("Riven", lambda r: (not r.weapon, r.title.casefold()), lambda r: r.title, width=200),
            Column("Stats at rank 8", lambda r: r.summary, lambda r: r.summary,
                   tip="What the card says once the Riven is fully ranked"),
            Column("Rank", lambda r: r.rank, lambda r: str(r.rank) if r.stats else "–", width=60, number=True),
        ], lambda r: f"{r.title} {r.kind} {r.summary} {' '.join(stat.best for stat in r.stats)}", key=lambda r: r.key, descending=False)
        self.tables = QStackedWidget()
        self.tables.addWidget(self.table)
        self.tables.addWidget(self.riven_table)
        self.details = Details("Select a Riven to see its card.")
        self.details.hide()
        self.box.addWidget(beside(self.tables, self.details, (8, 3)), 1)
        self.table.picked.connect(lambda row: self._show(row.card if row else None))
        self.riven_table.picked.connect(self._show)
        self.search.textChanged.connect(self._search)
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
        self.rivens = riven.owned(c.inventory.raw, c.catalog) if c.inventory else None
        self.riven_table.set_rows(self.rivens or [])
        self.table.set_rows([row for path, item in c.catalog.items.items() if (row := self._row(path, item))]
                            + [Item(f"riven {r.key}", r.title, RIVEN, 1, 0, 0, 0, 0.0, 0, 0, False, r)
                               for r in self.rivens or () if r.stats])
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

        rivens = kind == RIVEN
        self.which.setEnabled(not rivens)  # Rivens have no market price, and no two are the same
        self.tables.setCurrentWidget(self.riven_table if rivens else self.table)
        self.table.show_only(accept)
        shown = self.tables.currentWidget()
        row = shown.row_at(shown.currentIndex())
        self._show(row if rivens or not row else row.card)
        self._count()

    def _search(self, text):
        self.table.search(text)
        self.riven_table.search(text)
        self._count()

    def _count(self):
        if self.kind.currentData() != RIVEN:
            self.count.setText(counted(self.table.shown(), "item"))
        elif self.rivens is None:
            self.count.setText("Appear once Warframe downloads your inventory again" if self.controller.inventory
                               else "Needs your inventory")
        else:
            self.count.setText(counted(self.riven_table.shown(), "Riven"))

    def _show(self, one):
        """The card of a Riven, beside the table."""
        d = self.details
        d.setVisible(bool(one or self.kind.currentData() == RIVEN and self.rivens))
        if not one:
            d.empty()
            return
        if not one.stats:
            d.start(one.title, "Veiled" + (f", {one.copies:,} of them" if one.copies > 1 else ""))
            d.section("Challenge")
            d.line(one.task or "The game reveals it when you look at the Riven.",
                   f"{one.done} of {one.needed}" if one.task and one.needed > 1 else "")
            d.finish()
            return
        d.start(one.title, f"{one.kind}, rank {one.rank}")
        d.section(f"Stats at rank {riven.TOP}" if one.rank < riven.TOP else "Stats")
        for stat in one.stats:
            d.line(stat.best, color="bad" if stat.drawback else "",
                   note=f"Can roll {stat.low} to {stat.high}" if stat.low else "Newer than Ducat's item data")
        if one.rank < riven.TOP:
            d.section(f"Now, at rank {one.rank}")
            for stat in one.stats:
                d.line(stat.text, color="bad" if stat.drawback else "")
        d.section("Card")
        if one.mastery:
            d.line("Mastery rank", str(one.mastery))
        if one.polarity:
            d.line("Polarity", one.polarity)
        d.line("Cycled", counted(one.cycled, "time") if one.cycled else "never")
        if one.used:
            d.section("Used on")
            for weapon, build in one.used:
                d.line(weapon, build)
        d.finish()
