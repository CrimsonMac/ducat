"""Baro Ki'Teer: what he sells now, and what he brought before."""

import datetime
import time

from PyQt6.QtWidgets import QHBoxLayout

from ...core import baro
from ...data import baro as records
from ...data.world import baro_day
from ...text import MONTHS, counted, date, number, plat, span
from ..widgets import Column, Details, SearchBox, Table, beside, choice, label
from .base import Page

VISITS = 30  # in the list to choose from
DATES = 12  # shown for one item


def written(day):
    """13 Nov 2026"""
    then = datetime.date.fromisoformat(day)
    return f"{then.day} {MONTHS[then.month - 1]} {then.year}"


def since(day, now=None):
    days = ((now or datetime.date.today()) - datetime.date.fromisoformat(day)).days
    if days < 60:
        return counted(days // 7, "week") if days >= 7 else counted(max(1, days), "day")
    return counted(round(days / 30.4), "month") if days < 700 else f"{days / 365:.1f} years"


class BaroPage(Page):
    key, title = "baro", "Baro"
    watches = ("inventory", "world")

    def build(self):
        self.history, self.loading, self.failed = None, False, False
        self.where = label(bold=True, bigger=1)
        self.money = label(muted=True)
        self.box.addWidget(self.where)
        self.box.addWidget(self.money)
        bar = QHBoxLayout()
        self.search = SearchBox("Search his wares")
        self.which = choice([("On sale now", "now"), ("Everything he ever brought", "ever")])
        self.count = label(muted=True)
        for widget, share in ((self.search, 1), (self.which, 0), (self.count, 0)):
            bar.addWidget(widget, share)
        self.box.addLayout(bar)
        self.table = Table([
            Column("Item", lambda w: w.name.casefold(), lambda w: w.name),
            Column("Ducats", lambda w: w.ducats, lambda w: number(w.ducats), width=68, number=True),
            Column("Owned", lambda w: -1 if w.owned is None else w.owned,
                   lambda w: "?" if w.owned is None else number(w.owned), width=68, number=True,
                   tip="?: cosmetics are known after the game's next inventory download"),
            Column("Price", lambda w: w.price, lambda w: plat(w.price), width=62, number=True,
                   color=lambda w: "muted" if w.per_day < 1 else "", tip="What players pay for it in platinum"),
            Column("Per 100", lambda w: w.deal, lambda w: plat(w.deal), width=75, number=True,
                   tip="Platinum you get for 100 ducats if you sell it on"),
            Column("Last here", lambda w: w.last, self._last, width=88, number=True),
            Column("Why buy it", lambda w: w.score, lambda w: w.why or "–", width=140,
                   color=lambda w: "good" if w.score >= 80 else "muted" if w.score < 0 else ""),
        ], lambda w: f"{w.name} {w.kind} {w.why}", key=lambda w: w.name, sort=6)
        self.details = Details("Select something to see when he brought it before.")
        self.box.addWidget(beside(self.table, self.details, (3, 1)), 1)
        self.table.picked.connect(self._show)
        self.search.textChanged.connect(lambda text: (self.table.search(text), self._count()))
        self.which.currentIndexChanged.connect(self._fill)

    @staticmethod
    def _last(ware):
        return "always" if ware.always else since(ware.last) if ware.last else "never" if ware.known else "–"

    def opened(self):
        if self.history or self.loading:
            return
        self.loading = True

        def loaded(result, error):
            self.loading, self.failed = False, bool(error)
            if result:
                self.history = result
                self.which.blockSignals(True)
                for day in reversed(result.days[-VISITS:]):
                    self.which.addItem(written(day), day)
                self.which.blockSignals(False)
            if self.controller.catalog:
                self.refresh()

        self.controller.jobs.run(records.load, loaded)

    def refresh(self):
        c, now = self.controller, time.time()
        visit = c.world.baro if c.world else None
        here = bool(visit and visit[0] <= now < visit[1])
        if not visit:
            text = "It could not be loaded where he is." if c.world_failed else "Looking for him…"
        else:
            name, planet, _ = c.catalog.node(visit[2])
            place = ", ".join(x for x in (name, planet) if x) or "a relay"
            text = f"Baro Ki'Teer is at {place} for another {span(visit[1] - now)}" if here else \
                f"Baro Ki'Teer comes to {place} on {date(visit[0])}, in {span(visit[0] - now)}"
        self.where.setText(text)
        self.money.setText("")
        if c.inventory:
            self.money.setText(f"You have {c.inventory.count(baro.DUCATS):,} ducats. Spare parts that sell for little are "
                               f"worth another {baro.spare_ducats(c.inventory, c.prices):,}.")
        self.money.setVisible(bool(c.inventory))
        if self.which.currentData() == "now" and visit and not here and self.history:
            self.which.setCurrentIndex(self.which.findData("ever"))  # fills the table too
        else:
            self._fill()

    def tick(self):
        self.refresh()

    def _fill(self):
        c, which = self.controller, self.which.currentData()
        if which == "now":
            wares = baro.on_sale(c.world, c.catalog, c.prices, c.inventory, self.history) if c.world else []
        elif self.history and c.catalog:
            today = baro_day(time.time() + 86400)  # today counts as well
            wares = baro.ever_sold(self.history, c.catalog, c.prices, c.inventory, today, "" if which == "ever" else which)
        else:
            wares = []
        self.table.set_rows(wares)
        self._count()

    def _count(self):
        self.count.setText("Loading earlier visits…" if self.loading else counted(self.table.shown(), "item"))

    def _show(self, ware):
        d = self.details
        if ware is None:
            d.empty()
            return
        d.start(ware.name, ware.kind)
        d.line("Costs", f"{ware.ducats:,} ducats")
        d.line("and", f"{ware.credits:,} credits")
        if ware.owned is not None:
            d.line("You have", number(ware.owned))
        if ware.price:
            d.line("Players pay", plat(ware.price), note=f"{ware.per_day:.1f} sold a day")
        if self.controller.inventory and ware.ducats:
            short = ware.ducats - self.controller.inventory.count(baro.DUCATS)
            if short > 0:
                d.line("Ducats you still need", number(short))
        d.section("Earlier visits")
        if ware.always:
            d.finish("He always has it.")
        elif not ware.known:
            d.finish("They could not be loaded." if self.failed else "Loading…")
        elif ware.new:
            d.finish("He never brought it before.")
        else:
            gap = f", every {round(ware.gap / 7)} weeks on average" if ware.gap >= 7 else ""
            d.finish(f"{counted(len(ware.dates), 'time')}{gap}.", stretch=False)
            for day in ware.dates[:-DATES - 1:-1]:
                d.line(written(day))
            if len(ware.dates) > DATES:
                d.line(f"and {len(ware.dates) - DATES} more, the first on {written(ware.dates[0])}")
            d.finish()
