"""The damage calculator."""

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QAbstractItemView, QCheckBox, QDoubleSpinBox, QFormLayout, QFrame, QGridLayout, QHBoxLayout, QHeaderView, QSpinBox,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from ...core.damage import SCREEN_LIMIT, Setup, calculate
from ...core.enemies import ENEMIES
from ...data import arsenal
from .. import look
from ..widgets import Details, Picker, beside, choice, label, plain_table, scrolling
from .base import Page

SLOTS = 8
FIRST = "Braton Prime"
RIGHT = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter


def amount(value):
    return f"{value:,.0f}" if value >= 10 or value == round(value) else f"{value:.1f}"


def whole(low, high, value, suffix=""):
    box = QSpinBox()
    box.setRange(low, high)
    box.setValue(value)
    box.setSuffix(suffix)
    return box


class DamagePage(Page):
    key, title = "damage", "Damage"
    watches = ()
    needs_items = False

    def build(self):
        self.arsenal, self.loading, self.filling = None, False, False
        self.weapon_path = ""
        self.message = label("Loading weapons and mods…", muted=True)
        self.box.addWidget(self.message)

        form = QWidget()
        self.form = QFormLayout(form)
        self.form.setContentsMargins(0, 0, 12, 0)
        self.weapon = Picker("Type a weapon")
        self.search = self.weapon.lineEdit()
        self.attack = choice([])
        self.form.addRow("Weapon:", self.weapon)
        self.form.addRow("Attack:", self.attack)
        self.form.addRow(self._line())

        grid = QGridLayout()
        grid.setColumnStretch(0, 1)
        self.mods = []
        for i in range(SLOTS):
            mod, rank = Picker("Empty"), whole(0, 10, 0)
            rank.setPrefix("Rank ")
            rank.setEnabled(False)
            mod.currentIndexChanged.connect(lambda _, i=i: self._mod_chosen(i))
            rank.valueChanged.connect(self._update)
            grid.addWidget(mod, i, 0)
            grid.addWidget(rank, i, 1)
            self.mods.append((mod, rank))
        mods = label("Mods:")
        mods.setToolTip("In the order they are fitted, because that decides how elements combine")
        self.form.addRow(mods, grid)
        self.stacked = QCheckBox("Count temporary bonuses, at full stacks")
        self.stacked.setChecked(True)
        self.form.addRow("", self.stacked)
        self.combo = whole(1, 12, 1, "×")
        self.combo_label = label("Melee combo:")
        self.form.addRow(self.combo_label, self.combo)
        self.extra = whole(-100, 5000, 0, " %")
        self.extra.setToolTip("Added to the damage from mods, like Arcanes that give +% damage")
        self.form.addRow("Other damage bonus:", self.extra)
        self.times = QDoubleSpinBox()
        self.times.setRange(0, 1000)
        self.times.setValue(1)
        self.times.setPrefix("×")
        self.times.setToolTip("Multiplies everything, like Roar (×1.5 at 100% strength) or a Riven's faction bonus")
        self.form.addRow("Other multiplier:", self.times)
        self.form.addRow(self._line())

        self.enemy = Picker("Type an enemy")
        self.enemy.fill([(e.name, e.name) for e in ENEMIES], "Heavy Gunner")
        self.level = whole(1, 9999, 100)
        self.steel = QCheckBox("Steel Path")
        row = QHBoxLayout()
        row.addWidget(self.level)
        row.addWidget(self.steel)
        row.addStretch(1)
        self.statuses = whole(0, 15, 0)
        self.statuses.setToolTip("For mods like Condition Overload and Galvanized Aptitude")
        self.form.addRow("Enemy:", self.enemy)
        self.form.addRow("Level:", row)
        self.form.addRow("Status types on it:", self.statuses)

        result = QWidget()
        side = QVBoxLayout(result)
        side.setContentsMargins(0, 0, 0, 0)
        self.table = QTableWidget(0, 4)
        for i, text in enumerate(("One hit", "Chance", "Body", "Weak point")):
            head = QTableWidgetItem(text)
            head.setTextAlignment(RIGHT if i else Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            self.table.setHorizontalHeaderItem(i, head)
        plain_table(self.table)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        side.addWidget(self.table)
        self.details = Details("")
        side.addWidget(self.details, 1)
        left = scrolling(form)
        left.setMinimumWidth(form.minimumSizeHint().width() + left.verticalScrollBar().sizeHint().width())
        self.body = beside(left, result, (1, 1))
        self.box.addWidget(self.body, 1)
        self.body.hide()

        self.weapon.currentIndexChanged.connect(self._weapon_chosen)
        for box in (self.attack, self.enemy):
            box.currentIndexChanged.connect(self._update)
        for box in (self.combo, self.extra, self.times, self.level, self.statuses):
            box.valueChanged.connect(self._update)
        for box in (self.stacked, self.steel):
            box.toggled.connect(self._update)

    @staticmethod
    def _line():
        line = QFrame()
        line.setFrameShape(QFrame.Shape.HLine)
        line.setFrameShadow(QFrame.Shadow.Sunken)
        return line

    # Loading and remembering

    def opened(self):
        if self.arsenal or self.loading:
            return
        self.loading = True
        self.message.setText("Loading weapons and mods…")
        self.controller.jobs.run(arsenal.load, self._loaded)

    def _loaded(self, result, error):
        self.loading = False
        if error:
            self.message.setText("The weapon data could not be downloaded. Open this page again to retry.")
            return
        self.arsenal = result
        weapons = result.weapons
        paths = sorted(weapons, key=lambda p: weapons[p]["n"])
        last = self.controller.config["builds"].get("last")
        if last not in weapons:
            last = next((p for p in paths if weapons[p]["n"] == FIRST), paths[0])
        self.weapon.fill([(weapons[p]["n"], p) for p in paths], last)
        self.message.hide()
        self.body.show()
        self._weapon_chosen()

    def closed(self):
        self._remember()

    def _remember(self):
        if not self.weapon_path:
            return
        builds = dict(self.controller.config["builds"])
        builds["last"] = self.weapon_path
        builds[self.weapon_path] = {
            "attack": self.attack.currentIndex(), "mods": [[m.currentData(), r.value()] for m, r in self.mods],
            "combo": self.combo.value(), "extra": self.extra.value(), "times": self.times.value()}
        self.controller.config["builds"] = builds

    def _weapon_chosen(self):
        path = self.weapon.currentData()
        if not path or path == self.weapon_path:
            return
        self._remember()
        self.weapon_path, self.filling = path, True
        weapon = self.arsenal.weapons[path]
        build = self.controller.config["builds"].get(path, {})
        self.attack.clear()
        for name, *_ in weapon["at"]:
            self.attack.addItem(name)
        self.attack.setCurrentIndex(min(build.get("attack", 0), len(weapon["at"]) - 1))
        fits = self.arsenal.mods_for(weapon)
        options = [(self.arsenal.mods[p]["n"], p) for p in fits]
        stored = build.get("mods", [])
        for i, (mod, rank) in enumerate(self.mods):
            chosen, at = stored[i] if i < len(stored) else (None, 0)
            mod.fill(options, chosen)
            self._limit_rank(i, at)
        self.combo.setValue(build.get("combo", 1))
        self.extra.setValue(build.get("extra", 0))
        self.times.setValue(build.get("times", 1))
        melee = weapon["slot"] == "Melee"
        self.combo.setVisible(melee)
        self.combo_label.setVisible(melee)
        self.filling = False
        self._update()

    def _limit_rank(self, i, value=None):
        mod, rank = self.mods[i]
        path = mod.currentData()
        top = self.arsenal.mods[path]["top"] if path else 0
        rank.setEnabled(bool(path))
        rank.setRange(0, top)
        rank.setValue(top if value is None else value)

    def _mod_chosen(self, i):
        if self.arsenal:
            self._limit_rank(i)
            self._update()

    # The result

    def _setup(self, weapon):
        name, damage, projectiles, area = weapon["at"][max(0, self.attack.currentIndex())]
        effects = []
        for mod, rank in self.mods:
            if path := mod.currentData():
                card = self.arsenal.mods[path]
                share = (rank.value() + 1) / (card["top"] + 1)
                effects += [[stat, value * share, sometimes] for stat, value, sometimes in card["fx"]]
        return Setup(damage, weapon["cc"], weapon["cd"], projectiles, area, effects, self.stacked.isChecked(),
                     self.statuses.value(), self.combo.value(), name.startswith("Heavy"), self.extra.value() / 100,
                     self.times.value())

    def _update(self):
        if self.filling or not self.weapon_path:
            return
        weapon = self.arsenal.weapons[self.weapon_path]
        enemy = next(e for e in ENEMIES if e.name == self.enemy.currentData())
        result = calculate(self._setup(weapon), enemy, self.level.value(), self.steel.isChecked())

        self.table.setRowCount(len(result.hits))
        for i, hit in enumerate(result.hits):
            cells = (hit.name, f"{hit.chance * 100:.0f}%", amount(hit.body),
                     amount(hit.weak_point) if hit.weak_point else "–")
            for k, text in enumerate(cells):
                item = QTableWidgetItem(text)
                if k:
                    item.setTextAlignment(RIGHT)
                if k > 1 and (hit.body, hit.weak_point)[k - 2] > SCREEN_LIMIT:
                    item.setForeground(look.color("note"))
                self.table.setItem(i, k, item)
        rows = self.table.verticalHeader().defaultSectionSize() * max(2, len(result.hits))
        self.table.setFixedHeight(rows + self.table.horizontalHeader().sizeHint().height() + 4)

        d = self.details
        d.clear()
        if result.off_screen:
            d.line("The highlighted hits show up as a negative number in the game.", color="note",
                   note=f"It cannot display more than {SCREEN_LIMIT:,}. The enemy still takes the full damage.")
        d.section("One shot" if weapon["slot"] != "Melee" else "One swing")
        if result.projectiles != 1:
            d.line("Projectiles, on average", f"{result.projectiles:.2f}".rstrip("0").rstrip("."))
        d.line("Average damage to the body", amount(result.average))
        d.line("Critical chance", f"{result.crit_chance * 100:.1f}%")
        d.line("Critical damage", f"×{result.crit_damage:.2f}")
        d.section(f"{enemy.name}, level {self.level.value()}")
        d.line("Health", amount(result.health))
        if result.shields:
            d.line("Shields", amount(result.shields), note="Not counted in the damage above.")
        if result.armor:
            d.line("Armor", f"{result.armor:,.0f}", note=f"Lets {result.lets_through * 100:.0f}% of the damage through.")
        d.line("Shots to the body to empty its health", f"{result.shots_to_kill:,}" if result.shots_to_kill else "–")
        d.section("Damage before armor")
        for kind, value in sorted(result.types.items(), key=lambda t: -t[1]):
            d.line(kind, amount(value))
        ignored = [f"{mod.currentText()}: {line}" for mod, _ in self.mods if mod.currentData()
                   for line in self.arsenal.mods[mod.currentData()]["no"]]
        if ignored:
            d.section("Not counted")
            for line in ignored:
                d.line(line)
        d.box.addSpacing(10)
        d.finish("Calculated, because the game does not log the damage you deal. Status effects over time, "
                 "warframe abilities and set bonuses are not included.")
