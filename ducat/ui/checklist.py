"""The list of daily and weekly missions on the Today page."""

import time

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QHeaderView, QMenu, QPushButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget

from ..core.checklist import checklist
from ..text import counted, span
from .widgets import bold_font

KEY = Qt.ItemDataRole.UserRole
NIGHTWAVE = "Nightwave"


class Checklist(QWidget):
    def __init__(self, controller):
        super().__init__()
        self.controller = controller
        self.filling = False
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Task", "Time left"])
        self.tree.setSelectionMode(QTreeWidget.SelectionMode.NoSelection)
        self.tree.setRootIsDecorated(False)
        self.tree.setIndentation(10)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._menu)
        self.tree.itemChanged.connect(self._ticked)
        header = self.tree.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        box.addWidget(self.tree, 1)
        self.unhide = QPushButton()
        self.unhide.clicked.connect(lambda: self._hide(None))
        box.addWidget(self.unhide)

    def refresh(self):
        c, now = self.controller, time.time()
        place = self.tree.verticalScrollBar().value()
        self.filling, self.rows = True, []
        self.tree.clear()
        hidden = c.config["hidden_tasks"]
        self.unhide.setVisible(bool(hidden))
        self.unhide.setText(f"Show {counted(len(hidden), 'hidden task')} again")
        if not c.world:
            self.tree.addTopLevelItem(QTreeWidgetItem(["Could not be loaded" if c.world_failed else "Loading…"]))
        for title, tasks in checklist(c.world, c.catalog, c.snapshot, c.config["ticked"], now) if c.world else ():
            tasks = [t for t in tasks if t.key not in hidden]
            if not tasks:
                continue
            head = QTreeWidgetItem([f"{title}  ({sum(t.done for t in tasks)} of {len(tasks)})"])
            head.setFont(0, bold_font(self.tree))
            self.tree.addTopLevelItem(head)
            for task in tasks:
                # What a Nightwave task is called says little about what to do.
                text = task.detail or task.name if title == NIGHTWAVE else \
                    "\n".join([task.name, *task.detail.split("; ")]).strip()
                row = QTreeWidgetItem([text, span(task.ends - now)])
                row.setData(0, KEY, None if title == NIGHTWAVE else task.key)
                row.setCheckState(0, Qt.CheckState.Checked if task.done else Qt.CheckState.Unchecked)
                if task.known:
                    row.setFlags(row.flags() & ~Qt.ItemFlag.ItemIsUserCheckable)
                row.setToolTip(0, "Done according to your inventory" if task.known else
                               f"{task.name}: {task.detail}" if title == NIGHTWAVE else "")
                row.setTextAlignment(1, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop)
                head.addChild(row)
                self.rows.append((row, task))
        self.tree.expandAll()
        self.filling = False
        self.tree.verticalScrollBar().setValue(place)

    def tick(self):
        now = time.time()
        if any(task.ends <= now for _, task in self.rows):
            self.refresh()
            return
        self.filling = True
        for row, task in self.rows:
            row.setText(1, span(task.ends - now))
        self.filling = False

    def _ticked(self, row, column):
        task = next((t for r, t in self.rows if r is row), None)
        if self.filling or column or not task:
            return
        task.done = row.checkState(0) == Qt.CheckState.Checked
        self.controller.tick(task.key, task.ends if task.done else 0)
        self.filling = True
        head = row.parent()
        done = sum(head.child(i).checkState(0) == Qt.CheckState.Checked for i in range(head.childCount()))
        head.setText(0, f"{head.text(0).partition('  (')[0]}  ({done} of {head.childCount()})")
        self.filling = False

    def _menu(self, at):
        row = self.tree.itemAt(at)
        key = row.data(0, KEY) if row else None
        if key:
            menu = QMenu(self)
            menu.addAction("Hide this task", lambda: self._hide(key))
            menu.exec(self.tree.viewport().mapToGlobal(at))

    def _hide(self, key):
        """Hide one task, or show all again."""
        config = self.controller.config
        config["hidden_tasks"] = [*config["hidden_tasks"], key] if key else []
        self.refresh()
