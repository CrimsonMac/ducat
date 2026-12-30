"""The game's log, readable and searchable."""

import time
from pathlib import Path

from PyQt6.QtCore import QAbstractTableModel, QModelIndex, Qt, QTimer
from PyQt6.QtGui import QFontDatabase
from PyQt6.QtWidgets import (
    QFileDialog, QHBoxLayout, QHeaderView, QPlainTextEdit, QPushButton, QSplitter, QTableView, QVBoxLayout, QWidget)

from ...game.log import LogTail, read_log
from ...game.logbook import TOPICS, Logbook
from ...text import counted, date, when
from .. import look
from ..files import LOGS, save_log, show_log
from ..widgets import SearchBox, choice, label, plain_table
from .base import Page

VIEWS = (("Highlights", "told"), ("Everything", ""), ("Warnings and errors", "problems"))
TYPING = 200  # ms without a key before the search starts
FORGET = 60_000  # ms after leaving the page before the log is dropped from memory


class Lines(QAbstractTableModel):
    """The matching lines. Each is explained only when it is drawn."""

    TITLES = ("Time", "Topic", "What happened")

    def __init__(self, parent=None):
        super().__init__(parent)
        self.book, self.found = Logbook(), []

    def show(self, book, found):
        self.beginResetModel()
        self.book, self.found = book, found
        self.endResetModel()

    def append(self, found):
        if found:
            first = len(self.found)
            self.beginInsertRows(QModelIndex(), first, first + len(found) - 1)
            self.found += found
            self.endInsertRows()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.found)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.TITLES)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if role not in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.ForegroundRole):
            return None
        i = self.found[index.row()]
        if role == Qt.ItemDataRole.ForegroundRole:
            if index.column() < 2:
                return look.color("muted")
            return look.color("bad") if self.book.is_problem(i) else None
        if index.column() == 0:
            return self.time(i)
        entry = self.book.entry(i)
        return entry.topic if index.column() == 1 else entry.text

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if orientation == Qt.Orientation.Horizontal:
            if role == Qt.ItemDataRole.DisplayRole:
                return self.TITLES[section]
            if role == Qt.ItemDataRole.TextAlignmentRole:
                return Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        return None

    def time(self, i):
        clock = self.book.clock(i)
        return time.strftime("%H:%M:%S", time.localtime(clock)) if clock else f"{self.book.seconds(i):.1f} s"


class LogPage(Page):
    key, title = "log", "Log"
    watches = ("log",)
    needs_items = False

    def build(self):
        self.opened_file = None  # a saved log; None: the current one
        self.book = self.tail = None
        self.loading = 0

        bar = QHBoxLayout()
        self.search = SearchBox("Search the log")
        self.view = choice(VIEWS, "Highlights: the lines Ducat can put in plain words")
        self.topic = choice([("All topics", ""), *((topic, topic) for topic in TOPICS)])
        bar.addWidget(self.search, 1)
        bar.addWidget(self.view)
        bar.addWidget(self.topic)
        self.box.addLayout(bar)

        self.lines = Lines(self)
        self.table = QTableView()
        self.table.setModel(self.lines)
        plain_table(self.table)
        header = self.table.horizontalHeader()
        header.resizeSection(0, 85)
        header.resizeSection(1, 90)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.table.selectionModel().currentRowChanged.connect(self._show)

        below = QWidget()
        box = QVBoxLayout(below)
        box.setContentsMargins(0, 4, 0, 0)
        row = QHBoxLayout()
        row.addWidget(label("Full line", muted=True), 1)
        self.around = QPushButton("Show the lines around it")
        self.around.clicked.connect(self._show_around)
        row.addWidget(self.around)
        box.addLayout(row)
        self.full = QPlainTextEdit()
        self.full.setReadOnly(True)
        self.full.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        box.addWidget(self.full)
        splitter = QSplitter(Qt.Orientation.Vertical)
        splitter.addWidget(self.table)
        splitter.addWidget(below)
        splitter.setChildrenCollapsible(False)
        splitter.setStretchFactor(0, 1)
        splitter.setSizes([480, 120])
        self.box.addWidget(splitter, 1)

        bar = QHBoxLayout()
        self.about = label(muted=True)
        self.which = choice([], "The current log, those of earlier sessions, and with a place behind the time those saved after Arbitrations")
        self.which.currentIndexChanged.connect(lambda: self.open_file(self.which.currentData()))
        choose = QPushButton("Open a file…")
        choose.clicked.connect(self._choose)
        folder = QPushButton("Open folder")
        folder.setToolTip("Show this log in your file manager")
        folder.clicked.connect(lambda: show_log(self.controller, self.window(), self.opened_file))
        self.save = QPushButton("Save a copy")
        self.save.setToolTip("Copy this log to your downloads folder")
        self.save.clicked.connect(lambda: save_log(self.controller, self.window(), self.opened_file))
        bar.addWidget(self.about, 1)
        for button in (self.which, choose, folder, self.save):
            bar.addWidget(button)
        self.box.addLayout(bar)

        self.typing = QTimer(self, singleShot=True, interval=TYPING)
        self.typing.timeout.connect(lambda: self._filter())
        self.forget = QTimer(self, singleShot=True, interval=FORGET)
        self.forget.timeout.connect(self._drop)
        self.search.textChanged.connect(lambda: self.typing.start())
        self.view.currentIndexChanged.connect(lambda: self._filter())
        self.topic.currentIndexChanged.connect(lambda: self._filter())
        self.controller.watcher.grew.connect(self._grew)
        self.controller.keeper.changed.connect(self._list)
        self._show(QModelIndex())

    # Reading

    @property
    def path(self):
        return self.opened_file or self.controller.log_path

    def opened(self):
        self.forget.stop()
        if self.book:
            self._grew()
        elif not self.loading:
            self._load()

    def closed(self):
        self.forget.start()

    def refresh(self):
        self._list()
        if not self.tail or Path(self.tail.path) != Path(self.path or ""):
            self._load()

    def _list(self):
        """The logs to choose from."""
        options = [("Current log", "")] + [(when(k.started), str(k.path)) for k in self.controller.kept_logs()]
        options += [(f"{when(k.started)}, {k.place.replace('-', ' ')}", str(k.path)) for k in self.controller.arbitration_logs()]
        shown = str(self.opened_file or "")
        if shown not in [path for _, path in options]:
            options.append((self.opened_file.name, shown))
        if options != [(self.which.itemText(i), self.which.itemData(i)) for i in range(self.which.count())]:
            self.which.blockSignals(True)
            self.which.clear()
            for text, path in options:
                self.which.addItem(text, path)
            self.which.blockSignals(False)
        self.which.blockSignals(True)
        self.which.setCurrentIndex(self.which.findData(shown))
        self.which.blockSignals(False)
        self.save.setEnabled(bool(self.path))

    def open_file(self, path):
        self.opened_file = Path(path) if path else None
        self._list()
        self._load()

    def _choose(self):
        path, _ = QFileDialog.getOpenFileName(self, "Open a saved log", "", LOGS)
        if path:
            self.open_file(path)

    def _name(self, path):
        catalog = self.controller.catalog
        return catalog.name(path) if catalog and path in catalog.items else path.rpartition("/")[2]

    def _load(self):
        self.loading += 1
        this, path, saved = self.loading, self.path, bool(self.opened_file)
        self.book = self.tail = None
        self.lines.show(Logbook(), [])
        self._show(QModelIndex())
        if not path:
            self.loading = 0
            self.about.setText("Warframe's log was not found. Choose it in Settings, or open a saved one.")
            return
        self.about.setText("Reading…")

        def work():
            book, tail = Logbook(self._name), LogTail(path)
            book.add(read_log(path).split(b"\n") if saved else tail.lines())
            return book, tail

        def loaded(result, error):
            if this != self.loading:
                return  # another log was opened in the meantime
            self.loading = 0
            if error:
                self.about.setText("The log could not be read.")
                return
            self.book, self.tail = result
            self._filter()

        self.controller.jobs.run(work, loaded)

    def _drop(self):
        if not self.loading:
            self.book = self.tail = None
            self.lines.show(Logbook(), [])

    def _grew(self):
        if self.book is None or self.opened_file or not self.isVisible():
            return
        before = len(self.book)
        lines = self.tail.lines()
        if self.tail.restarted:
            self._load()  # a new launch began a new log
            return
        self.book.add(lines)
        if len(self.book) > before:
            follow = self._at_end()
            self.lines.append(self.book.find(*self._wanted(), start=before))
            self._describe()
            if follow:
                self.table.scrollToBottom()

    # Showing

    def _at_end(self):
        bar = self.table.verticalScrollBar()
        return bar.value() >= bar.maximum()

    def _wanted(self):
        return self.search.text(), self.topic.currentData(), self.view.currentData()

    def _filter(self, keep=None):
        if not self.book:
            return
        kept = self._line(self.table.currentIndex()) if keep is None else keep
        self.lines.show(self.book, self.book.find(*self._wanted()))
        self._describe()
        self._show(QModelIndex())
        if kept in self.lines.found:
            index = self.lines.index(self.lines.found.index(kept), 0)
            self.table.setCurrentIndex(index)
            self.table.scrollTo(index, QTableView.ScrollHint.PositionAtCenter)
        else:
            self.table.scrollToBottom()

    def _describe(self):
        path = Path(self.path)
        started = f", started {date(self.book.epoch)}, {time.strftime('%H:%M', time.localtime(self.book.epoch))}" \
            if self.book.epoch else ""
        name = path.name if self.opened_file else "Current log"
        self.about.setText(f"{name}{started}. Showing {len(self.lines.found):,} of {counted(len(self.book), 'line')}.")
        self.about.setToolTip(str(path))

    def _line(self, index):
        return self.lines.found[index.row()] if index.isValid() and index.row() < len(self.lines.found) else None

    def _show(self, index, _=None):
        line = self._line(index)
        self.full.setPlainText("" if line is None else self.book.entry(line).raw)
        self.around.setEnabled(line is not None and any(self._wanted()))

    def _show_around(self):
        line = self._line(self.table.currentIndex())
        for box, value in ((self.view, self.view.findData("")), (self.topic, 0)):
            box.blockSignals(True)
            box.setCurrentIndex(value)
            box.blockSignals(False)
        self.search.blockSignals(True)
        self.search.clear()
        self.search.blockSignals(False)
        self._filter(line)
