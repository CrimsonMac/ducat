"""Things to build, what is missing for them and where that comes from."""

from PyQt6.QtWidgets import QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from ...core import goals
from ...text import counted, percent, plat
from ..widgets import Column, Details, Picker, Table, beside, label
from .base import Page

PLACES = 6


def standing(goal):
    if goal.reached:
        return "In the Foundry" if goal.building else "Done"
    return "Ready to build" if goal.ready else counted(len(goal.missing), "part") + " missing"


class GoalsPage(Page):
    key, title = "goals", "Goals"

    def build(self):
        bar = QHBoxLayout()
        self.picker = Picker("Type something you want to build")
        self.search = self.picker.lineEdit()
        self.picker.activated.connect(self._add)
        self.about = label(muted=True)
        bar.addWidget(self.picker, 1)
        bar.addWidget(self.about, 1)
        self.box.addLayout(bar)
        self.table = Table([
            Column("Goal", lambda g: g.name.casefold(), lambda g: g.name),
            Column("Parts", lambda g: g.have / max(1, g.total), lambda g: "–" if g.reached else f"{g.have} of {g.total}", width=80, number=True),
            Column("To buy", lambda g: 0 if g.reached else g.cost,
                   lambda g: plat(0 if g.reached else g.cost), width=80, number=True,
                   tip="What the missing prime parts cost to buy"),
            Column("", lambda g: (g.reached, not g.ready, len(g.missing)), standing, width=140,
                   color=lambda g: "good" if g.ready or g.reached else ""),
        ], lambda g: g.name, key=lambda g: g.path, descending=False)
        side = QWidget()
        column = QVBoxLayout(side)
        column.setContentsMargins(0, 0, 0, 0)
        self.details = Details("Add something above, then select it to see what is missing and where to get it.")
        self.drop = QPushButton("Remove this goal")
        self.drop.clicked.connect(self._remove)
        column.addWidget(self.details, 1)
        column.addWidget(self.drop)
        self.box.addWidget(beside(self.table, side, (4, 3)), 1)
        self.table.picked.connect(self._show)
        self.shown = None

    def refresh(self):
        c, inventory = self.controller, self.controller.goals_inventory
        chosen = c.config["goals"]
        self.about.setText("" if c.inventory else "Connect your inventory on the Today page to count what you have.")
        items = [(item["n"], path) for path, item in c.catalog.items.items()
                 if item.get("m") and path in c.catalog.made_by and path not in chosen]
        self.picker.fill(sorted(items))
        self.table.set_rows([goals.goal(inventory, c.prices, path) for path in chosen if path in c.catalog.items])

    def _add(self):
        path = self.picker.currentData()
        if path:
            self.controller.set_goal(path, True)
            self.table.select(path)

    def _remove(self):
        if self.shown:
            self.controller.set_goal(self.shown.path, False)

    def _show(self, goal):
        self.shown = goal
        self.drop.setVisible(goal is not None)
        d, c = self.details, self.controller
        if goal is None:
            d.empty()
            return
        inventory, name = c.goals_inventory, c.catalog.name
        d.start(goal.name, standing(goal) + ".")
        d.section("What it is made of")
        for part, count, have, prime in goal.needs:
            enough = have >= count
            d.line(name(part), f"{min(have, count):,} of {count:,}", right_color="good" if enough else "",
                   note=goals.source(inventory, c.prices, part) if prime and not enough else "")
        prime = [part for part, count, have, is_prime in goal.needs if is_prime and have < count]
        spots = goals.spots(c.catalog, prime)[:PLACES] if not goal.reached else []
        if spots:
            d.section("Where to farm the relics")
            for spot in spots:
                d.line(f"{spot.place} ({spot.kind})", percent(spot.chance),
                       note=(f"Rotation {spot.rotation}: " if spot.rotation else "") + ", ".join(spot.relics))
            d.finish("The chance that one reward is a relic that can hold a missing part. Bounties are not included.")
        else:
            d.finish("No mission drops the relics for it right now." if prime and not goal.reached else "")
