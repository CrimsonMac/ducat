"""The five pages."""

import time
from dataclasses import dataclass

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QPushButton, QScrollArea, QVBoxLayout, QWidget

from ..controller import ago, span
from ..core import advice
from . import theme
from .widgets import Chips, Column, Details, Page, SearchBox, Table, clear, label

ERA_ORDER = {era: i for i, era in enumerate(theme.ERAS)}
RESULTS = {"done": "Completed", "failed": "Failed", "left": "Left early", "disconnected": "Lost connection"}
RESULT_COLORS = {"done": theme.GOOD, "failed": theme.BAD, "left": theme.MUTED, "disconnected": theme.BAD}


def plat(value):
    if not value:
        return "–"
    return f"{value:,.0f}p" if value >= 10 else f"{value:.1f}p".replace(".0p", "p")


def number(value):
    return f"{value:,}" if value else "–"


class TipCard(QFrame):
    clicked = pyqtSignal(str)
    LABELS = {"relic": "RELIC", "claim": "FOUNDRY", "build": "BUILD", "sell": "SELL", "baro": "BARO KI'TEER",
              "rank": "MASTERY"}

    def __init__(self, tip):
        super().__init__()
        self.tip = tip
        self.setObjectName("tip")
        if tip.page:
            self.setProperty("clickable", True)
            self.setCursor(Qt.CursorShape.PointingHandCursor)
            self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            self.setAccessibleName(tip.title)
        box = QVBoxLayout(self)
        box.setContentsMargins(18, 14, 18, 14)
        box.setSpacing(4)
        top = QHBoxLayout()
        kind = label(self.LABELS[tip.kind], "small", color=theme.TIPS[tip.kind])
        top.addWidget(kind)
        top.addStretch(1)
        self.clock = label("", "small")
        top.addWidget(self.clock)
        box.addLayout(top)
        box.addWidget(label(tip.title, "heading", wrap=True))
        box.addWidget(label(tip.detail, "muted", wrap=True))
        for line in tip.extra:
            box.addWidget(label(line, wrap=True))
        self.tick()

    def tick(self):
        if self.tip.until:
            word = "arrives in" if self.tip.kind == "baro" and "coming" in self.tip.title else "ends in"
            self.clock.setText(f"{word} {span(self.tip.until - time.time())}")

    def mouseReleaseEvent(self, event):
        if self.tip.page and event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.pos()):
            self.clicked.emit(self.tip.page)

    def keyPressEvent(self, event):
        if self.tip.page and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.clicked.emit(self.tip.page)
        else:
            super().keyPressEvent(event)


class TodayPage(Page):
    go = pyqtSignal(str)

    def __init__(self, controller):
        super().__init__("Today")
        self.controller = controller
        self.cards = []
        self.body.setSpacing(12)
        self.stats = QHBoxLayout()
        self.stats.setSpacing(12)
        self.body.addLayout(self.stats)
        columns = QHBoxLayout()
        columns.setSpacing(16)
        self.body.addLayout(columns, 1)
        self.tips = QVBoxLayout()
        self.tips.setSpacing(10)
        columns.addWidget(self._scroll(self.tips), 3)
        side = QFrame()
        side.setObjectName("card")
        side_box = QVBoxLayout(side)
        side_box.setContentsMargins(16, 14, 6, 14)
        side_box.addWidget(label("Open fissures", "heading"))
        self.fissures = QVBoxLayout()
        self.fissures.setSpacing(9)
        side_box.addWidget(self._scroll(self.fissures), 1)
        columns.addWidget(side, 2)

    @staticmethod
    def _scroll(layout):
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        inner = QWidget()
        outer = QVBoxLayout(inner)
        outer.setContentsMargins(0, 0, 8, 0)
        outer.addLayout(layout)
        outer.addStretch(1)
        area.setWidget(inner)
        return area

    def _stat(self, text, value):
        card = QFrame()
        card.setObjectName("card")
        box = QVBoxLayout(card)
        box.setContentsMargins(16, 10, 16, 10)
        box.setSpacing(0)
        box.addWidget(label(value, "number"))
        box.addWidget(label(text, "small"))
        self.stats.addWidget(card, 1)

    def refresh(self):
        c, inventory = self.controller, self.controller.inventory
        clear(self.stats)
        clear(self.tips)
        self.cards = []
        if inventory:
            spare = sum(s.total for s in advice.sales(inventory, c.prices))
            masterable = [p for p, item in c.catalog.items.items() if item.get("m")]
            mastered = sum(inventory.mastered(p) for p in masterable)
            self._stat("Mastery rank", str(inventory.raw.get("mastery_rank", 0)))
            self._stat("Items mastered", f"{mastered} of {len(masterable)}")
            self._stat("Platinum", f"{inventory.raw.get('platinum', 0):,}")
            self._stat("Worth of your spares", plat(spare))
            for tip in advice.tips(inventory, c.prices, c.world):
                card = TipCard(tip)
                card.clicked.connect(self.go)
                self.cards.append(card)
                self.tips.addWidget(card)
            if not self.cards:
                self.tips.addWidget(label("Nothing stands out right now.", "muted"))
        elif c.config["read_inventory"]:
            self.tips.addWidget(self._waiting())
        else:
            self.tips.addWidget(self._connect_card())
        self.refresh_fissures()

    def _card(self, title, *lines):
        card = QFrame()
        card.setObjectName("card")
        box = QVBoxLayout(card)
        box.setContentsMargins(20, 18, 20, 18)
        box.setSpacing(10)
        box.addWidget(label(title, "heading", wrap=True))
        for line in lines:
            box.addWidget(label(line, "muted", wrap=True))
        return card, box

    def _waiting(self):
        return self._card(
            "Waiting for your inventory",
            "Start Warframe, or visit a relay or your dojo if it is already running. The game downloads your "
            "inventory at those moments, and Ducat picks it up a few seconds later.")[0]

    def _connect_card(self):
        card, box = self._card(
            "Connect your inventory",
            "Ducat can read your inventory from the running game and tell you which relics to open, what to build "
            "and what to sell.",
            "It only reads, only when the game has just downloaded your inventory, and never touches your login. "
            "Nothing leaves this computer.",
            "Digital Extremes has not approved this. Its rule for all third-party software is that you use it at "
            "your own risk.")
        row = QHBoxLayout()
        button = QPushButton("Connect inventory")
        button.setObjectName("primary")
        button.clicked.connect(lambda: (self.controller.allow_reading(True), self.refresh()))
        row.addWidget(button)
        row.addStretch(1)
        box.addLayout(row)
        box.addWidget(label("Prices, fissures and mission history work without it.", "small", wrap=True))
        return card

    def refresh_fissures(self):
        c = self.controller
        clear(self.fissures)
        if not c.world or not c.catalog:
            self.fissures.addWidget(label("Loading…", "muted"))
            return
        owned = {}
        if c.inventory:
            for path, count in c.inventory.stacks.items():
                relic = c.catalog.relics.get(path)
                if relic:
                    owned[relic["era"]] = owned.get(relic["era"], 0) + count
        now, last = time.time(), None
        fissures = [f for f in c.world.open_fissures(now) if not f.storm]
        for f in sorted(fissures, key=lambda f: (ERA_ORDER[f.era], f.steel_path, f.closes)):
            if f.era != last:
                last = f.era
                count = sum(n for era, n in owned.items() if f.takes(era))
                head = QHBoxLayout()
                head.addWidget(label(f.era, color=theme.ERAS[f.era]))
                head.addStretch(1)
                if c.inventory:
                    head.addWidget(label(f"{count:,} relics", "small"))
                self.fissures.addSpacing(4)
                self.fissures.addLayout(head)
            row = QHBoxLayout()
            where = advice.place(c.catalog, f) + (" · Steel Path" if f.steel_path else "")
            row.addWidget(label(where, "small", wrap=True), 1)
            row.addWidget(label(span(f.closes - now), "small"), 0, Qt.AlignmentFlag.AlignTop)
            self.fissures.addLayout(row)

    def tick(self):
        for card in self.cards:
            card.tick()


@dataclass
class Item:
    path: str
    name: str
    kind: str
    owned: int
    spare: int
    price: float
    ducats: int
    trend: float

    @property
    def total(self):
        return self.price * self.owned


class CollectionPage(Page):
    KINDS = {"All": None, "Prime parts": ("Prime part",), "Mods": ("Mod",), "Arcanes": ("Arcane",),
             "Relics": ("Relic",), "Resources": ("Resource",), "Other": ()}

    def __init__(self, controller):
        super().__init__("Collection", "Everything you own, with what it really sold for on warframe.market.")
        self.controller = controller
        bar = QHBoxLayout()
        self.search = SearchBox("Search items")
        self.show_only = Chips(["Owned", "Spare", "Everything tradable"])
        bar.addWidget(self.search, 1)
        bar.addWidget(self.show_only)
        self.body.addLayout(bar)
        self.kinds = Chips(self.KINDS)
        line = QHBoxLayout()
        line.addWidget(self.kinds)
        line.addStretch(1)
        self.count = label("", "small")
        line.addWidget(self.count)
        self.body.addLayout(line)
        self.table = Table([
            Column("Item", lambda r: r.name.casefold(), lambda r: r.name),
            Column("Type", lambda r: r.kind, color=lambda r: theme.MUTED, width=120),
            Column("Owned", lambda r: r.owned, lambda r: number(r.owned), width=90, number=True),
            Column("Spare", lambda r: r.spare, lambda r: number(r.spare), width=90, number=True,
                   tip="Copies you can sell without losing anything you still need"),
            Column("Price", lambda r: r.price, lambda r: plat(r.price), width=90, number=True,
                   color=lambda r: theme.ACCENT if r.price >= 10 else None,
                   tip="Middle price of yesterday's completed sales"),
            Column("Trend", lambda r: r.trend, self._trend, width=90, number=True,
                   color=lambda r: theme.GOOD if r.trend >= 0.1 else theme.BAD if r.trend <= -0.1 else theme.MUTED,
                   tip="Compared with its usual price"),
            Column("Ducats", lambda r: r.ducats, lambda r: number(r.ducats), width=90, number=True),
            Column("Total", lambda r: r.total, lambda r: plat(r.total), width=100, number=True),
        ], lambda r: f"{r.name} {r.kind}", sort=7)
        self.body.addWidget(self.table, 1)
        self.search.textChanged.connect(lambda text: self._filter(text))
        self.show_only.chosen.connect(lambda _: self._filter())
        self.kinds.chosen.connect(lambda _: self._filter())

    @staticmethod
    def _trend(row):
        return f"{row.trend * 100:+.0f}%" if abs(row.trend) >= 0.01 else "–"

    def refresh(self):
        c, inventory = self.controller, self.controller.inventory
        if not c.catalog:
            return
        if not inventory and self.show_only.value() != "Everything tradable":
            self.show_only.buttons["Everything tradable"].setChecked(True)
            self.table.sortByColumn(4, Qt.SortOrder.DescendingOrder)
            self.starting = True
        elif inventory and getattr(self, "starting", False):
            self.show_only.buttons["Owned"].setChecked(True)
            self.table.sortByColumn(7, Qt.SortOrder.DescendingOrder)
            self.starting = False
        rows = []
        for path, item in c.catalog.items.items():
            owned = spare = 0
            if inventory:
                owned = inventory.stacks.get(path, 0) or inventory.owned.get(path, 0) or sum(
                    inventory.upgrades.get(path, {}).values())
                spare = sum(count for _, count in inventory.spare(path)) if owned else 0
            relic = c.catalog.relics.get(path)
            if relic and relic["q"] != "Intact" and not owned:
                continue
            name = item.get("p")
            if not owned and not name:
                continue
            variant = relic["q"].lower() if relic else "0" if item["k"] in ("Mod", "Arcane") else ""
            sale = c.prices.sale(name, variant) if name else None
            price = advice.fair_price(c.prices, name, variant)
            trend = sale[0] / sale[2] - 1 if sale and sale[2] and sale[1] >= advice.MIN_SALES else 0.0
            shown = f"{item['n']} ({relic['q']})" if relic and relic["q"] != "Intact" else item["n"]
            rows.append(Item(path, shown, item["k"], owned, spare, price, item.get("d", 0), trend))
        self.table.set_rows(rows, lambda r: r.path)
        self._filter()

    def _filter(self, text=None):
        kinds, show = self.KINDS[self.kinds.value()], self.show_only.value()
        named = {k for group in self.KINDS.values() if group for k in group}

        def accept(row):
            if kinds is not None and (row.kind not in kinds if kinds else row.kind in named):
                return False
            return row.owned > 0 if show == "Owned" else row.spare > 0 if show == "Spare" else bool(
                self.controller.catalog.price_name(row.path))

        self.table.filter.refresh(text, accept)
        shown = self.table.filter.rowCount()
        self.count.setText(f"{shown:,} {'item' if shown == 1 else 'items'}")


class RelicsPage(Page):
    def __init__(self, controller):
        super().__init__("Relics", "Best to open first: parts you still need, then platinum.")
        self.controller = controller
        bar = QHBoxLayout()
        self.search = SearchBox("Search relics or rewards")
        self.eras = Chips(["All", "Lith", "Meso", "Neo", "Axi", "Requiem"])
        bar.addWidget(self.search, 1)
        bar.addWidget(self.eras)
        self.body.addLayout(bar)
        self.table = Table([
            Column("Relic", lambda r: r.name, color=lambda r: theme.ERAS.get(r.era)),
            Column("Refinement", lambda r: list(advice.CHANCES).index(r.quality), lambda r: r.quality, width=110),
            Column("Owned", lambda r: r.count, lambda r: number(r.count), width=80, number=True),
            Column("Per run", lambda r: r.value, lambda r: plat(r.value), width=90, number=True,
                   tip="Average platinum one run is worth"),
            Column("Needed part", lambda r: r.wanted_chance,
                   lambda r: advice.percent(r.wanted_chance) if r.wanted else "–", width=115, number=True,
                   color=lambda r: theme.GOOD if r.wanted else theme.SUBTLE,
                   tip="Chance of a part you still need"),
            Column("Score", lambda r: r.score, lambda r: f"{r.score:.0f}", width=80, number=True,
                   tip="Platinum per run, with parts you need counted extra"),
        ], self._words, sort=5)
        self.details = Details("Select a relic to see what is in it.")
        row = QHBoxLayout()
        row.setSpacing(14)
        row.addWidget(self.table, 1)
        row.addWidget(self.details)
        self.body.addLayout(row, 1)
        self.table.picked.connect(self._show)
        self.search.textChanged.connect(lambda text: self.table.filter.refresh(text))
        self.eras.chosen.connect(lambda era: self.table.filter.refresh(
            accept=lambda r: era == "All" or r.era == era))

    def _words(self, plan):
        return plan.name + " " + plan.quality + " " + " ".join(
            self.controller.catalog.name(path) for path, *_ in plan.rewards)

    def refresh(self):
        c = self.controller
        self.table.set_rows(advice.relic_plans(c.inventory, c.prices) if c.inventory else [], lambda r: r.path)
        if not c.inventory:
            self.set_subtitle("Your relics show up here once your inventory is connected.")
        else:
            self.set_subtitle("Best to open first: parts you still need, then platinum.")

    def _show(self, plan):
        if plan is None:
            self.details.start()
            self.details.finish(self.details.hint)
            return
        c = self.controller
        self.details.start(f"{plan.name} Relic", f"{plan.quality} · {'vaulted' if plan.vaulted else 'still drops'}"
                                                 f" · you have {plan.count}")
        wanted = {path for path, _ in plan.wanted}
        self.details.section("REWARDS")
        for path, count, rarity, chance, price in plan.rewards:
            name = (f"{count}× " if count > 1 else "") + c.catalog.name(path)
            self.details.line(name, plat(price), theme.RARITY[rarity], note=advice.percent(chance) + (
                " · you need this" if path in wanted else ""))
        self.details.finish()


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
    ready: bool

    @property
    def progress(self):
        return self.have / self.parts if self.parts else 0


class MasteryPage(Page):
    STATES = {"missing": "Missing", "building": "In the Foundry", "ranking": "Not at max rank", "mastered": "Mastered"}
    COLORS = {"building": theme.BLUE, "ranking": theme.ACCENT, "mastered": theme.GOOD}

    def __init__(self, controller):
        super().__init__("Mastery")
        self.controller = controller
        bar = QHBoxLayout()
        self.search = SearchBox("Search gear")
        self.states = Chips(["Missing", "Ready to build", "Not at max rank", "Mastered"])
        bar.addWidget(self.search, 1)
        bar.addWidget(self.states)
        self.body.addLayout(bar)
        self.table = Table([
            Column("Item", lambda r: r.name.casefold(), lambda r: r.name),
            Column("Type", lambda r: r.kind, color=lambda r: theme.MUTED, width=140),
            Column("Status", lambda r: self._status(r), color=self._color, width=135),
            Column("Rank", lambda r: r.rank / r.cap, lambda r: f"{r.rank}/{r.cap}", width=65, number=True),
            Column("Prime parts", lambda r: r.progress, lambda r: f"{r.have} of {r.parts}" if r.parts else "–",
                   width=110, number=True),
        ], lambda r: f"{r.name} {r.kind}", sort=4)
        self.details = Details("Select an item to see its parts and where they come from.")
        row = QHBoxLayout()
        row.setSpacing(14)
        row.addWidget(self.table, 1)
        row.addWidget(self.details)
        self.body.addLayout(row, 1)
        self.table.picked.connect(self._show)
        self.search.textChanged.connect(lambda text: self.table.filter.refresh(text))
        self.states.chosen.connect(lambda _: self._filter())

    def _status(self, row):
        return "Ready to build" if row.ready else self.STATES[row.state]

    def _color(self, row):
        return theme.GOOD if row.ready else self.COLORS.get(row.state, theme.MUTED)

    def _filter(self):
        wanted = self.states.value()
        self.table.filter.refresh(accept=lambda r: r.ready if wanted == "Ready to build" else (
            r.state in ("missing", "building") if wanted == "Missing" else self.STATES[r.state] == wanted))

    def refresh(self):
        c, inventory, rows = self.controller, self.controller.inventory, []
        if inventory:
            for path, item in c.catalog.items.items():
                if not item.get("m"):
                    continue
                state = inventory.state(path)
                rank, cap = inventory.rank(path)
                have = parts = 0
                if state == "missing" and path in c.catalog.sets:
                    for part, count, built in inventory.parts_of(path):
                        parts += count
                        have += min(count, inventory.have(part, built))
                rows.append(Gear(path, item["n"], item["k"], state, rank, cap, have, parts,
                                 state == "missing" and inventory.can_build(path)))
            done = sum(r.state == "mastered" for r in rows)
            self.set_subtitle(f"{done} of {len(rows)} mastered.")
        else:
            self.set_subtitle("Your progress shows up here once your inventory is connected.")
        self.table.set_rows(rows, lambda r: r.path)
        self._filter()

    def _show(self, gear):
        if gear is None:
            self.details.start()
            self.details.finish(self.details.hint)
            return
        c, inventory = self.controller, self.controller.inventory
        needs = c.catalog.items[gear.path].get("mr")
        self.details.start(gear.name, " · ".join(x for x in (gear.kind, self._status(gear),
                                                              f"mastery rank {needs}" if needs else "") if x))
        blueprint = c.catalog.made_by.get(gear.path)
        if not blueprint:
            self.details.finish("This one is not built in the Foundry.")
            return
        prime = {part: built for part, _, built in inventory.parts_of(gear.path)} if gear.path in c.catalog.sets else {}
        self.details.section("NEEDED TO BUILD")
        recipe = c.catalog.recipes[blueprint]
        built_from = {built: part for part, built in prime.items() if built}
        for path, count in [(blueprint, 1), *recipe["in"]]:
            part = built_from.get(path, path)
            have = inventory.have(path, None) + (inventory.stacks.get(part, 0) if part != path else 0)
            have += inventory.owned.get(path, 0)
            enough = have >= count
            note = "" if enough or part not in prime else self._source(part)
            self.details.line(c.catalog.name(part), f"{have:,} / {count:,}",
                              right_color=theme.GOOD if enough else theme.BAD, note=note)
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
            return f"In your {advice.listed(sorted(owned))}.{buy}"
        if farmable:
            return f"From {advice.listed(sorted(farmable))}.{buy}"
        return f"Only in vaulted relics.{buy}"


class MissionsPage(Page):
    def __init__(self, controller):
        super().__init__("Missions", "Recorded from the game's log, also while the window is closed.")
        self.controller = controller
        self.table = Table([
            Column("When", lambda r: r["started"], lambda r: self._when(r["started"]), width=112),
            Column("Mission", lambda r: r["title"]),
            Column("Type", lambda r: r["type"], color=lambda r: theme.MUTED, width=176),
            Column("Result", lambda r: RESULTS[r["result"]], color=lambda r: RESULT_COLORS[r["result"]], width=112),
            Column("Time", lambda r: r["seconds"], lambda r: f"{r['seconds'] // 60}:{r['seconds'] % 60:02d}",
                   width=74, number=True),
            Column("Rewards", lambda r: r["value"], lambda r: plat(r["value"]), width=85, number=True,
                   tip="What your relic rewards sell for"),
        ], lambda r: f"{r['title']} {r['type']}", sort=0)
        self.details = Details("Select a mission to see what you got.")
        row = QHBoxLayout()
        row.setSpacing(14)
        row.addWidget(self.table, 1)
        row.addWidget(self.details)
        self.body.addLayout(row, 1)
        self.table.picked.connect(self._show)

    @staticmethod
    def _when(stamp):
        then, now = time.localtime(stamp), time.localtime()
        day = "Today" if then[:3] == now[:3] else time.strftime("%d %b", then).lstrip("0")
        return f"{day}, {time.strftime('%H:%M', then)}"

    @staticmethod
    def _title(name):
        """Places the export does not know are logged as "SURVIVAL (Fornax)"; the type has its own column."""
        kind, _, rest = name.partition(" (")
        return rest.partition(")")[0] or (kind.title() if kind.isupper() else kind)

    def refresh(self):
        c = self.controller
        if not c.catalog:
            return
        rows = []
        for m in c.history.recent():
            name, planet, kind = c.catalog.node(m["node"], m["kind"])
            kind = c.catalog.kinds.get(m["kind"]) or kind
            m["title"] = f"{name}, {planet}" if name and planet else self._title(m["name"])
            era = next((f for t, f in {"VoidT1": "Lith", "VoidT2": "Meso", "VoidT3": "Neo", "VoidT4": "Axi",
                                       "VoidT5": "Requiem", "VoidT6": "Omnia"}.items() if t == m["tier"]), "")
            m["type"] = " · ".join(x for x in (kind, era, "Steel Path" if m["steel"] else "")
                                   if x)
            m["seconds"] = max(0, m["ended"] - m["started"])
            m["value"] = sum(advice.fair_price(c.prices, c.catalog.price_name(p)) for p in m["rewards"])
            rows.append(m)
        self.table.set_rows(rows, lambda r: (r["started"], r["node"]))
        week = [r for r in rows if r["started"] > time.time() - 7 * 86400]
        relic_time = sum(r["seconds"] for r in week if r["rewards"])
        parts = [f"{len(week)} {'mission' if len(week) == 1 else 'missions'} in the last 7 days"]
        if relic_time >= 600:
            earned = sum(r["value"] for r in week)
            parts.append(f"{earned:,.0f} platinum of relic rewards, about {earned / relic_time * 3600:.0f} an hour")
        self.set_subtitle(". ".join(parts) + "." if rows else
                          "Your missions show up here as you play. Closing the window does not stop the recording.")

    def _show(self, m):
        if m is None:
            self.details.start()
            self.details.finish(self.details.hint)
            return
        c = self.controller
        self.details.start(m["title"], f"{m['type']} · {ago(m['ended'])}")
        if m["rewards"]:
            self.details.section("RELIC REWARDS")
            for path in m["rewards"]:
                self.details.line(c.catalog.name(path), plat(advice.fair_price(c.prices, c.catalog.price_name(path))))
        if m["deaths"]:
            self.details.section("WHAT DOWNED YOU")
            for source, level, damage in m["deaths"]:
                source = "The surroundings" if not source or source.startswith("/") else source
                self.details.line(f"{source}{f', level {level}' if level else ''}", f"{damage:,} damage")
        rewards = {}
        for path in m["rewards"]:
            rewards[path] = rewards.get(path, 0) + 1
        gains = [(p, n - rewards.get(p, 0)) for p, n in m["gains"].items() if n > rewards.get(p, 0)]
        if gains:
            self.details.section("ALSO GAINED")
            gains.sort(key=lambda g: -advice.fair_price(c.prices, c.catalog.price_name(g[0])))
            for path, count in gains[:14]:
                self.details.line(c.catalog.name(path), f"+{count:,}")
            if len(gains) > 14:
                self.details.line(f"and {len(gains) - 14} more")
        self.details.finish("" if m["rewards"] or m["deaths"] or gains else "Nothing was recorded besides the mission.")
