"""Building blocks shared by the pages."""

from PyQt6.QtCore import QAbstractTableModel, QModelIndex, QSortFilterProxyModel, Qt, pyqtSignal
from PyQt6.QtGui import QPalette
from PyQt6.QtWidgets import (
    QAbstractItemView, QComboBox, QCompleter, QFrame, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QScrollArea, QSplitter,
    QTableView, QVBoxLayout, QWidget)

from . import look


def label(text="", muted=False, wrap=False, bold=False, bigger=0, color="", select=False):
    widget = QLabel(text)
    widget.setTextFormat(Qt.TextFormat.PlainText)
    widget.setWordWrap(wrap)
    if muted:
        widget.setForegroundRole(QPalette.ColorRole.PlaceholderText)
    if bold or bigger:
        font = widget.font()
        font.setBold(bold)
        font.setPointSizeF(font.pointSizeF() + bigger)
        widget.setFont(font)
    if color:
        tint(widget, color)
    if select:
        widget.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return widget


def bold_font(widget):
    font = widget.font()
    font.setBold(True)
    return font


def tint(widget, name):
    """Colour a label by name; an empty name gives it back its normal colour."""
    palette = QPalette()
    if name:
        palette.setColor(QPalette.ColorRole.WindowText, look.color(name))
    widget.setPalette(palette)


def clear(layout):
    while item := layout.takeAt(0):
        if widget := item.widget():
            widget.hide()
            widget.deleteLater()
        elif inner := item.layout():
            clear(inner)


def scrolling(widget):
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setFrameShape(QFrame.Shape.NoFrame)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    area.setWidget(widget)
    return area


def choice(options, tip=""):
    """A drop-down list of (text, value) pairs."""
    box = QComboBox()
    for text, value in options:
        box.addItem(text, value)
    box.setToolTip(tip)
    return box


class Picker(QComboBox):
    """A long drop-down list that can be searched by typing any part of a name."""

    def __init__(self, hint=""):
        super().__init__()
        self.setEditable(True)
        self.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.setMinimumContentsLength(16)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.lineEdit().setPlaceholderText(hint)
        self.completer().setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        self.completer().setFilterMode(Qt.MatchFlag.MatchContains)
        self.lineEdit().editingFinished.connect(self._settle)

    def fill(self, options, chosen=None):
        """Replace the (text, value) options without announcing a change."""
        self.blockSignals(True)
        self.clear()
        for text, value in options:
            self.addItem(text, value)
        self.setCurrentIndex(self.findData(chosen))
        self.blockSignals(False)

    def _settle(self):
        """Go back to the last choice when the typed text is not one of the options."""
        text = self.currentText().strip()
        found = self.findText(text, Qt.MatchFlag.MatchFixedString)
        if text and found < 0:
            found = self.currentIndex()
        self.setCurrentIndex(found)
        self.setEditText(self.itemText(found))

    def wheelEvent(self, event):
        # Scrolling past it should not change it.
        event.ignore()


class SearchBox(QLineEdit):
    def __init__(self, hint):
        super().__init__()
        self.setPlaceholderText(hint)
        self.setClearButtonEnabled(True)


class Column:
    """One table column: the value it sorts by, and how to show it. `color` returns a name from look.COLORS."""

    def __init__(self, title, value, text=None, color=None, width=0, number=False, tip=""):
        self.title, self.value, self.color, self.width, self.number, self.tip = title, value, color, width, number, tip
        self.text = text or (lambda row: str(value(row)))

    @property
    def align(self):
        side = Qt.AlignmentFlag.AlignRight if self.number else Qt.AlignmentFlag.AlignLeft
        return side | Qt.AlignmentFlag.AlignVCenter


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
            return look.color(column.color(row))
        if role == Qt.ItemDataRole.TextAlignmentRole:
            return column.align
        return None

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if orientation == Qt.Orientation.Horizontal:
            column = self.columns[section]
            if role == Qt.ItemDataRole.DisplayRole:
                return column.title
            if role == Qt.ItemDataRole.ToolTipRole:
                return column.tip or None
            if role == Qt.ItemDataRole.TextAlignmentRole:
                return column.align
        return None


class Filter(QSortFilterProxyModel):
    """Every word of the search has to be somewhere in the row's search text."""

    def __init__(self, search_text, parent=None):
        super().__init__(parent)
        self.search_text = search_text
        self.words = []
        self.accept = None
        self.setSortRole(Qt.ItemDataRole.UserRole)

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


def plain_table(view):
    """What all tables have in common."""
    view.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    view.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    view.setAlternatingRowColors(True)
    view.setShowGrid(False)
    view.setWordWrap(False)
    view.setTabKeyNavigation(False)
    view.verticalHeader().hide()
    view.verticalHeader().setDefaultSectionSize(view.fontMetrics().height() + 10)
    view.horizontalHeader().setHighlightSections(False)


class Table(QTableView):
    """A sortable, searchable table of objects. Emits the selected one, or None."""

    picked = pyqtSignal(object)

    def __init__(self, columns, search_text, key, sort=0, descending=True):
        super().__init__()
        self.key = key  # tells rows apart across refreshes
        self.source = Rows(columns, self)
        self.filter = Filter(search_text, self)
        self.filter.setSourceModel(self.source)
        self.setModel(self.filter)
        plain_table(self)
        self.setSortingEnabled(True)
        self.sort_by(sort, descending)
        header = self.horizontalHeader()
        for i, column in enumerate(columns):
            if column.width:
                header.resizeSection(i, column.width)
            else:
                header.setSectionResizeMode(i, QHeaderView.ResizeMode.Stretch)
        self.selectionModel().currentRowChanged.connect(lambda now, _: self.picked.emit(self.row_at(now)))

    def sort_by(self, column, descending=True):
        self.sortByColumn(column, Qt.SortOrder.DescendingOrder if descending else Qt.SortOrder.AscendingOrder)

    def row_at(self, index):
        return self.source.rows[self.filter.mapToSource(index).row()] if index.isValid() else None

    def set_rows(self, rows):
        kept = self.row_at(self.currentIndex())
        self.source.set_rows(rows)
        self.select(self.key(kept) if kept is not None else None)

    def select(self, key):
        """Select the row with this key; without one, tell the page nothing is selected."""
        for i in range(self.filter.rowCount() if key is not None else 0):
            index = self.filter.index(i, 0)
            if self.key(self.row_at(index)) == key:
                self.setCurrentIndex(index)
                self.scrollTo(index)
                return True
        self.picked.emit(None)
        return False

    def search(self, words):
        self.filter.words = words.casefold().split()
        self.filter.invalidateFilter()

    def show_only(self, accept):
        self.filter.accept = accept
        self.filter.invalidateFilter()

    def shown(self):
        return self.filter.rowCount()


class Details(QScrollArea):
    """Text beside a table that explains the selected row."""

    def __init__(self, hint):
        super().__init__()
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setMinimumWidth(240)
        self.hint = hint
        inner = QWidget()
        self.box = QVBoxLayout(inner)
        self.box.setContentsMargins(12, 2, 6, 6)
        self.box.setSpacing(5)
        self.setWidget(inner)
        self.empty()

    def clear(self):
        clear(self.box)

    def empty(self):
        clear(self.box)
        self.finish(self.hint)

    def start(self, title, subtitle=""):
        clear(self.box)
        self.box.addWidget(label(title, wrap=True, bold=True, bigger=2, select=True))
        if subtitle:
            self.box.addWidget(label(subtitle, muted=True, wrap=True))

    def section(self, text):
        self.box.addSpacing(8)
        self.box.addWidget(label(text, bold=True))

    def line(self, left, right="", color="", right_color="", note=""):
        row = QHBoxLayout()
        row.addWidget(label(left, wrap=True, color=color), 1)
        if right:
            row.addWidget(label(right, color=right_color), 0, Qt.AlignmentFlag.AlignTop)
        self.box.addLayout(row)
        if note:
            self.box.addWidget(label(note, muted=True, wrap=True))

    def finish(self, text="", stretch=True):
        if text:
            self.box.addWidget(label(text, muted=True, wrap=True))
        if stretch:
            self.box.addStretch(1)


def beside(main, side, share=(5, 2)):
    """Two widgets with a divider that can be dragged."""
    splitter = QSplitter()
    splitter.addWidget(main)
    splitter.addWidget(side)
    splitter.setChildrenCollapsible(False)
    splitter.setStretchFactor(0, share[0])
    splitter.setStretchFactor(1, share[1])
    splitter.setSizes([share[0] * 140, share[1] * 140])
    return splitter
