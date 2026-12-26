"""The main window: menu bar, list of pages, one page, status bar."""

from functools import partial

from PyQt6.QtCore import QByteArray, QEvent, QSize, Qt, QTimer
from PyQt6.QtGui import QKeySequence
from PyQt6.QtWidgets import (
    QApplication, QFileDialog, QFrame, QHBoxLayout, QListWidget, QListWidgetItem, QMainWindow, QMessageBox, QPushButton, QSplitter,
    QStackedWidget, QWidget)

from .. import APP_NAME, __version__
from ..text import counted
from . import look
from .files import LOGS, save_log
from .pages import PAGES
from .settings import SettingsDialog
from .update import UpdateDialog
from .widgets import label, tint

TICK = 30_000
MESSAGE = 8_000
ABOUT = """<b>{name} {version}</b><br>A lightweight Warframe companion.<br><br>
Free software under the GPL, version 3. Not affiliated with Digital Extremes.<br>
Prices come from warframe.market, item data from Warframe's public export."""


class Window(QMainWindow):
    def __init__(self, controller):
        super().__init__()
        self.controller = controller
        self.hide_on_close = False
        self.setWindowTitle(APP_NAME)

        self.list = QListWidget()
        self.list.setFrameShape(QFrame.Shape.NoFrame)
        self.list.setIconSize(QSize(22, 22))
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.stack = QStackedWidget()
        self.pages, self.stale, self.open_page = {}, set(), None
        for make in PAGES:
            page = make(controller)
            page.go.connect(self.show_page)
            page.said.connect(lambda text: self.statusBar().showMessage(text, MESSAGE))
            self.pages[page.key] = page
            self.stack.addWidget(page)
            item = QListWidgetItem(page.title)
            item.setSizeHint(QSize(0, self.list.fontMetrics().height() + 16))
            self.list.addItem(item)
        self.list.setFixedWidth(max(self.list.sizeHintForColumn(0) + 48, 150))
        self.list.currentRowChanged.connect(self._page_chosen)
        root = QWidget()
        row = QHBoxLayout(root)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        row.addWidget(self.list)
        line = QFrame()
        line.setFrameShape(QFrame.Shape.VLine)
        line.setFrameShadow(QFrame.Shadow.Sunken)
        row.addWidget(line)
        row.addWidget(self.stack, 1)
        self.setCentralWidget(root)

        self.status = label()
        self.account = label()
        self.statusBar().setStyleSheet("QStatusBar::item { border: none; }")  # Windows draws lines there
        self.statusBar().addWidget(self.status, 1)
        self.statusBar().addPermanentWidget(self.account)
        self.update_button = QPushButton()
        self.update_button.clicked.connect(self.open_update)
        self.update_button.hide()
        self.statusBar().addPermanentWidget(self.update_button)
        controller.updater.changed.connect(self._show_update)
        controller.updater.leaving.connect(QApplication.quit)
        self._draw_icons()
        self._make_menus()

        for name in ("inventory", "world", "missions", "log"):
            getattr(controller, name + "_changed").connect(partial(self._changed, name))
        controller.status_changed.connect(self._show_status)
        self.clock = QTimer(self)
        self.clock.setInterval(TICK)
        self.clock.timeout.connect(self._tick)
        self.stale.update(self.pages)
        self._restore()
        self._show_status()

    def _make_menus(self):
        menu = self.menuBar().addMenu("&File")
        menu.addAction("&Save a copy of the log", QKeySequence("Ctrl+S"), lambda: save_log(self.controller, self))
        menu.addAction("&Import missions from logs…", self._import)
        menu.addSeparator()
        menu.addAction("Se&ttings…", QKeySequence("Ctrl+,"), self.open_settings)
        menu.addSeparator()
        menu.addAction("&Quit", QKeySequence("Ctrl+Q"), QApplication.quit)
        menu = self.menuBar().addMenu("&View")
        for i, page in enumerate(self.pages.values()):
            keys = QKeySequence(f"Ctrl+{(i + 1) % 10}") if i < 10 else QKeySequence()
            menu.addAction(page.title, keys, partial(self.show_page, page.key))
        menu.addSeparator()
        menu.addAction("&Find", QKeySequence.StandardKey.Find, self._focus_search)
        menu = self.menuBar().addMenu("&Help")
        menu.addAction("&Check for updates…", self.open_update)
        menu.addSeparator()
        menu.addAction(f"&About {APP_NAME}", lambda: QMessageBox.about(
            self, f"About {APP_NAME}", ABOUT.format(name=APP_NAME, version=__version__)))

    def _draw_icons(self):
        for i, key in enumerate(self.pages):
            self.list.item(i).setIcon(look.icon(key))

    # Pages

    def show_page(self, key):
        self.list.setCurrentRow(list(self.pages).index(key))

    def _page_chosen(self, row):
        self.stack.setCurrentIndex(row)
        self._refresh()

    def _changed(self, what):
        self.stale.update(key for key, page in self.pages.items() if what in page.watches)
        self._show_status()
        self._refresh()

    def _refresh(self):
        """Pages are filled when they are looked at, not before."""
        page = self.stack.currentWidget() if self.isVisible() else None
        if page is not self.open_page:
            if self.open_page:
                self.open_page.closed()
            self.open_page = page
            if page:
                page.opened()
        if page and page.key in self.stale and (self.controller.catalog or not page.needs_items):
            self.stale.discard(page.key)
            page.update_page()

    def _tick(self):
        self._show_status()
        if self.open_page and (self.controller.catalog or not self.open_page.needs_items):
            self.open_page.tick()

    def _focus_search(self):
        search = self.stack.currentWidget().search
        if search:
            search.setFocus(Qt.FocusReason.ShortcutFocusReason)
            search.selectAll()

    # Status bar and menus

    def _show_status(self):
        text, problem = self.controller.status()
        self.status.setText(text)
        self.status.setToolTip(text)
        tint(self.status, "bad" if problem else "")
        raw = self.controller.snapshot
        self.account.setText("     ".join((f"MR {raw.get('mastery_rank', 0)}", f"{raw.get('platinum', 0):,} platinum",
                                           f"{raw.get('credits', 0):,} credits")) if raw else "")

    def _show_update(self):
        release = self.controller.updater.release
        self.update_button.setVisible(bool(release))
        self.update_button.setText(f"Update to {release.version}" if release else "")

    def open_update(self):
        UpdateDialog(self.controller.updater, self).exec()

    def open_settings(self):
        SettingsDialog(self.controller, self).exec()
        self._changed("inventory")

    def _import(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "Import missions from saved logs", "", LOGS)
        if paths:
            self.statusBar().showMessage("Reading logs…")
            self.controller.import_logs(paths, self._imported)

    def _imported(self, added, error):
        self.statusBar().showMessage("The logs could not be read." if error else
                                     f"{counted(added, 'new mission')} added.", MESSAGE)

    # Showing, hiding, remembering

    def _dividers(self):
        for key, page in self.pages.items():
            for i, splitter in enumerate(page.findChildren(QSplitter)):
                yield f"{key} {splitter.objectName() or i}", splitter

    def _restore(self):
        saved = self.controller.config["window"]
        self.resize(1160, 720)
        if "size" in saved:
            self.restoreGeometry(QByteArray.fromHex(str(saved["size"]).encode()))
        for name, splitter in self._dividers():
            if name in saved:
                splitter.restoreState(QByteArray.fromHex(str(saved[name]).encode()))
        page = saved.get("page")
        self.show_page(page if page in self.pages else next(iter(self.pages)))

    def remember(self):
        state = {"size": self.saveGeometry().toHex().data().decode(),
                 "page": self.stack.currentWidget().key}
        state.update((name, s.saveState().toHex().data().decode()) for name, s in self._dividers())
        self.controller.config["window"] = state

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.Type.PaletteChange and hasattr(self, "clock"):
            # The desktop switched between light and dark.
            self._draw_icons()
            self.stale.update(self.pages)
            QTimer.singleShot(0, self._refresh)

    def showEvent(self, event):
        super().showEvent(event)
        self.controller.set_visible(True)
        self.clock.start()
        self._refresh()
        self._tick()

    def hideEvent(self, event):
        super().hideEvent(event)
        self.controller.set_visible(False)
        self.clock.stop()
        self._refresh()
        self.remember()

    def closeEvent(self, event):
        super().closeEvent(event)
        if not self.hide_on_close or not self.controller.config["keep_in_tray"]:
            QApplication.quit()
