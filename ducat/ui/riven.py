"""Entering a Riven by hand."""

from PyQt6.QtWidgets import QDialog, QDialogButtonBox, QDoubleSpinBox, QGridLayout, QVBoxLayout

from ..core.riven import STATS
from .widgets import choice, label

ROWS = 4


class RivenDialog(QDialog):
    def __init__(self, stats, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Riven")
        box = QVBoxLayout(self)
        box.addWidget(label("Enter the numbers as they are on the card, with a minus for a drawback. "
                            "Leave out stats that do not change damage, like Zoom.", wrap=True))
        grid = QGridLayout()
        grid.setColumnStretch(0, 1)
        self.rows = []
        for i in range(ROWS):
            stat, value = choice([("None", ""), *STATS]), QDoubleSpinBox()
            value.setDecimals(2)
            stat.currentIndexChanged.connect(lambda _, i=i: self._unit(i))
            grid.addWidget(stat, i, 0)
            grid.addWidget(value, i, 1)
            self.rows.append((stat, value))
            if i < len(stats) and stat.findData(stats[i][0]) > 0:
                stat.setCurrentIndex(stat.findData(stats[i][0]))
                share = stats[i][1]
                value.setValue(1 + share if stats[i][0].startswith("vs ") else share * 100)
            self._unit(i)
        box.addLayout(grid)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        box.addWidget(buttons)
        self.setFixedSize(380, box.totalHeightForWidth(380))

    def _unit(self, i):
        """Damage to a faction is written as a multiplier on the card, everything else in percent."""
        stat, value = self.rows[i]
        faction = str(stat.currentData()).startswith("vs ")
        value.setEnabled(bool(stat.currentData()))
        value.setPrefix("×" if faction else "")
        value.setSuffix("" if faction else " %")
        value.setRange(0 if faction else -1000, 10 if faction else 2000)
        value.setSingleStep(0.01 if faction else 1)
        if faction and not value.value():
            value.setValue(1)

    def stats(self):
        found = []
        for stat, value in self.rows:
            name = stat.currentData()
            share = value.value() - 1 if str(name).startswith("vs ") else value.value() / 100
            if name and share:
                found.append([name, round(share, 4)])
        return found
