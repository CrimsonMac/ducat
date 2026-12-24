"""The settings window."""

from PyQt6.QtWidgets import QCheckBox, QDialog, QFileDialog, QFrame, QHBoxLayout, QLineEdit, QPushButton, QSpinBox, QVBoxLayout

from .. import __version__, autostart
from ..game.locate import find_log
from .widgets import label, set_state


class SettingsDialog(QDialog):
    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self.controller = controller
        config = controller.config
        self.setWindowTitle("Ducat settings")
        box = QVBoxLayout(self)
        box.setContentsMargins(24, 20, 24, 20)
        box.setSpacing(14)

        card = self._card(box, "Inventory")
        self._check(card, "Read my inventory from the running game", bool(config["read_inventory"]),
                    controller.allow_reading,
                    "Reads only, right after the game has downloaded it. Your login is never touched and nothing "
                    "leaves this computer. Digital Extremes has not approved this; use it at your own risk.")
        row = QHBoxLayout()
        row.addWidget(label("Extra copies of each prime part to keep"), 1)
        keep = QSpinBox()
        keep.setRange(0, 20)
        keep.setValue(config["keep_sets"])
        keep.valueChanged.connect(controller.set_keep)
        row.addWidget(keep)
        card.addLayout(row)

        card = self._card(box, "Game log")
        row = QHBoxLayout()
        self.path = QLineEdit(config["log_path"])
        self.path.setPlaceholderText("Found automatically")
        self.path.editingFinished.connect(self._set_path)
        browse = QPushButton("Browse…")
        browse.setAutoDefault(False)
        browse.clicked.connect(self._browse)
        row.addWidget(self.path, 1)
        row.addWidget(browse)
        card.addLayout(row)
        self.found = label("", "small", wrap=True)
        card.addWidget(self.found)
        self._show_log()

        card = self._card(box, "Behaviour")
        self._check(card, "Keep recording missions when the window is closed", config["keep_in_tray"],
                    lambda on: config.__setitem__("keep_in_tray", on), "Ducat stays in the system tray.")
        self._check(card, "Start when I log in", autostart.enabled(), autostart.set_enabled)

        row = QHBoxLayout()
        row.addWidget(label(f"Ducat {__version__}", "small"), 1)
        refresh = QPushButton("Update item data now")
        refresh.setAutoDefault(False)
        refresh.clicked.connect(lambda: (controller.refresh_data(True), refresh.setText("Updating…"),
                                         refresh.setEnabled(False)))
        close = QPushButton("Done")
        close.setObjectName("primary")
        close.setDefault(True)
        close.clicked.connect(self.accept)
        row.addWidget(refresh)
        row.addWidget(close)
        box.addLayout(row)
        # Wrapped text needs its height worked out for the width it really gets.
        self.setFixedSize(600, box.totalHeightForWidth(600))

    @staticmethod
    def _card(box, title):
        frame = QFrame()
        frame.setObjectName("card")
        inner = QVBoxLayout(frame)
        inner.setContentsMargins(18, 14, 18, 14)
        inner.setSpacing(8)
        inner.addWidget(label(title, "heading"))
        box.addWidget(frame)
        return inner

    @staticmethod
    def _check(card, text, value, change, note=""):
        check = QCheckBox(text)
        check.setChecked(value)
        check.toggled.connect(change)
        card.addWidget(check)
        if note:
            card.addWidget(label(note, "small", wrap=True))

    def _browse(self):
        path, _ = QFileDialog.getOpenFileName(self, "Choose EE.log", self.path.text(), "Warframe log (EE.log)")
        if path:
            self.path.setText(path)
            self._set_path()

    def _set_path(self):
        text = self.path.text().strip()
        if text != self.controller.config["log_path"]:
            self.controller.config["log_path"] = text
            self.controller.open_log()
        self._show_log()

    def _show_log(self):
        found = find_log(self.controller.config["log_path"])
        self.found.setText(f"Using {found}" if found else "No EE.log found. Start Warframe once, or choose the file.")
        set_state(self.found, "" if found else "bad")
