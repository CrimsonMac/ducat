"""The main window: navigation on the left, one page on the right."""

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QKeySequence, QShortcut
from PyQt6.QtWidgets import QApplication, QButtonGroup, QFrame, QHBoxLayout, QMainWindow, QPushButton, QStackedWidget, QVBoxLayout, QWidget

from .pages import CollectionPage, MasteryPage, MissionsPage, RelicsPage, TodayPage
from .settings import SettingsDialog
from .widgets import label, set_state

PAGES = (("today", "Today", TodayPage), ("collection", "Collection", CollectionPage), ("relics", "Relics", RelicsPage),
         ("mastery", "Mastery", MasteryPage), ("missions", "Missions", MissionsPage))
TICK = 30_000


class Window(QMainWindow):
    def __init__(self, controller):
        super().__init__()
        self.controller = controller
        self.hide_on_close = False
        self.setWindowTitle("Ducat")
        self.resize(1300, 800)
        self.setMinimumSize(1080, 600)
        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        row = QHBoxLayout(root)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)

        side = QFrame()
        side.setObjectName("sidebar")
        side.setFixedWidth(210)
        menu = QVBoxLayout(side)
        menu.setContentsMargins(12, 20, 12, 16)
        menu.setSpacing(4)
        brand = label("Ducat", name="brand")
        brand.setContentsMargins(12, 0, 0, 12)
        menu.addWidget(brand)
        row.addWidget(side)
        self.stack = QStackedWidget()
        row.addWidget(self.stack, 1)

        self.pages, self.buttons, self.stale = {}, {}, set()
        group = QButtonGroup(self)
        for i, (key, title, make) in enumerate(PAGES):
            button = QPushButton(title)
            button.setCheckable(True)
            button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            button.clicked.connect(lambda _, k=key: self.show_page(k))
            QShortcut(QKeySequence(f"Ctrl+{i + 1}"), self, activated=lambda k=key: self.show_page(k))
            group.addButton(button)
            menu.addWidget(button)
            page = make(controller)
            self.stack.addWidget(page)
            self.pages[key], self.buttons[key] = page, button
        menu.addStretch(1)
        self.status = label("", "small", wrap=True)
        self.status.setContentsMargins(12, 0, 8, 8)
        menu.addWidget(self.status)
        settings = QPushButton("Settings")
        settings.clicked.connect(self.open_settings)
        menu.addWidget(settings)

        QShortcut(QKeySequence.StandardKey.Find, self, activated=self._focus_search)
        self.pages["today"].go.connect(self.show_page)
        controller.changed.connect(lambda: self._mark(*self.pages))
        controller.world_changed.connect(lambda: self._mark("today"))
        controller.missions_changed.connect(lambda: self._mark("missions"))
        controller.status_changed.connect(self._status_changed)
        self.clock = QTimer(self)
        self.clock.setInterval(TICK)
        self.clock.timeout.connect(self._tick)
        self._mark(*self.pages)
        self.show_page("today")
        self.stack.setFocus()
        self._show_status()

    def show_page(self, key):
        self.buttons[key].setChecked(True)
        self.stack.setCurrentWidget(self.pages[key])
        self._refresh()

    def _mark(self, *keys):
        self.stale.update(keys)
        self._refresh()

    def _refresh(self):
        """Pages are filled when they are looked at, not before."""
        key = next(k for k, page in self.pages.items() if page is self.stack.currentWidget())
        if self.isVisible() and key in self.stale:
            self.stale.discard(key)
            self.pages[key].refresh()

    def _status_changed(self):
        self._show_status()
        if not self.controller.inventory:
            self._mark("today")

    def _show_status(self):
        text, state = self.controller.status()
        self.status.setText(text)
        set_state(self.status, state)

    def _tick(self):
        self._show_status()
        self.pages["today"].tick()

    def _focus_search(self):
        search = getattr(self.stack.currentWidget(), "search", None)
        if search:
            search.setFocus(Qt.FocusReason.ShortcutFocusReason)
            search.selectAll()

    def open_settings(self):
        SettingsDialog(self.controller, self).exec()
        self._show_status()
        self._mark("today")

    def showEvent(self, event):
        super().showEvent(event)
        self.controller.set_visible(True)
        self.clock.start()
        self._tick()
        self._refresh()

    def hideEvent(self, event):
        super().hideEvent(event)
        self.controller.set_visible(False)
        self.clock.stop()

    def closeEvent(self, event):
        super().closeEvent(event)
        if not self.hide_on_close or not self.controller.config["keep_in_tray"]:
            QApplication.quit()
