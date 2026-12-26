"""The damage calculator."""

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QFrame, QGridLayout, QHBoxLayout,
    QHeaderView, QPushButton, QSpinBox, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from ...core import riven
from ...core.damage import SCREEN_LIMIT, Setup, calculate
from ...core.enemies import ENEMIES
from ...data import arsenal
from ...data.catalog import spelled
from ...text import percent
from .. import look
from ..riven import RivenDialog
from ..widgets import Details, Picker, beside, choice, label, plain_table, scrolling
from .base import Page

SLOTS = 8
EXILUS, ARCANE = SLOTS, SLOTS + 1  # the rows below the mods
STANCES = "/MeleeTrees/"
STEADY = ("AUTO", "SEMI", "HELD", "BURST")  # fire at the rate given for the weapon
RIVEN = "riven"  # stands for the path of a mod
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
    watches = ("inventory",)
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
        self.modded = QCheckBox("Only with mods")
        self.modded.setToolTip("List only the weapons you have mods on, as of your last inventory")
        self.modded.setChecked(self.controller.config["modded_weapons"])
        self.modded.toggled.connect(self._filter)
        row = QHBoxLayout()
        row.addWidget(self.weapon, 1)
        row.addWidget(self.modded)
        self.form.addRow("Weapon:", row)
        self.form.addRow("Attack:", self.attack)
        self.equipped = choice([], "The mods on this weapon in the game, as of your last inventory")
        self.equipped.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.equipped.activated.connect(self._equip)
        self.equipped_label = label("Your builds:")
        self.form.addRow(self.equipped_label, self.equipped)
        self.form.addRow(self._line())

        grid, single = QGridLayout(), []
        grid.setColumnStretch(0, 1)
        self.mods, self.edits, self.rivens = [], [], [[] for _ in range(ARCANE + 1)]
        for i in range(ARCANE + 1):
            mod, rank = Picker("Empty"), whole(0, 10, 0)
            rank.setPrefix("Rank ")
            rank.setEnabled(False)
            mod.currentIndexChanged.connect(lambda _, i=i: self._mod_chosen(i))
            rank.valueChanged.connect(self._update)
            edit = QPushButton("Stats…")
            edit.clicked.connect(lambda _, i=i: self._edit_riven(i))
            if i < SLOTS:
                into, at = grid, i
            else:
                into, at = QGridLayout(), 0
                into.setColumnStretch(0, 1)
                single.append(into)
            into.addWidget(mod, at, 0)
            into.addWidget(rank, at, 1)
            into.addWidget(edit, at, 1)
            self.mods.append((mod, rank))
            self.edits.append(edit)
        for rows in (grid, *single):  # keep the ranks in one column
            rows.setColumnMinimumWidth(1, max(self.edits[0].sizeHint().width(), self.mods[0][1].sizeHint().width()))
        mods = label("Mods:")
        mods.setToolTip("In the order they are fitted, because that decides how elements combine")
        self.form.addRow(mods, grid)
        self.form.addRow("Exilus:", single[0])
        self.form.addRow("Arcane:", single[1])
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
        self.times.setToolTip("Multiplies everything, like Roar (×1.5 at 100% strength), and status damage twice")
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
        self.table = QTableWidget(0, 5)
        for i, text in enumerate(("One hit", "Body", "Chance", "Weak point", "Chance")):
            head = QTableWidgetItem(text)
            head.setTextAlignment(RIGHT if i else Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            self.table.setHorizontalHeaderItem(i, head)
        plain_table(self.table)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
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

    def refresh(self):
        if self.arsenal:
            self._list_weapons()
            self._list_equipped()

    def _builds(self):
        """[weapon, name, mods] for the weapons with mods on them."""
        return (self.controller.snapshot or {}).get("builds", ())

    def _list_weapons(self):
        weapons, modded = self.arsenal.weapons, {b[0] for b in self._builds()}
        self.modded.setVisible(bool(modded))
        only = bool(modded) and self.modded.isChecked()
        paths = sorted((p for p in weapons if not only or p in modded), key=lambda p: weapons[p]["n"])
        chosen = self.weapon_path if self.weapon_path in paths else None
        self.weapon.fill([(weapons[p]["n"], p) for p in paths], chosen)
        if self.weapon_path and not chosen and paths:
            self.weapon.setCurrentIndex(0)

    def _filter(self, on):
        self.controller.config["modded_weapons"] = on
        if self.arsenal:
            self._list_weapons()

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
        last = self.controller.config["builds"].get("last")
        if last not in weapons:
            last = next((p for p in weapons if weapons[p]["n"] == FIRST), next(iter(weapons)))
        self._list_weapons()
        found = self.weapon.findData(last)
        self.weapon.setCurrentIndex(max(0, found))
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
            "attack": self.attack.currentIndex(), "mods": self._chosen(),
            "combo": self.combo.value(), "extra": self.extra.value(), "times": self.times.value()}
        self.controller.config["builds"] = builds

    def _chosen(self):
        """The mods as they are remembered: [path, rank], and the stats of a Riven."""
        return [[mod.currentData(), rank.value(), *([stats] if mod.currentData() == RIVEN else [])]
                for (mod, rank), stats in zip(self.mods, self.rivens)]

    def _fit(self, stored):
        """Put remembered or equipped mods in the slots."""
        weapon, card = self.arsenal.weapons[self.weapon_path], self.arsenal.card
        fits = self.arsenal.mods_for(weapon)
        mods = [("Riven", RIVEN), *((card(p)["n"], p) for p in fits)]
        exilus = [(card(p)["n"], p) for p in fits if card(p).get("exilus")]
        arcanes = [(card(p)["n"], p) for p in self.arsenal.arcanes_for(weapon)]
        for i, (mod, _) in enumerate(self.mods):
            path, rank, *stats = stored[i] if i < len(stored) else (None, 0)
            self.rivens[i] = stats[0] if stats and stats[0] else []
            options = mods if i < SLOTS else exilus if i == EXILUS else arcanes
            if path and path not in [p for _, p in options]:
                options = [*options, (self._name(path), path)]  # equipped, so it fits, whatever the data says
            mod.fill(options, path)
            self._limit_rank(i, rank)

    def _list_equipped(self):
        builds = [b for b in self._builds() if b[0] == self.weapon_path]
        self.equipped.clear()
        self.equipped.addItem("Choose one to load it", None)
        for _, name, mods in builds:
            self.equipped.addItem(f"Configuration {name}" if len(name) == 1 else name, mods)
        self.equipped.setVisible(bool(builds))
        self.equipped_label.setVisible(bool(builds))

    def _equip(self):
        mods = self.equipped.currentData()
        if mods:
            self.filling = True
            self._fit(self._sorted(mods))
            self.filling = False
            self._update()

    def _name(self, path):
        card, catalog = self.arsenal.card(path), self.controller.catalog
        return card["n"] if card else catalog.name(path) if catalog else spelled(path)

    def _sorted(self, equipped):
        """Equipped mods in the order of the rows: mods, exilus, arcane."""
        weapon, mods, arcane = self.arsenal.weapons[self.weapon_path], [], None
        for path, rank, rolls in equipped:
            if rolls:
                values = self.arsenal.rivens.get(riven.family(weapon), {})
                mods.append([RIVEN, 0, riven.stats(rolls, rank, values, weapon["om"])])
            elif path in self.arsenal.arcanes or "/CosmeticEnhancers/" in path:
                arcane = [path, rank]
            elif STANCES in path:
                self.said.emit(f"{self._name(path)} is a stance. Its combo multipliers are not part of the calculation.")
            else:
                mods.append([path, rank])
        # The exilus slot comes last. The inventory does not say which it is, so go by the mod.
        card = self.arsenal.card(mods[-1][0]) if mods else None
        exilus = mods.pop() if len(mods) > SLOTS or card and card.get("exilus") else None
        empty = [None, 0]
        return [*mods[:SLOTS], *[empty] * (SLOTS - len(mods)), exilus or empty, arcane or empty]

    def _edit_riven(self, i):
        dialog = RivenDialog(self.rivens[i], self)
        if dialog.exec():
            self.rivens[i] = dialog.stats()
            self._update()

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
        self._list_equipped()
        stored = build.get("mods", [])
        chosen = {path for path, *_ in stored if path}
        for i in range(1, self.equipped.count()):
            mods = self._sorted(self.equipped.itemData(i))
            # Without a build of your own, or with one from before version 0.4.1, which left mods out.
            if not chosen or len(stored) <= SLOTS and chosen <= {path for path, *_ in mods}:
                self.equipped.setCurrentIndex(i)
                stored = mods
                break
        self._fit(stored)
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
        card = self.arsenal.card(path) if path and path != RIVEN else None
        top = card["top"] if card else 10 if path and path != RIVEN else 0
        rank.setVisible(path != RIVEN)
        self.edits[i].setVisible(path == RIVEN)
        rank.setEnabled(bool(path))
        rank.setRange(0, top)
        rank.setValue(top if value is None else value)

    def _mod_chosen(self, i):
        if self.arsenal:
            self._limit_rank(i)
            self._update()
            if self.mods[i][0].currentData() == RIVEN and not self.rivens[i]:
                QTimer.singleShot(0, lambda: self._edit_riven(i))

    # The result

    def _setup(self, weapon):
        name, damage, projectiles, area, status = weapon["at"][max(0, self.attack.currentIndex())]
        effects = []
        for (mod, rank), stats in zip(self.mods, self.rivens):
            path = mod.currentData()
            if path == RIVEN:
                effects += [[stat, share, False] for stat, share in stats]
            elif path and (card := self.arsenal.card(path)):
                share = (rank.value() + 1) / (card["top"] + 1)
                effects += [[stat, value * share, sometimes] for stat, value, sometimes in card["fx"]]
        first = not area and not name.startswith(("Mode", "Heavy", "Slide", "Slam"))
        # Bows and other charged shots depend on how long you draw.
        rate = weapon["rate"] if first and weapon["trigger"] != "CHARGE" else 0
        return Setup(damage, weapon["cc"], weapon["cd"], projectiles, status, area, effects, self.stacked.isChecked(),
                     self.statuses.value(), self.combo.value(), name.startswith("Heavy"),
                     first and weapon["trigger"] == "HELD", rate, self.extra.value() / 100,
                     self.times.value())

    def _update(self):
        if self.filling or not self.weapon_path:
            return
        weapon = self.arsenal.weapons[self.weapon_path]
        enemy = next(e for e in ENEMIES if e.name == self.enemy.currentData())
        result = calculate(self._setup(weapon), enemy, self.level.value(), self.steel.isChecked())

        self.table.setRowCount(len(result.hits))
        for i, hit in enumerate(result.hits):
            cells = (hit.name, amount(hit.body), percent(hit.chance) if hit.chance else "–",
                     amount(hit.weak_point) if hit.weak_point else "–", percent(hit.weak_chance) if hit.weak_chance else "–")
            for k, text in enumerate(cells):
                item = QTableWidgetItem(text)
                if k:
                    item.setTextAlignment(RIGHT)
                if k in (1, 3) and (hit.body if k == 1 else hit.weak_point) > SCREEN_LIMIT:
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
        if result.weak_average:
            d.line("Average damage to a weak point", amount(result.weak_average))
        d.line("Critical chance", f"{result.crit_chance * 100:.1f}%")
        if result.weak_crit > result.crit_chance:
            d.line("Critical chance on weak points", f"{result.weak_crit * 100:.1f}%")
        d.line("Critical damage", f"×{result.crit_damage:.2f}")
        d.line("Status chance" + (", each projectile" if result.projectiles != 1 else ""),
               f"{result.status_chance * 100:.1f}%")
        if result.rate:
            melee = weapon["slot"] == "Melee"
            d.line("Attack speed" if melee else "Fire rate", f"{result.rate:.2f}")
            if not melee and weapon["trigger"] in STEADY:
                d.line("Damage a second while firing", amount(result.per_second),
                       note="To the body, with status effects, without reloading.")
        if result.effects and result.status_chance:
            d.section("Status effects that deal damage")
            for e in result.effects:
                each = f"{amount(e.tick)} a tick for {e.ticks} ticks" if e.ticks > 1 else "Once"
                d.line(e.kind, amount(e.total), note=f"{each}, {e.per_shot:.2f} for each shot on average")
            d.line("Average for each shot", amount(result.from_status), note="Comes on top of the damage of the hits.")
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
        chosen = [(mod.currentText(), self.arsenal.card(mod.currentData())) for mod, _ in self.mods
                  if mod.currentData() not in (None, RIVEN)]
        ignored = [f"{name}: {line}" for name, card in chosen for line in (card["no"] if card else ("not known to Ducat",))]
        if ignored:
            d.section("Not counted")
            for line in ignored:
                d.line(line)
        idle = [name for name, card in chosen if card and not card["fx"] and not card["no"]]
        if idle:
            d.section("No effect on damage")
            d.line(", ".join(idle))
        d.box.addSpacing(10)
        d.finish("Calculated, because the game does not log the damage you deal. Status effects count "
                 "average crits and the body. Warframe abilities and set bonuses are not included.")
