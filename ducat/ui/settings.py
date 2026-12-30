"""The settings window. Changes apply at once."""

from functools import partial

from PyQt6.QtCore import QUrl
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import (
    QCheckBox, QDialog, QDialogButtonBox, QFileDialog, QGroupBox, QHBoxLayout, QLineEdit, QPushButton, QSpinBox,
    QVBoxLayout)

from .. import system
from ..game.watch import find_log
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
        self._check(group, "Read kills and damage of the squad from the score screen", config["read_scores"],
                    controller.set_read_scores,
                    "After a mission, in the same way, and only while the box above is ticked. It is kept with the mission "
                    "on this computer.")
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
        row = QHBoxLayout()
        self._check(row, "Keep the logs of earlier sessions, up to", config["keep_logs"], controller.set_keep_logs)
        size = QSpinBox()
        size.setRange(50, 20_000)
        size.setSingleStep(50)
        size.setSuffix(" MB")
        size.setValue(config["keep_logs_mb"])
        size.valueChanged.connect(controller.set_keep_logs_size)
        row.addWidget(size)
        row.addStretch(1)
        show = QPushButton("Open folder")
        show.setAutoDefault(False)
        show.clicked.connect(self._show_kept)
        row.addWidget(show)
        group.addLayout(row)
        self._check(group, "Save the log after every Arbitration", config["save_arbitrations"],
                    controller.set_save_arbitrations, "Kept apart from the others and never deleted.")

        group = self._group(box, "Notifications")
        self._check(group, "Foundry items are finished", config["notify_foundry"], partial(controller.set_notify, "foundry"))
        self._check(group, "Baro Ki'Teer has arrived", config["notify_baro"], partial(controller.set_notify, "baro"))
        self._check(group, "A fissure opens for a relic you own with a part for one of your goals",
                    config["notify_fissures"], partial(controller.set_notify, "fissures"),
                    "They need the system tray. With Baro or fissures on, Ducat also fetches live missions while its "
                    "window is closed, every five minutes.")

        group = self._group(box, "General")
        self._check(group, "Keep running in the system tray when the window is closed", config["keep_in_tray"],
                    lambda on: config.__setitem__("keep_in_tray", on), "Missions are recorded while Ducat runs.")
        self._check(group, "Look for a new version once a day", config["check_updates"], controller.set_check_updates)
        self._check(group, "Start when I log in", system.autostart_enabled(), system.set_autostart)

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

    def _show_kept(self):
        folder = self.controller.keeper.folder
        folder.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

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
