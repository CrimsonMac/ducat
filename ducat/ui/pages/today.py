"""What is worth doing right now."""

import time

from PyQt6.QtCore import QEvent, Qt, pyqtSignal
from PyQt6.QtGui import QPalette
from PyQt6.QtWidgets import (
    QFrame, QHBoxLayout, QHeaderView, QPushButton, QTabWidget, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from ...core import advice
from ...text import counted, span
from .. import look
from ..checklist import Checklist
from ..widgets import beside, bold_font, clear, label, scrolling
from .base import Page

ERAS = ("Lith", "Meso", "Neo", "Axi", "Requiem", "Omnia")
PAGE_OF = {"relic": "relics", "claim": "mastery", "build": "mastery", "sell": "collection", "baro": "baro",
           "rank": "mastery"}


class TipRow(QFrame):
    """One suggestion. Click it for the page behind it."""

    clicked = pyqtSignal(str)

    def __init__(self, tip):
        super().__init__()
        self.tip, self.page = tip, tip.page or PAGE_OF[tip.kind]
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setAccessibleName(tip.title)
        self.setBackgroundRole(QPalette.ColorRole.AlternateBase)
        row = QHBoxLayout(self)
        row.setContentsMargins(8, 8, 10, 8)
        row.setSpacing(12)
        picture = label()
        picture.setPixmap(look.icon(self.page).pixmap(22, 22))
        row.addWidget(picture, 0, Qt.AlignmentFlag.AlignTop)
        words = QVBoxLayout()
        words.setSpacing(2)
        words.addWidget(label(tip.title, bold=True, wrap=True))
        for line in (*tip.extra, tip.detail):
            words.addWidget(label(line, wrap=True, muted=line is tip.detail))
        row.addLayout(words, 1)
        self.clock = label(muted=True)
        row.addWidget(self.clock, 0, Qt.AlignmentFlag.AlignTop)
        self.tick()

    def tick(self):
        if self.tip.until:
            word = "in" if self.tip.kind == "baro" and "coming" in self.tip.title else "ends in"
            self.clock.setText(f"{word} {span(self.tip.until - time.time())}")

    def event(self, event):
        if event.type() in (QEvent.Type.Enter, QEvent.Type.FocusIn):
            self.setAutoFillBackground(True)
        elif event.type() in (QEvent.Type.Leave, QEvent.Type.FocusOut):
            self.setAutoFillBackground(self.hasFocus() and event.type() == QEvent.Type.Leave)
        return super().event(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.pos()):
            self.clicked.emit(self.page)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.clicked.emit(self.page)
        else:
            super().keyPressEvent(event)


class TodayPage(Page):
    key, title = "today", "Today"
    watches = ("inventory", "world")

    def build(self):
        self.rows, self.times = [], []
        inner = QWidget()
        self.tips = QVBoxLayout(inner)
        self.tips.setContentsMargins(0, 0, 8, 0)
        self.tips.setSpacing(2)

        self.fissures = QTreeWidget()
        self.fissures.setHeaderLabels(["Fissure", "Ends in"])
        self.fissures.setSelectionMode(QTreeWidget.SelectionMode.NoSelection)
        self.fissures.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        header = self.fissures.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.checklist = Checklist(self.controller)
        tabs = QTabWidget()
        tabs.setDocumentMode(True)
        tabs.addTab(self.fissures, "Fissures")
        tabs.addTab(self.checklist, "Checklist")
        self.box.addWidget(beside(scrolling(inner), tabs, (3, 2)))

    def refresh(self):
        c = self.controller
        clear(self.tips)
        self.rows = []
        if c.inventory:
            for tip in advice.tips(c.inventory, c.prices, c.world):
                row = TipRow(tip)
                row.clicked.connect(self.go)
                self.rows.append(row)
                self.tips.addWidget(row)
            if not self.rows:
                self.tips.addWidget(label("Nothing stands out right now.", muted=True))
        elif c.config["read_inventory"]:
            self._say("Waiting for your inventory",
                      "Start Warframe. If it is already running, go to a relay or your dojo. The game downloads your "
                      "inventory at those moments, and Ducat picks it up a few seconds later.")
        else:
            self._offer()
        self.tips.addStretch(1)
        self._fill_fissures()
        self.checklist.refresh()

    def _say(self, title, *lines):
        self.tips.addWidget(label(title, bold=True, bigger=2, wrap=True))
        for line in lines:
            self.tips.addSpacing(6)
            self.tips.addWidget(label(line, wrap=True))

    def _offer(self):
        self._say("Connect your inventory",
                  "Ducat can read your inventory from the running game. It then tells you which relics to open, what "
                  "you can build and what you can sell.",
                  "It only reads, only right after the game has downloaded your inventory, and leaves your login "
                  "alone. After a mission it also reads the squad's kills and damage from the score screen, which "
                  "Settings can turn off. Nothing is sent anywhere.",
                  "Digital Extremes has not approved this. Its rule for all third-party software is that you use it "
                  "at your own risk.")
        self.tips.addSpacing(10)
        row = QHBoxLayout()
        button = QPushButton("Connect inventory")
        button.clicked.connect(lambda: (self.controller.allow_reading(True), self.refresh()))
        row.addWidget(button)
        row.addStretch(1)
        self.tips.addLayout(row)
        self.tips.addSpacing(10)
        self.tips.addWidget(label("Prices, fissures, missions, the damage calculator and the log reader work "
                                  "without it.", muted=True, wrap=True))

    def _fill_fissures(self):
        c = self.controller
        self.fissures.clear()
        self.times = []
        if not c.world:
            self.fissures.addTopLevelItem(QTreeWidgetItem(
                ["Could not be loaded" if c.world_failed else "Loading…"]))
            return
        owned = {}
        for path, count in (c.inventory.stacks if c.inventory else {}).items():
            relic = c.catalog.relics.get(path)
            if relic:
                owned[relic["era"]] = owned.get(relic["era"], 0) + count
        now = time.time()
        for era in ERAS:
            found = [f for f in c.world.open_fissures(now) if f.era == era and not f.storm]
            if not found:
                continue
            count = sum(n for e, n in owned.items() if found[0].takes(e))
            head = QTreeWidgetItem([era + (f"  ({counted(count, 'relic')})" if c.inventory else "")])
            head.setForeground(0, look.color(era))
            head.setFont(0, bold_font(self.fissures))
            self.fissures.addTopLevelItem(head)
            for f in sorted(found, key=lambda f: (f.steel_path, f.closes)):
                where = advice.place(c.catalog, f) + (", Steel Path" if f.steel_path else "")
                row = QTreeWidgetItem([where, span(f.closes - now)])
                row.setTextAlignment(1, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                row.setToolTip(0, where)
                head.addChild(row)
                self.times.append((row, f.closes))
        self.fissures.expandAll()

    def tick(self):
        self.checklist.tick()
        now = time.time()
        if any(closes <= now for _, closes in self.times):
            self.update_page()
            return
        for row in self.rows:
            row.tick()
        for row, closes in self.times:
            row.setText(1, span(closes - now))
