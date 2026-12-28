"""Missions played, from the game's log."""

import time

from PyQt6.QtWidgets import QHBoxLayout

from ...core import advice
from ...core.missions import ENDLESS, describe, levels, same_again, stages
from ...game.log import SELF
from ...text import ago, counted, listed, plat, when
from ..widgets import Column, Details, SearchBox, Table, beside, choice, label
from .base import Page

RESULTS = {"done": "Completed", "failed": "Failed", "left": "Left early", "disconnected": "Lost connection"}
TROUBLES = {"host": "The host stopped answering", "migration": "Moved to another host"}
MOST = 14  # lines of new items
GEAR = 8


def clock(seconds):
    hours, rest = divmod(int(seconds), 3600)
    return f"{hours}:{rest // 60:02d}:{rest % 60:02d}" if hours else f"{rest // 60}:{rest % 60:02d}"


class MissionsPage(Page):
    key, title = "missions", "Missions"
    watches = ("inventory", "missions")

    def build(self):
        self.rows, self.troubles = [], []
        bar = QHBoxLayout()
        self.search = SearchBox("Search missions, squadmates, gear and rewards")
        self.which = choice([("All missions", ""), ("With relic rewards", "rewards"), ("Where I went down", "deaths")])
        self.summary = label(muted=True)
        bar.addWidget(self.search, 1)
        bar.addWidget(self.which)
        self.box.addLayout(bar)
        self.table = Table([
            Column("When", lambda r: r["started"], lambda r: when(r["started"]), width=115),
            Column("Mission", lambda r: r["title"]),
            Column("Type", lambda r: r["type"], width=170),
            Column("Level", lambda r: r["level"], self._level, width=80, number=True, tip="Level of the enemies at the start"),
            Column("Result", lambda r: r["result"], lambda r: RESULTS[r["result"]], width=115,
                   color=lambda r: "bad" if r["result"] in ("failed", "disconnected") else ""),
            Column("Time", lambda r: r["seconds"], lambda r: clock(r["seconds"]), width=65, number=True),
            Column("Relics", lambda r: r["value"], lambda r: plat(r["value"]), width=75, number=True,
                   tip="What your relic rewards sell for"),
        ], self._words, key=lambda r: (r["started"], r["node"]))
        self.details = Details("Select a mission to see how it went and what you got.")
        self.box.addWidget(beside(self.table, self.details), 1)
        self.box.addWidget(self.summary)
        self.table.picked.connect(self._show)
        self.search.textChanged.connect(self.table.search)
        self.which.currentIndexChanged.connect(self._filter)

    @staticmethod
    def _level(m):
        found = [stage[3:5] for stage in m["details"].get("stages", ()) if stage[4]]
        return levels(*max(found, key=lambda level: level[1])) if found else "–"

    def _words(self, m):
        name = self.controller.catalog.name
        return " ".join([m["title"], m["type"], RESULTS[m["result"]], *map(name, m["rewards"]),
                         *(source for source, _, _ in m["deaths"]), *m["details"].get("mates", ()), m["host"] or "",
                         *(stage.enemies for stage in stages(m, self.controller.catalog)), self._frame(m),
                         *(self._gear(path, parts) for path, parts, _ in m["earned"].get("affinity", ()))])

    def _filter(self):
        which = self.which.currentData()
        self.table.show_only(lambda m: not which or bool(m[which]))

    def _price(self, path):
        return advice.fair_price(self.controller.prices, self.controller.catalog.price_name(path))

    def _frame(self, m):
        name = m["details"].get("frame")
        return self.controller.catalog.warframe(name) if name else ""

    def _gear(self, path, parts):
        """Modular gear goes by the part that carries its mastery."""
        catalog = self.controller.catalog
        return catalog.name(next((part for part in parts if catalog.items.get(part, {}).get("m")), path))

    def refresh(self):
        c = self.controller
        rows = self.rows = describe(c.history.recent(), c.catalog, c.prices)
        self.troubles = c.history.troubles()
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

    # One mission

    def _show(self, m):
        if m is None:
            self.details.empty()
            return
        self.details.start(m["title"], f"{m['type']}. {RESULTS[m['result']]} {ago(m['ended'])}.")
        self._show_course(m)
        self._show_squad(m)
        self._show_downs(m)
        self._show_gear(m)
        self._show_rewards(m)
        self.details.finish()

    def _show_course(self, m):
        line, details = self.details.line, m["details"]
        self.details.section("Mission")
        parts = stages(m, self.controller.catalog)
        again = [other["seconds"] for other in same_again(m, self.rows)]
        note = ""
        if len(again) > 1:
            note = f"Completed {len(again)} times, {clock(sum(again) / len(again))} on average"
            note += f", {clock(min(again))} at best" if m["kind"] not in ENDLESS else ""
        line("Time", clock(m["seconds"]), note=note)
        if len(parts) == 1 and parts[0].enemies:
            line("Enemies", parts[0].enemies)
        elif len(parts) > 1:
            for i, part in enumerate(parts, 1):
                line(f"Stage {i}, {part.name}", clock(part.seconds), note=part.enemies)
        if details.get("enemies"):
            line("Enemies that appeared", f"{details['enemies']:,}")
        for came, killed in details.get("hunters", ()):
            line("Stalker or Acolyte", f"after {clock(came)}",
                 note=f"Killed in {counted(killed - came, 'second')}" if killed else "Not killed")
        if details.get("credits"):
            line("Credits for completing it", f"{details['credits']:,}")
        for trouble in self.troubles:
            if trouble["kind"] in TROUBLES and m["started"] <= trouble["time"] <= m["ended"]:
                line(TROUBLES[trouble["kind"]], f"after {clock(trouble['time'] - m['started'])}", color="bad")

    def _show_squad(self, m):
        mates, frame = m["details"].get("mates", ()), self._frame(m)
        if not (m["host"] or mates or frame):
            return
        self.details.section("Squad" if mates or m["squad"] and m["squad"] > 1 else "You")
        if frame:
            self.details.line("Your Warframe", frame)
        if m["host"] and (mates or m["host"] != SELF):
            self.details.line("Host", "You" if m["host"] == SELF else m["host"])
        others = [name for name in mates if name != m["host"]]
        if others:
            self.details.line("With", listed(others, 8))
        elif not mates and m["squad"] and m["squad"] > 1:
            self.details.line("Players", str(m["squad"]))
        if m["details"].get("mates_down"):
            self.details.line("Squadmates went down", counted(m["details"]["mates_down"], "time"))

    def _show_downs(self, m):
        if not m["deaths"]:
            return
        self.details.section("What downed you")
        times = m["details"].get("downs", ())
        for i, (source, level, damage) in enumerate(m["deaths"]):
            source = "The surroundings" if not source or source.startswith("/") else source
            self.details.line(source + (f", level {level}" if level else ""), f"{damage:,}",
                              note=f"After {clock(times[i])}" if i < len(times) else "")
        self.details.finish("Damage of the last hit. The game usually logs no more than the health you had left.",
                            stretch=False)

    def _show_gear(self, m):
        earned = m["earned"].get("affinity", ())
        if earned:
            self.details.section("Affinity earned")
            for path, parts, amount in earned[:GEAR]:
                self.details.line(self._gear(path, parts), f"{amount:,}")
            if len(earned) > GEAR:
                self.details.line(f"and {len(earned) - GEAR} more")

    def _show_rewards(self, m):
        name = self.controller.catalog.name
        if m["rewards"]:
            self.details.section("Relic rewards")
            for path in m["rewards"]:
                self.details.line(name(path), plat(self._price(path)))
        gains = [(path, count - m["rewards"].count(path)) for path, count in m["gains"].items()]
        gains = sorted((g for g in gains if g[1] > 0), key=lambda g: -self._price(g[0]) * g[1])
        money = [(title, m["earned"].get(key, 0)) for title, key in (("Credits", "credits"), ("Endo", "endo"))]
        money = [entry for entry in money if entry[1] > 0]
        if gains or money:
            self.details.section("New in your inventory afterwards")
            for title, amount in money:
                self.details.line(title, f"+{amount:,}")
            for path, count in gains[:MOST]:
                self.details.line(name(path), f"+{count:,}")
            if len(gains) > MOST:
                self.details.line(f"and {len(gains) - MOST} more")
        others = m["earned"].get("missions", 1) - 1
        if others and (gains or money or m["earned"].get("affinity")):
            self.details.finish(f"Affinity and new items include the {counted(others, 'mission')} before this one. The game "
                                "did not send your inventory in between.", stretch=False)
