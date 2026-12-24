"""Building blocks shared by the pages."""

from PyQt6.QtCore import QAbstractTableModel, QModelIndex, QSortFilterProxyModel, Qt, pyqtSignal
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QAbstractItemView, QButtonGroup, QFrame, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QPushButton,
    QTableView, QVBoxLayout, QWidget)

from . import theme


def label(text="", role="", wrap=False, name="", color=""):
    widget = QLabel(text)
    widget.setTextFormat(Qt.TextFormat.PlainText)
    widget.setWordWrap(wrap)
    if role:
        widget.setProperty("role", role)
    if name:
        widget.setObjectName(name)
    if color:
        widget.setStyleSheet(f"color: {color};")
    return widget


def set_state(widget, state):
    if widget.property("state") != state:
        widget.setProperty("state", state)
        widget.style().unpolish(widget)
        widget.style().polish(widget)


def clear(layout):
    while item := layout.takeAt(0):
        if widget := item.widget():
            widget.hide()
            widget.deleteLater()
        elif inner := item.layout():
            clear(inner)


class Column:
    """One table column: how to get the value it sorts by, and how to show it."""

    def __init__(self, title, value, text=None, color=None, width=0, number=False, tip=""):
        self.title, self.value, self.color, self.width, self.number, self.tip = title, value, color, width, number, tip
        self.text = text or (lambda row: str(value(row)))


class Rows(QAbstractTableModel):
    def __init__(self, columns, parent=None):
        super().__init__(parent)
        self.columns = columns
        self.rows = []

    def set_rows(self, rows):
        self.beginResetModel()
        self.rows = rows
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.columns)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        row, column = self.rows[index.row()], self.columns[index.column()]
        if role == Qt.ItemDataRole.DisplayRole:
            return column.text(row)
        if role == Qt.ItemDataRole.UserRole:
            return column.value(row)
        if role == Qt.ItemDataRole.ForegroundRole and column.color:
            color = column.color(row)
            return QColor(color) if color else None
        if role == Qt.ItemDataRole.TextAlignmentRole:
            side = Qt.AlignmentFlag.AlignRight if column.number else Qt.AlignmentFlag.AlignLeft
            return side | Qt.AlignmentFlag.AlignVCenter
        return None

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if orientation != Qt.Orientation.Horizontal:
            return None
        column = self.columns[section]
        if role == Qt.ItemDataRole.DisplayRole:
            return column.title
        if role == Qt.ItemDataRole.ToolTipRole:
            return column.tip or None
        if role == Qt.ItemDataRole.TextAlignmentRole:
            side = Qt.AlignmentFlag.AlignRight if column.number else Qt.AlignmentFlag.AlignLeft
            return side | Qt.AlignmentFlag.AlignVCenter
        return None


class Filter(QSortFilterProxyModel):
    """Every word of the search has to appear somewhere in the row's search text."""

    def __init__(self, search_text, parent=None):
        super().__init__(parent)
        self.search_text = search_text
        self.words = []
        self.accept = None
        self.setSortRole(Qt.ItemDataRole.UserRole)

    def refresh(self, words=None, accept=None):
        if words is not None:
            self.words = words.casefold().split()
        if accept is not None:
            self.accept = accept
        self.invalidateFilter()

    def filterAcceptsRow(self, index, parent):
        row = self.sourceModel().rows[index]
        if self.accept and not self.accept(row):
            return False
        if not self.words:
            return True
        text = self.search_text(row).casefold()
        return all(word in text for word in self.words)

    def lessThan(self, left, right):
        role = Qt.ItemDataRole.UserRole
        return self.sourceModel().data(left, role) < self.sourceModel().data(right, role)


class Table(QTableView):
    picked = pyqtSignal(object)

    def __init__(self, columns, search_text, sort=0, descending=True):
        super().__init__()
        self.source = Rows(columns, self)
        self.filter = Filter(search_text, self)
        self.filter.setSourceModel(self.source)
        self.setModel(self.filter)
        self.setSortingEnabled(True)
        self.sortByColumn(sort, Qt.SortOrder.DescendingOrder if descending else Qt.SortOrder.AscendingOrder)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setAlternatingRowColors(True)
        self.setShowGrid(False)
        self.setWordWrap(False)
        self.verticalHeader().hide()
        self.verticalHeader().setDefaultSectionSize(36)
        header = self.horizontalHeader()
        header.setHighlightSections(False)
        for i, column in enumerate(columns):
            if column.width:
                header.setSectionResizeMode(i, QHeaderView.ResizeMode.Interactive)
                header.resizeSection(i, column.width)
            else:
                header.setSectionResizeMode(i, QHeaderView.ResizeMode.Stretch)
        self.selectionModel().currentRowChanged.connect(lambda now, _: self.picked.emit(self.row_at(now)))

    def row_at(self, index):
        return self.source.rows[self.filter.mapToSource(index).row()] if index.isValid() else None

    def set_rows(self, rows, key):
        """Replace the rows, keeping the selected one selected."""
        kept = self.row_at(self.currentIndex())
        self.source.set_rows(rows)
        if kept is not None:
            wanted = key(kept)
            for i in range(self.filter.rowCount()):
                index = self.filter.index(i, 0)
                if key(self.row_at(index)) == wanted:
                    self.setCurrentIndex(index)
                    return
        self.picked.emit(None)


class Chips(QWidget):
    """A row of buttons of which one is on."""

    chosen = pyqtSignal(str)

    def __init__(self, options):
        super().__init__()
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        self.group = QButtonGroup(self)
        self.buttons = {}
        for option in options:
            button = QPushButton(option)
            button.setObjectName("chip")
            button.setCheckable(True)
            button.clicked.connect(lambda _, o=option: self.chosen.emit(o))
            self.group.addButton(button)
            self.buttons[option] = button
            row.addWidget(button)
        next(iter(self.buttons.values())).setChecked(True)

    def value(self):
        return next(o for o, b in self.buttons.items() if b.isChecked())

    def choose(self, option):
        self.buttons[option].setChecked(True)
        self.chosen.emit(option)


class Page(QWidget):
    """A titled page. `needs_inventory` pages explain themselves while there is none."""

    def __init__(self, title, subtitle=""):
        super().__init__()
        self.setObjectName("page")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(26, 22, 26, 22)
        self.body.setSpacing(14)
        self.body.addWidget(label(title, name="title"))
        self.subtitle = label(subtitle, "muted", wrap=True)
        self.subtitle.setVisible(bool(subtitle))
        self.body.addWidget(self.subtitle)

    def set_subtitle(self, text):
        self.subtitle.setText(text)
        self.subtitle.setVisible(bool(text))


class SearchBox(QLineEdit):
    def __init__(self, hint):
        super().__init__()
        self.setPlaceholderText(hint)
        self.setClearButtonEnabled(True)
        self.setMinimumWidth(240)


class Details(QFrame):
    """The panel beside a table that explains the selected row."""

    def __init__(self, hint):
        super().__init__()
        self.setObjectName("card")
        self.setFixedWidth(310)
        self.hint = hint
        self.box = QVBoxLayout(self)
        self.box.setContentsMargins(18, 16, 18, 16)
        self.box.setSpacing(8)
        self.start()
        self.finish(self.hint)

    def start(self, title="", subtitle=""):
        clear(self.box)
        if title:
            self.box.addWidget(label(title, "heading", wrap=True))
        if subtitle:
            self.box.addWidget(label(subtitle, "small", wrap=True))

    def section(self, text):
        self.box.addSpacing(6)
        self.box.addWidget(label(text, "small"))

    def line(self, left, right="", color="", right_color="", note=""):
        row = QHBoxLayout()
        row.setSpacing(10)
        text = label(left, wrap=True, color=color)
        row.addWidget(text, 1)
        if right:
            row.addWidget(label(right, color=right_color or theme.MUTED), 0, Qt.AlignmentFlag.AlignTop)
        pair = QVBoxLayout()
        pair.setSpacing(1)
        pair.addLayout(row)
        if note:
            pair.addWidget(label(note, "small", wrap=True))
        self.box.addLayout(pair)

    def finish(self, text=""):
        if text:
            self.box.addWidget(label(text, "muted", wrap=True))
        self.box.addStretch(1)
