"""What every page has in common."""

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QHBoxLayout, QPushButton, QStackedLayout, QVBoxLayout, QWidget

from ..widgets import label


class Page(QWidget):
    """One entry in the sidebar.

    A page builds its widgets in build(), into self.box, and fills them in
    refresh(). The window calls refresh() when the page is looked at and
    something in `watches` changed since the last time, so pages that are not
    open cost nothing.
    """

    key = ""  # names the page in links between pages, and its icon
    title = ""
    watches = ("inventory",)  # of: inventory, world, missions, log
    needs_items = True  # wait for the item data before filling it in
    needs_inventory = False  # show a hint instead until there is one

    go = pyqtSignal(str)  # open another page
    said = pyqtSignal(str)  # a short message for the status bar

    def __init__(self, controller):
        super().__init__()
        self.controller = controller
        self.search = None  # the box Ctrl+F goes to
        self._stack = QStackedLayout(self)
        content = QWidget()
        self.box = QVBoxLayout(content)
        self._stack.addWidget(content)
        if self.needs_inventory:
            self._stack.addWidget(self._hint())
        self.build()

    def build(self):
        raise NotImplementedError

    def refresh(self):
        """Fill in the current data."""

    def tick(self):
        """Called every half minute while the page is open, for clocks."""

    def opened(self):
        """The page is on screen."""

    def closed(self):
        """The page is no longer on screen."""

    def update_page(self):
        if self.needs_inventory:
            self._stack.setCurrentIndex(0 if self.controller.inventory else 1)
            if not self.controller.inventory:
                return
        self.refresh()

    def _hint(self):
        page = QWidget()
        box = QVBoxLayout(page)
        box.addStretch(2)
        text = label("This page needs your inventory.", bold=True)
        box.addWidget(text, 0, Qt.AlignmentFlag.AlignHCenter)
        row = QHBoxLayout()
        button = QPushButton("Go to Today to connect it")
        button.clicked.connect(lambda: self.go.emit("today"))
        row.addStretch(1)
        row.addWidget(button)
        row.addStretch(1)
        box.addLayout(row)
        box.addStretch(3)
        return page
