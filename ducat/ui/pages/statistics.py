"""What the recorded missions add up to."""

import time

from PyQt6.QtWidgets import QHBoxLayout, QTabWidget

from ...core import advice
from ...core.missions import Total, by_type, by_week, describe, downs, rewards
from ...text import counted, date, number, percent, plat, span
from ..widgets import Column, Table, choice, label
from .base import Page


def clock(seconds):
    return f"{int(seconds) // 60}:{int(seconds) % 60:02d}"


def common(first):
    """Columns for a table of totals."""
    return [
        first,
        Column("Missions", lambda t: t.missions, lambda t: number(t.missions), width=85, number=True),
        Column("Completed", lambda t: t.done / t.missions, lambda t: percent(t.done / t.missions), width=95, number=True),
        Column("Time", lambda t: t.seconds, lambda t: span(t.seconds), width=85, number=True),
        Column("Average", lambda t: t.average, lambda t: clock(t.average), width=80, number=True),
        Column("Downs", lambda t: t.downs, lambda t: number(t.downs), width=70, number=True),
        Column("Relic rewards", lambda t: t.value, lambda t: plat(t.value), width=115, number=True,
               tip="What the relic rewards sell for"),
        Column("Per hour", lambda t: t.per_hour, lambda t: plat(t.per_hour), width=85, number=True,
               tip="Platinum of relic rewards for an hour of missions that gave one"),
    ]


class StatisticsPage(Page):
    key, title = "statistics", "Statistics"
    watches = ("inventory", "missions")

    def build(self):
        bar = QHBoxLayout()
        self.period = choice([("Last 7 days", 7), ("Last 30 days", 30), ("Last year", 365), ("Everything", 0)])
        self.period.setCurrentIndex(1)
        self.summary = label(muted=True)
        bar.addWidget(self.period)
        bar.addWidget(self.summary, 1)
        self.box.addLayout(bar)
        self.types = Table(common(Column("Mission type", lambda t: t.name)), lambda t: t.name, key=lambda t: t.key, sort=1)
        self.weeks = Table(common(Column("Week from", lambda t: t.key, lambda t: t.name)), lambda t: t.name,
                           key=lambda t: t.key)
        self.rewards = Table([
            Column("Relic reward", lambda r: r[0].casefold(), lambda r: r[0]),
            Column("Times", lambda r: r[1], lambda r: number(r[1]), width=80, number=True),
            Column("Price", lambda r: r[2], lambda r: plat(r[2]), width=80, number=True),
            Column("Together", lambda r: r[1] * r[2], lambda r: plat(r[1] * r[2]), width=95, number=True),
        ], lambda r: r[0], key=lambda r: r[0], sort=3)
        self.downs = Table([
            Column("What downed you", lambda d: d[0]),
            Column("Times", lambda d: d[1], width=80, number=True),
            Column("Highest level", lambda d: d[2], lambda d: number(d[2]), width=115, number=True),
            Column("Hardest last hit", lambda d: d[3], lambda d: number(d[3]), width=130, number=True,
                   tip="The game usually logs no more than the health you had left"),
        ], lambda d: d[0], key=lambda d: d[0], sort=1)
        tabs = QTabWidget()
        tabs.setDocumentMode(True)
        for table, text in ((self.types, "Mission types"), (self.weeks, "Weeks"), (self.rewards, "Relic rewards"),
                            (self.downs, "Downs")):
            tabs.addTab(table, text)
        self.box.addWidget(tabs, 1)
        self.period.currentIndexChanged.connect(lambda: self.refresh() if self.controller.catalog else None)

    def refresh(self):
        c, days = self.controller, self.period.currentData()
        rows = describe(c.history.recent(), c.catalog, c.prices)
        if days:
            rows = [m for m in rows if m["started"] > time.time() - days * 86400]
        everything = Total("")
        for m in rows:
            everything.add(m)
        text = f"{counted(everything.missions, 'mission')}, {span(everything.seconds)}"
        if everything.value:
            text += f", {everything.value:,.0f} platinum of relic rewards"
        self.summary.setText(text if rows else "Nothing recorded in this period")
        self.types.set_rows(by_type(rows))
        self.weeks.set_rows(by_week(rows, date))
        self.rewards.set_rows([(c.catalog.name(path), times, advice.fair_price(c.prices, c.catalog.price_name(path)))
                               for path, times in rewards(rows)])
        self.downs.set_rows(downs(rows))
