"""The settings window. Changes apply at once."""

from PyQt6.QtWidgets import (
    QCheckBox, QDialog, QDialogButtonBox, QFileDialog, QGroupBox, QHBoxLayout, QLineEdit, QPushButton, QSpinBox,
    QVBoxLayout)

from .. import autostart
from ..game.locate import find_log
from .files import LOGS
from .widgets import label, tint

WIDTH = 540


class SettingsDialog(QDialog):
    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self.controller = controller
        config = controller.config
        self.setWindowTitle("Settings")
        box = QVBoxLayout(self)

        group = self._group(box, "Inventory")
        self._check(group, "Read my inventory from the running game", bool(config["read_inventory"]),
                    controller.allow_reading,
                    "Only reads, right after the game has downloaded it. Your login is left alone and nothing is "
                    "sent anywhere. Digital Extremes has not approved this; you use it at your own risk.")
        row = QHBoxLayout()
        row.addWidget(label("Spare copies of each prime part to keep:"))
        keep = QSpinBox()
        keep.setRange(0, 20)
        keep.setValue(config["keep_sets"])
        keep.valueChanged.connect(controller.set_keep)
        row.addWidget(keep)
        row.addStretch(1)
        group.addLayout(row)

        group = self._group(box, "Game log")
        row = QHBoxLayout()
        self.path = QLineEdit(config["log_path"])
        self.path.setPlaceholderText("Found automatically")
        self.path.setClearButtonEnabled(True)
        self.path.editingFinished.connect(self._set_path)
        browse = QPushButton("Browse…")
        browse.setAutoDefault(False)
        browse.clicked.connect(self._browse)
        row.addWidget(self.path, 1)
        row.addWidget(browse)
        group.addLayout(row)
        self.found = label(wrap=True)
        group.addWidget(self.found)
        self._show_log()

        group = self._group(box, "General")
        self._check(group, "Keep running in the system tray when the window is closed", config["keep_in_tray"],
                    lambda on: config.__setitem__("keep_in_tray", on), "Missions are recorded while Ducat runs.")
        self._check(group, "Start when I log in", autostart.enabled(), autostart.set_enabled)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        refresh = buttons.addButton("Update item data", QDialogButtonBox.ButtonRole.ActionRole)
        refresh.setAutoDefault(False)
        refresh.clicked.connect(lambda: (controller.refresh_data(True), refresh.setEnabled(False)))
        buttons.rejected.connect(self.reject)
        box.addWidget(buttons)
        # Wrapped text needs its height worked out for the width it really gets.
        self.setFixedSize(WIDTH, box.totalHeightForWidth(WIDTH))

    @staticmethod
    def _group(box, title):
        group = QGroupBox(title)
        box.addWidget(group)
        return QVBoxLayout(group)

    @staticmethod
    def _check(group, text, value, change, note=""):
        check = QCheckBox(text)
        check.setChecked(value)
        check.toggled.connect(change)
        group.addWidget(check)
        if note:
            group.addWidget(label(note, muted=True, wrap=True))

    def _browse(self):
        path, _ = QFileDialog.getOpenFileName(self, "Choose EE.log", self.path.text(), LOGS)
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
        self.found.setText(f"Using {found}" if found else "No log found. Start Warframe once, or choose the file.")
        tint(self.found, "muted" if found else "bad")
