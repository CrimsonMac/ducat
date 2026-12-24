"""Missions played, from the game's log."""

import time

from PyQt6.QtWidgets import QHBoxLayout

from ...core import advice
from ...data.world import ERAS
from ...text import ago, counted, plat, when
from ..widgets import Column, Details, SearchBox, Table, beside, choice, label
from .base import Page

RESULTS = {"done": "Completed", "failed": "Failed", "left": "Left early", "disconnected": "Lost connection"}
MOST = 14


class MissionsPage(Page):
    key, title = "missions", "Missions"
    watches = ("inventory", "missions")

    def build(self):
        bar = QHBoxLayout()
        self.search = SearchBox("Search missions")
        self.which = choice([("All missions", ""), ("With relic rewards", "rewards"), ("Where I went down", "deaths")])
        self.summary = label(muted=True)
        bar.addWidget(self.search, 1)
        bar.addWidget(self.which)
        self.box.addLayout(bar)
        self.table = Table([
            Column("When", lambda r: r["started"], lambda r: when(r["started"]), width=115),
            Column("Mission", lambda r: r["title"]),
            Column("Type", lambda r: r["type"], width=170),
            Column("Result", lambda r: r["result"], lambda r: RESULTS[r["result"]], width=115,
                   color=lambda r: "bad" if r["result"] in ("failed", "disconnected") else ""),
            Column("Time", lambda r: r["seconds"], lambda r: f"{r['seconds'] // 60}:{r['seconds'] % 60:02d}",
                   width=65, number=True),
            Column("Relics", lambda r: r["value"], lambda r: plat(r["value"]), width=75, number=True,
                   tip="What your relic rewards sell for"),
        ], self._words, key=lambda r: (r["started"], r["node"]))
        self.details = Details("Select a mission to see what you got.")
        self.box.addWidget(beside(self.table, self.details), 1)
        self.box.addWidget(self.summary)
        self.table.picked.connect(self._show)
        self.search.textChanged.connect(self.table.search)
        self.which.currentIndexChanged.connect(self._filter)

    def _words(self, m):
        name = self.controller.catalog.name
        return " ".join([m["title"], m["type"], RESULTS[m["result"]], *map(name, m["rewards"]),
                         *(source for source, _, _ in m["deaths"])])

    def _filter(self):
        which = self.which.currentData()
        self.table.show_only(lambda m: not which or bool(m[which]))

    @staticmethod
    def _title(name):
        """Places the export does not know are logged as "SURVIVAL (Fornax)"; the type has its own column."""
        kind, _, rest = name.partition(" (")
        return rest.partition(")")[0] or (kind.title() if kind.isupper() else kind)

    def _price(self, path):
        return advice.fair_price(self.controller.prices, self.controller.catalog.price_name(path))

    def refresh(self):
        c = self.controller
        rows = c.history.recent()
        for m in rows:
            name, planet, kind = c.catalog.node(m["node"], m["kind"])
            kind = c.catalog.kinds.get(m["kind"]) or kind
            m["title"] = f"{name}, {planet}" if name and planet else self._title(m["name"])
            m["type"] = ", ".join(x for x in (kind, ERAS.get(m["tier"]), "Steel Path" if m["steel"] else "") if x)
            m["seconds"] = max(0, m["ended"] - m["started"])
            m["value"] = sum(map(self._price, m["rewards"]))
        self.table.set_rows(rows)
        self._filter()
        week = [m for m in rows if m["started"] > time.time() - 7 * 86400]
        text = f"{counted(len(week), 'mission')} in the last 7 days"
        relic_time = sum(m["seconds"] for m in week if m["rewards"])
        if relic_time >= 600:
            earned = sum(m["value"] for m in week)
            text += (f", with {earned:,.0f} platinum of relic rewards. That is about {earned / relic_time * 3600:.0f} "
                     "for each hour of relic missions")
        self.summary.setText(text + "." if rows else "Missions show up here as you play, also while the window is "
                                                     "closed.")

    def _show(self, m):
        if m is None:
            self.details.empty()
            return
        name = self.controller.catalog.name
        self.details.start(m["title"], f"{m['type']}. {RESULTS[m['result']]} {ago(m['ended'])}.")
        if m["rewards"]:
            self.details.section("Relic rewards")
            for path in m["rewards"]:
                self.details.line(name(path), plat(self._price(path)))
        if m["deaths"]:
            self.details.section("What downed you")
            for source, level, damage in m["deaths"]:
                source = "The surroundings" if not source or source.startswith("/") else source
                self.details.line(source + (f", level {level}" if level else ""), f"{damage:,}")
            self.details.box.addWidget(label("Damage of the last hit. The game usually logs no more than the health "
                                             "you had left.", muted=True, wrap=True))
        gains = [(path, count - m["rewards"].count(path)) for path, count in m["gains"].items()]
        gains = sorted((g for g in gains if g[1] > 0), key=lambda g: -self._price(g[0]) * g[1])
        if gains:
            self.details.section("New in your inventory afterwards")
            for path, count in gains[:MOST]:
                self.details.line(name(path), f"+{count:,}")
            if len(gains) > MOST:
                self.details.line(f"and {len(gains) - MOST} more")
        self.details.finish("" if m["rewards"] or m["deaths"] or gains else "Nothing else was recorded.")
