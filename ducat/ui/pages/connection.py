"""Lost connections and host changes, per session."""

import time

from PyQt6.QtWidgets import QHBoxLayout

from ...core.missions import by_host, describe, sessions, title
from ...game.log import SELF
from ...text import counted, number, span, when
from ..widgets import Column, Details, Table, beside, choice, label
from .base import Page

KINDS = {"host": "Lost the connection to the host", "member": "Lost the connection to {}",
         "migration": "The squad moved to another host"}


def host_name(who):
    return "you" if who == SELF else who or "unknown host"


class ConnectionPage(Page):
    key, title = "connection", "Connection"
    watches = ("inventory", "missions", "log")

    def build(self):
        self.period = choice([("Last 7 days", 7), ("Last 30 days", 30), ("Everything", 0)])
        self.period.currentIndexChanged.connect(lambda: self.refresh() if self.controller.catalog else None)
        self.summary = label(muted=True)
        bar = QHBoxLayout()
        bar.addWidget(self.period)
        bar.addWidget(self.summary, 1)
        self.box.addLayout(bar)
        self.table = Table([
            Column("Session", lambda s: s.started, lambda s: when(s.started), width=125),
            Column("Length", lambda s: s.ended - s.started, lambda s: span(s.ended - s.started), width=85, number=True),
            Column("Missions", lambda s: len(s.missions), lambda s: number(len(s.missions)), width=85, number=True),
            Column("Host lost", lambda s: s.count("host"), lambda s: number(s.count("host")), number=True,
                   color=lambda s: "bad" if s.count("host") else "",
                   tip="The host stopped answering for 20 seconds"),
            Column("Squadmate lost", lambda s: s.count("member"), lambda s: number(s.count("member")), number=True,
                   tip="You were the host and a squadmate stopped answering"),
            Column("Host changes", lambda s: s.count("migration"), lambda s: number(s.count("migration")), number=True,
                   tip="Also happens when a host simply leaves"),
        ], lambda s: "", key=lambda s: s.started)
        self.details = Details("")
        self.box.addWidget(beside(self.table, self.details), 1)
        self.table.picked.connect(self._show)
        self.hosts = []

    def refresh(self):
        c, days = self.controller, self.period.currentData()
        after = time.time() - days * 86400 if days else 0
        missions = [m for m in describe(c.history.recent(), c.catalog, c.prices) if m["started"] >= after]
        troubles = [t for t in c.history.troubles() if t["time"] >= after]
        found = [s for s in sessions(c.history.sessions(), missions, troubles) if s.ended >= after]
        self.hosts = by_host(missions, troubles)
        lost = sum(t["kind"] == "host" for t in troubles)
        joined = sum(m for _, m, _ in self.hosts)
        self.summary.setText(f"Host lost {counted(lost, 'time')}. Someone else hosted {counted(joined, 'mission')}."
                             if found else "Nothing recorded in this period")
        self.table.set_rows(found)

    def _where(self, session, trouble):
        if trouble["mission"]:
            return "during " + title(trouble["node"], trouble["mission"], self.controller.catalog)
        before = max((m for m in session.missions if m["ended"] <= trouble["time"]), default=None,
                     key=lambda m: m["ended"])
        if not before:
            return "before the first mission"
        return f"between missions, {span(trouble['time'] - before['ended'])} after {before['title']}"

    def _show(self, session):
        d = self.details
        if session is None:
            d.clear()
            self._show_hosts()
            d.finish("Select a session to see what happened when.")
            return
        d.start(when(session.started), f"{span(session.ended - session.started)}, "
                                       f"{counted(len(session.missions), 'mission')}.")
        if session.troubles:
            d.section("What happened")
        for t in session.troubles:
            where = self._where(session, t)
            who = f" ({host_name(t['who'])})" if t["kind"] == "host" else ""
            d.line(KINDS[t["kind"]].format(t["who"]) + who, time.strftime("%H:%M", time.localtime(t["time"])),
                   color="bad" if t["kind"] == "host" else "", note=where)
        if not session.troubles:
            d.finish("No connection trouble.", stretch=False)
        self._show_hosts()
        d.finish()

    def _show_hosts(self):
        """For the whole period."""
        if self.hosts:
            self.details.section("Hosts in this period")
        for name, missions, lost in self.hosts:
            self.details.line(host_name(name), f"lost {counted(lost, 'time')}" if lost else "",
                              right_color="bad", note=counted(missions, "mission") if missions else "No missions together")
