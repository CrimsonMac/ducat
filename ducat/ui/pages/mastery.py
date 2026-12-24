"""What still gives mastery, and how to get it."""

from dataclasses import dataclass

from PyQt6.QtWidgets import QHBoxLayout

from ...core import advice
from ...text import counted, listed, plat
from ..widgets import Column, Details, SearchBox, Table, beside, choice, label
from .base import Page

STATES = {"missing": "Missing", "ready": "Ready to build", "building": "In the Foundry", "ranking": "Not at max rank",
          "mastered": "Mastered"}
COLORS = {"ready": "good", "building": "note", "ranking": "note"}


@dataclass
class Gear:
    path: str
    name: str
    kind: str
    state: str
    rank: int
    cap: int
    have: int
    parts: int

    @property
    def progress(self):
        return self.have / self.parts if self.parts else -1


class MasteryPage(Page):
    key, title = "mastery", "Mastery"
    needs_inventory = True

    def build(self):
        bar = QHBoxLayout()
        self.search = SearchBox("Search gear")
        self.state = choice([("Not mastered", ""), *((text, key) for key, text in STATES.items())])
        self.count = label(muted=True)
        bar.addWidget(self.search, 1)
        bar.addWidget(self.state)
        bar.addWidget(self.count)
        self.box.addLayout(bar)
        self.table = Table([
            Column("Item", lambda r: r.name.casefold(), lambda r: r.name),
            Column("Type", lambda r: r.kind, width=130),
            Column("Status", lambda r: list(STATES).index(r.state), lambda r: STATES[r.state], width=130,
                   color=lambda r: COLORS.get(r.state, "")),
            Column("Rank", lambda r: r.rank / r.cap, lambda r: f"{r.rank}/{r.cap}", width=70, number=True),
            Column("Prime parts", lambda r: r.progress, lambda r: f"{r.have} of {r.parts}" if r.parts else "–",
                   width=105, number=True),
        ], lambda r: f"{r.name} {r.kind}", key=lambda r: r.path, sort=4)
        self.details = Details("Select an item to see its parts and where they come from.")
        self.box.addWidget(beside(self.table, self.details), 1)
        self.table.picked.connect(self._show)
        self.search.textChanged.connect(self.table.search)
        self.state.currentIndexChanged.connect(self._filter)

    def _filter(self):
        wanted = self.state.currentData()
        self.table.show_only(lambda r: r.state == wanted if wanted else r.state != "mastered")

    def refresh(self):
        inventory, rows = self.controller.inventory, []
        for path in inventory.to_master():
            item, state = self.controller.catalog.items[path], inventory.state(path)
            rank, cap = inventory.rank(path)
            have = parts = 0
            if state == "missing":
                if path in self.controller.catalog.sets:
                    for part, count, built in inventory.parts_of(path):
                        parts += count
                        have += min(count, inventory.have(part, built))
                if inventory.can_build(path):
                    state = "ready"
            rows.append(Gear(path, item["n"], item["k"], state, rank, cap, have, parts))
        done = sum(r.state == "mastered" for r in rows)
        self.count.setText(f"{done} of {counted(len(rows), 'item')} mastered")
        self.table.set_rows(rows)
        self._filter()

    def _show(self, gear):
        if gear is None:
            self.details.empty()
            return
        catalog, inventory = self.controller.catalog, self.controller.inventory
        needs = catalog.items[gear.path].get("mr")
        self.details.start(gear.name, f"{gear.kind}. {STATES[gear.state]}." + (
            f" Needs mastery rank {needs}." if needs else ""))
        blueprint = catalog.made_by.get(gear.path)
        if not blueprint:
            self.details.finish("This one is not built in the Foundry.")
            return
        parts = inventory.parts_of(gear.path) if gear.path in catalog.sets else []
        prime = {part for part, _, _ in parts}
        built_from = {built: part for part, _, built in parts if built}
        self.details.section("Needed to build")
        for path, count in [(blueprint, 1), *catalog.recipes[blueprint]["in"]]:
            part = built_from.get(path, path)
            have = inventory.have(part, path if part != path else None) + inventory.owned.get(path, 0)
            enough = have >= count
            self.details.line(catalog.name(part), f"{have:,} of {count:,}", right_color="good" if enough else "bad",
                              note="" if enough or part not in prime else self._source(part))
        self.details.finish()

    def _source(self, part):
        """Where a missing part comes from, starting with relics already owned."""
        c = self.controller
        owned, farmable = set(), set()
        for path, relic in c.catalog.relics.items():
            if any(reward == part for reward, _, _ in relic["rw"]):
                if c.inventory.stacks.get(path):
                    owned.add(relic["n"])
                elif not relic["v"]:
                    farmable.add(relic["n"])
        price = advice.fair_price(c.prices, c.catalog.price_name(part))
        buy = f" Sells for {plat(price)}." if price else ""
        if owned:
            return f"In your {listed(sorted(owned))}.{buy}"
        return (f"From {listed(sorted(farmable))}." if farmable else "Only in vaulted relics.") + buy
