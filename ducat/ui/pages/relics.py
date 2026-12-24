"""Owned relics, best to open first."""

from PyQt6.QtWidgets import QHBoxLayout

from ...core import advice
from ...text import number, percent, plat
from ..widgets import Column, Details, SearchBox, Table, beside, choice
from .base import Page

ERAS = ("Lith", "Meso", "Neo", "Axi", "Requiem")
QUALITIES = list(advice.CHANCES)


class RelicsPage(Page):
    key, title = "relics", "Relics"
    needs_inventory = True

    def build(self):
        bar = QHBoxLayout()
        self.search = SearchBox("Search relics or rewards")
        self.era = choice([("All eras", ""), *((era, era) for era in ERAS)])
        self.wanted = choice([("All relics", False), ("With a part I need", True)])
        bar.addWidget(self.search, 1)
        bar.addWidget(self.era)
        bar.addWidget(self.wanted)
        self.box.addLayout(bar)
        self.table = Table([
            Column("Relic", lambda r: (ERAS.index(r.era) if r.era in ERAS else 9, r.name), lambda r: r.name,
                   color=lambda r: r.era),
            Column("Refinement", lambda r: QUALITIES.index(r.quality), lambda r: r.quality, width=105),
            Column("Owned", lambda r: r.count, lambda r: number(r.count), width=75, number=True),
            Column("Per run", lambda r: r.value, lambda r: plat(r.value), width=80, number=True,
                   tip="Platinum one run is worth on average"),
            Column("Needed part", lambda r: r.wanted_chance,
                   lambda r: percent(r.wanted_chance) if r.wanted else "–", width=110, number=True,
                   color=lambda r: "good" if r.wanted else "", tip="Chance of a part you still need"),
            Column("Score", lambda r: r.score, lambda r: f"{r.score:.0f}", width=70, number=True,
                   tip="Platinum per run, where a part you need counts for its price plus 10,\nor plus 60 when it is for one of your goals"),
        ], self._words, key=lambda r: r.path, sort=5)
        self.details = Details("Select a relic to see what is in it.")
        self.box.addWidget(beside(self.table, self.details), 1)
        self.table.picked.connect(self._show)
        self.search.textChanged.connect(self.table.search)
        self.era.currentIndexChanged.connect(self._filter)
        self.wanted.currentIndexChanged.connect(self._filter)

    def _words(self, plan):
        name = self.controller.catalog.name
        return " ".join([plan.name, plan.quality, *(name(path) for path, *_ in plan.rewards)])

    def _filter(self):
        era, wanted = self.era.currentData(), self.wanted.currentData()
        self.table.show_only(lambda r: (not era or r.era == era) and (not wanted or bool(r.wanted)))

    def refresh(self):
        self.table.set_rows(advice.relic_plans(self.controller.inventory, self.controller.prices))

    def _show(self, plan):
        if plan is None:
            self.details.empty()
            return
        self.details.start(f"{plan.name} Relic", f"{plan.quality}, {'vaulted' if plan.vaulted else 'still drops'}. "
                                                 f"You have {plan.count}.")
        wanted = {path for path, _ in plan.wanted}
        self.details.section("Rewards")
        for path, count, rarity, chance, price in plan.rewards:
            name = (f"{count}× " if count > 1 else "") + self.controller.catalog.name(path)
            self.details.line(name, plat(price), rarity,
                              note=percent(chance) + (", for one of your goals" if path in plan.for_goals else
                                                     ", you need this" if path in wanted else ""))
        self.details.finish()
