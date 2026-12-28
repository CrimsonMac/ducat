"""The damage calculator."""

from dataclasses import dataclass

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QFrame, QGridLayout, QHBoxLayout, QHeaderView,
    QPushButton, QSpinBox, QTableWidget, QTableWidgetItem, QTabWidget, QToolButton, QTreeWidget, QTreeWidgetItem,
    QVBoxLayout, QWidget)

from ...core import explain, riven
from ...core.damage import SCREEN_LIMIT, Bonus, Setup, calculate, per_second, worn_down
from ...core.enemies import ENEMIES, armor_lets_through, at_level
from ...core.kill import simulate
from ...core.modes import modes_of, perk_bonuses, stances_for
from ...data import arsenal
from ...data.cards import SETS, set_bonuses
from ...data.catalog import spelled
from ...text import counted, percent
from .. import look
from ..riven import RivenDialog
from ..widgets import Details, Picker, beside, bold_font, choice, label, plain_table, scrolling
from .base import Page

SLOTS = 8
PERKS = 5  # evolutions of an Incarnon weapon
EXILUS, ARCANE = SLOTS, SLOTS + 1  # the rows below the mods
STANCES = "/MeleeTrees/"
RIVEN = "riven"  # stands for the path of a mod
FIRST = "Braton Prime"
PAUSE = 120  # ms without a change before the fights are played out
MOST_REMARKS = 3  # above the tabs; the rest are under Notes
RIGHT = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter


def amount(value):
    return f"{value:,.0f}" if value >= 10 or value == round(value) else f"{value:.1f}"


def seconds(kill, word="shot"):
    """How long a kill takes, in a few characters."""
    if kill is None:
        return "…"
    if kill.failed:
        return "out of charges" if kill.failed == "ammo" else "over 2 min"
    if not kill.timed or kill.seconds < 0.1:
        return counted(kill.shots, word)
    return f"{kill.seconds:.1f} s" if kill.seconds >= 0.95 else f"{kill.seconds:.2f} s"


def about(kill, word="shot"):
    """The rest of what is known about it, for a tooltip."""
    if kill is None or kill.failed:
        return ""
    lines = [f"{counted(kill.shots, word)} in a typical fight"]
    if not kill.timed:
        lines.append("How fast this attack is, is not known")
    if kill.timed and kill.slow > kill.quick:
        lines.append(f"Between {kill.quick:.1f} s and {kill.slow:.1f} s in 8 of 10 fights")
    lines += [f"{counted(n, word)} {'is' if n == 1 else 'are'} enough in {percent(share)} of fights" for n, share in kill.few]
    return "\n".join(lines)


def plain_grid(titles):
    """A table to read, not to select from."""
    table = QTableWidget(0, len(titles))
    for i, text in enumerate(titles):
        head = QTableWidgetItem(text)
        head.setTextAlignment(RIGHT if i else Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        table.setHorizontalHeaderItem(i, head)
    plain_table(table)
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
    table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    table.setFrameShape(QFrame.Shape.NoFrame)
    header = table.horizontalHeader()
    header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
    header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
    return table


def fill(table, rows, colors=None):
    """rows: lists of texts. colors: {(row, column): name}"""
    table.setRowCount(len(rows))
    for i, row in enumerate(rows):
        for k, text in enumerate(row):
            item = QTableWidgetItem(text)
            if k:
                item.setTextAlignment(RIGHT)
            if colors and (i, k) in colors:
                item.setForeground(look.color(colors[i, k]))
            table.setItem(i, k, item)


@dataclass
class Row:
    """One way to attack, with its numbers."""

    mode: object
    setup: Setup
    result: object
    body: object = None  # Kill, None until the fights are played out
    weak: object = None

    @property
    def word(self):
        return "shot" if self.mode.kind == "shot" else "hit"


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
        self.rows, self.attack, self.turn = [], 0, 0
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(PAUSE)
        self.timer.timeout.connect(self._fight)
        self.weapon_path = ""
        self.game_perks, self.usual_perks = [], []  # evolutions chosen in the game, and as shown for them
        self.message = label("Loading weapons and mods…", muted=True)
        self.box.addWidget(self.message)

        form = QWidget()
        self.form = QFormLayout(form)
        self.form.setContentsMargins(0, 0, 12, 0)
        self.weapon = Picker("Type a weapon")
        self.search = self.weapon.lineEdit()
        self.modded = QCheckBox("Only with mods")
        self.modded.setToolTip("List only the weapons you have mods on, as of your last inventory")
        self.modded.setChecked(self.controller.config["modded_weapons"])
        self.modded.toggled.connect(self._filter)
        row = QHBoxLayout()
        row.addWidget(self.weapon, 1)
        row.addWidget(self.modded)
        self.form.addRow("Weapon:", row)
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
        self.stance = choice([], "The combos that the times and damage are worked out for")
        self.stance_label = label("Stance:")
        self.form.addRow(self.stance_label, self.stance)
        self.perks, evolutions = [], QVBoxLayout()
        evolutions.setContentsMargins(0, 0, 0, 0)
        for i in range(PERKS):
            box = choice([])
            box.currentIndexChanged.connect(self._perk_chosen)
            evolutions.addWidget(box)
            self.perks.append(box)
        self.transformed = QCheckBox("In Incarnon form")
        self.transformed.setChecked(True)
        evolutions.addWidget(self.transformed)
        self.evolutions_label = label("Evolutions:")
        self.form.addRow(self.evolutions_label, evolutions)
        self.stacked = QCheckBox("Count temporary bonuses, at full stacks")
        self.stacked.setChecked(True)
        self.form.addRow("", self.stacked)
        self.combo = whole(1, 12, 1, "×")
        self.combo_label = label("Melee combo:")
        self.form.addRow(self.combo_label, self.combo)
        self.buffs = QToolButton()
        self.buffs.setText("Buffs from Warframes and others")
        self.buffs.setAutoRaise(True)
        self.buffs.setCheckable(True)
        self.buffs.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.buffs.setArrowType(Qt.ArrowType.RightArrow)
        self.buffs.toggled.connect(self._show_buffs)
        self.form.addRow(self.buffs)
        self.extra = whole(-100, 5000, 0, " %")
        self.extra.setToolTip("Added to the damage from mods, like Vex Armor")
        self.roar = whole(0, 1000, 0, " %")
        self.roar.setToolTip("Adds to mods against a faction and counts twice for status damage. Roar has 50% at 100% strength.")
        self.times = QDoubleSpinBox()
        self.times.setRange(0, 1000)
        self.times.setValue(1)
        self.times.setPrefix("×")
        self.times.setToolTip("Multiplies everything once, like Eclipse")
        self.buff_rows = [(label(text), box) for text, box in (
            ("Damage bonus:", self.extra), ("Roar:", self.roar), ("Multiplier:", self.times))]
        for text, box in self.buff_rows:
            self.form.addRow(text, box)
        self.form.addRow(self._line())

        self.enemy = Picker("Type an enemy")
        self.enemy.fill([(e.name, e.name) for e in ENEMIES], "Heavy Gunner")
        self.level = whole(1, 9999, 100)
        self.steel, self.eximus = QCheckBox("Steel Path"), QCheckBox("Eximus")
        row = QHBoxLayout()
        row.addWidget(self.level)
        row.addWidget(self.steel)
        row.addWidget(self.eximus)
        row.addStretch(1)
        self.statuses = whole(0, 15, 0)
        self.statuses.setToolTip("Status types that others put on it, for mods like Condition Overload. "
                                 "The ones this weapon causes count by themselves.")
        self.statuses_label = label("Other status types:")
        self.form.addRow("Enemy:", self.enemy)
        self.form.addRow("Level:", row)
        self.tough = label("", muted=True, wrap=True)
        self.form.addRow("", self.tough)
        self.form.addRow(self.statuses_label, self.statuses)

        result = QWidget()
        side = QVBoxLayout(result)
        side.setContentsMargins(0, 0, 0, 0)
        self.headline = label("", bold=True, bigger=1, wrap=True, select=True)
        self.headline.setContentsMargins(6, 0, 6, 0)
        side.addWidget(self.headline)
        self.table = plain_grid(("Attack", "TTK weak point", "TTK body", "DPS weak point", "DPS body"))
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        for i, tip in enumerate(("Time to kill, from the first shot. Point at a time for more.",
                                 "Damage a second to its health, once status effects have built up. Reloading is included.")):
            for column in (1 + 2 * i, 2 + 2 * i):
                self.table.horizontalHeaderItem(column).setToolTip(tip)
        self.table.currentCellChanged.connect(self._attack_chosen)
        side.addWidget(self.table)
        self.remarks = label("", wrap=True, select=True)
        self.remarks.setContentsMargins(6, 2, 6, 4)
        side.addWidget(self.remarks)

        self.steps = QTreeWidget()
        self.steps.setHeaderLabels(("What multiplies", "Weak point", "Body"))
        self.steps.headerItem().setTextAlignment(1, RIGHT)
        self.steps.headerItem().setTextAlignment(2, RIGHT)
        self.steps.setAlternatingRowColors(True)
        self.steps.setFrameShape(QFrame.Shape.NoFrame)
        self.steps.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.steps.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.steps.setExpandsOnDoubleClick(False)
        self.steps.setAnimated(False)
        self.steps.itemClicked.connect(lambda item: item.setExpanded(not item.isExpanded()))
        header = self.steps.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.worth = plain_grid(("Mod", "Weak point", "Body"))
        self.next = label("", muted=True, wrap=True)
        self.next.setContentsMargins(6, 4, 6, 4)
        mods_tab = QWidget()
        box = QVBoxLayout(mods_tab)
        box.setContentsMargins(0, 0, 0, 0)
        hint = label("How much damage goes when you take a mod out. More than 100% together, because they multiply each "
                     "other.", muted=True, wrap=True)
        hint.setContentsMargins(6, 4, 6, 0)
        box.addWidget(hint)
        box.addWidget(self.worth, 1)
        box.addWidget(self.next)
        self.hits = plain_grid(("One hit", "Weak point", "Chance", "Body", "Chance"))
        self.stats = Details("")
        self.effects, self.details = Details(""), Details("")
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        for widget, title in ((self.steps, "How it adds up"), (mods_tab, "Mods"), (self.hits, "Hits"),
                              (self.stats, "Stats"), (self.effects, "Status effects"), (self.details, "Notes")):
            self.tabs.addTab(widget, title)
        side.addWidget(self.tabs, 1)
        left = scrolling(form)
        left.setMinimumWidth(form.minimumSizeHint().width() + left.verticalScrollBar().sizeHint().width())
        self.body = beside(left, result, (4, 5))
        self.body.setObjectName("results")  # remembered under this name; the page was divided differently before 0.6
        self.box.addWidget(self.body, 1)
        self.body.hide()

        self.weapon.currentIndexChanged.connect(self._weapon_chosen)
        for box in (self.stance, self.enemy):
            box.currentIndexChanged.connect(self._update)
        for box in (self.combo, self.extra, self.roar, self.times, self.level, self.statuses):
            box.valueChanged.connect(self._update)
        for box in (self.stacked, self.steel, self.eximus, self.transformed):
            box.toggled.connect(self._update)
        self._show_buffs(False)

    def _show_buffs(self, on):
        self.buffs.setArrowType(Qt.ArrowType.DownArrow if on else Qt.ArrowType.RightArrow)
        for text, box in self.buff_rows:
            text.setVisible(on)
            box.setVisible(on)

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
            if self.weapon_path and self._perks_in_game(self.weapon_path) != self.game_perks:
                self.filling = True
                self._fill_perks({})
                self.filling = False
                self._update()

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
        builds, perks = dict(self.controller.config["builds"]), [box.currentIndex() for box in self.perks]
        builds["last"] = self.weapon_path
        builds[self.weapon_path] = {
            "attack": self.attack, "mods": self._chosen(), "stance": self.stance.currentData(),
            # Only evolutions picked by hand, and what the game had then. Everything else follows the game.
            "perks": perks if perks != self.usual_perks else [], "game_perks": self.game_perks,
            "form": self.transformed.isChecked(), "combo": self.combo.value(), "extra": self.extra.value(),
            "roar": self.roar.value(), "times": self.times.value()}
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
                self.stance.setCurrentIndex(max(0, self.stance.findData(path)))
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
        self.attack = build.get("attack", 0)
        melee = weapon["slot"] == "Melee"
        self.stance.clear()
        self.stance.addItem("None", "")
        for name, stance in sorted((name, p) for p, name in stances_for(weapon, self.arsenal.stances).items()):
            self.stance.addItem(name, stance)
        self._fill_perks(build)
        self.transformed.setChecked(build.get("form", True))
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
        if build.get("stance") is not None:
            self.stance.setCurrentIndex(max(0, self.stance.findData(build["stance"])))
        self.combo.setValue(build.get("combo", 1))
        self.extra.setValue(build.get("extra", 0))
        self.roar.setValue(build.get("roar", 0))
        self.times.setValue(build.get("times", 1))
        self.buffs.setChecked(bool(self.extra.value() or self.roar.value() or self.times.value() != 1))
        for box in (self.combo, self.combo_label, self.stance, self.stance_label):
            box.setVisible(melee)
        self.filling = False
        self._update()

    def _tiers(self):
        known = self.arsenal.armory.incarnon(self.arsenal.weapons[self.weapon_path]["n"])
        return known["tiers"] if known else []

    def _perks_in_game(self, path):
        """The evolutions chosen in the game, as numbers from 1."""
        digits, genesis = (self.controller.snapshot or {}).get("evolutions", {}).get(path, ("", False))
        if len(self._tiers()) == 4 and not genesis:  # an adapter can be taken off again
            return []
        return [int(digit) + 1 for digit in digits]

    def _fill_perks(self, build):
        """The evolutions from the game, or the ones picked by hand unless they were changed in the game since."""
        self.game_perks = self._perks_in_game(self.weapon_path)
        self._list_perks(self.game_perks)
        self.usual_perks = [box.currentIndex() for box in self.perks]
        if build.get("perks") and build.get("game_perks", []) == self.game_perks:
            self._list_perks(build["perks"])

    def _list_perks(self, chosen):
        tiers, melee = self._tiers(), self.arsenal.weapons[self.weapon_path]["slot"] == "Melee"
        self.evolutions_label.setVisible(bool(tiers))
        self.transformed.setVisible(bool(tiers) and melee)
        for i, box in enumerate(self.perks):
            box.setVisible(0 < i < len(tiers))  # the first one is the form itself
            box.clear()
            if i < len(tiers):
                box.addItem(f"Evolution {i + 1}: not chosen")
                for perk in tiers[i]:
                    box.addItem(perk["n"])
                    box.setItemData(box.count() - 1, perk["text"], Qt.ItemDataRole.ToolTipRole)
                box.setCurrentIndex(1 if not i else min(chosen[i], len(tiers[i])) if i < len(chosen) else 0)
                box.setToolTip(tiers[i][box.currentIndex() - 1]["text"] if box.currentIndex() else "")

    def _perk_chosen(self):
        if not self.filling:
            for box, perks in zip(self.perks, self._tiers()):
                box.setToolTip(perks[box.currentIndex() - 1]["text"] if box.currentIndex() > 0 else "")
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

    def _bonuses(self, weapon):
        """Bonuses of the mods in slot order, sets included."""
        found, cards = [], []
        for (mod, rank), stats in zip(self.mods, self.rivens):
            path = mod.currentData()
            if path == RIVEN:
                found += [Bonus(*effect, "Riven") for effect in riven.effects(stats, weapon)]
            elif path and (card := self.arsenal.card(path)):
                effects = arsenal.effects_at(card, rank.value())
                cards.append({**card, "fx": effects})
                found += [Bonus(*effect, card["n"]) for effect in effects]
        return found + [Bonus(*effect) for effect in set_bonuses(cards)]

    def _setups(self, weapon):
        """[(Mode, Setup)] for every way to attack."""
        stance = self.stance.currentText() if self.stance.currentData() else ""
        tiers, chosen, mods = self._tiers(), [box.currentIndex() for box in self.perks], self._bonuses(weapon)
        found = []
        for mode in modes_of(weapon, self.arsenal.armory, stance):
            form = mode.incarnon or weapon["slot"] == "Melee" and self.transformed.isChecked()
            found.append((mode, Setup(
                mode.parts, mods + perk_bonuses(tiers, chosen, form, "charge" in mode.name), mode.timing, mode.kind, mode.stance,
                self.stacked.isChecked(), self.combo.value(), self.statuses.value(), self.roar.value() / 100,
                self.extra.value() / 100, self.times.value())))
        return found

    def _update(self):
        if self.filling or not self.weapon_path:
            return
        weapon = self.arsenal.weapons[self.weapon_path]
        self.foe = next(e for e in ENEMIES if e.name == self.enemy.currentData())
        self.toughness = at_level(self.foe, self.level.value(), self.steel.isChecked(), self.eximus.isChecked())
        self.rows = [Row(mode, setup, calculate(setup, self.foe, self.toughness)) for mode, setup in self._setups(weapon)]
        self.attack = min(max(0, self.attack), len(self.rows) - 1)
        needs = any(b.stat == "per_status" for row in self.rows for b in row.setup.bonuses)
        self.statuses.setVisible(needs)
        self.statuses_label.setVisible(needs)
        t = self.toughness
        parts = [f"{amount(value)} {name}" for value, name in (
            (t.overguard, "Overguard"), (t.shields, "shields"), (t.health, "health")) if value]
        if t.armor:
            parts.append(f"{t.armor:,.0f} armor, which lets {percent(armor_lets_through(t.armor))} of the damage through")
        self.tough.setText(", ".join(parts))
        self.turn += 1
        self._show_attacks()
        self._show_attack()
        self.timer.start()

    def _fight(self):
        """Play out the fights on another thread, unless something changes meanwhile."""
        turn, rows = self.turn, self.rows

        def work():
            found = []
            for row in rows:
                if turn != self.turn:
                    return None
                spot = simulate(row.setup, row.result, True) if row.result.weak_average else None
                found.append((simulate(row.setup, row.result), spot))
            return found

        def done(found, error):
            if found and turn == self.turn and not error:
                for row, (body, weak) in zip(rows, found):
                    row.body, row.weak = body, weak
                self._show_attacks()
                self._show_attack()

        self.controller.jobs.run(work, done)

    def _attack_chosen(self, row, *_):
        if row >= 0 and row != self.attack and not self.showing:
            self.attack = row
            self._show_attack()

    showing = False

    def _show_attacks(self):
        self.showing = True
        texts = []
        for row in self.rows:
            r, spot = row.result, bool(row.result.weak_average)
            texts.append((row.mode.name, seconds(row.weak, row.word) if spot else "–", seconds(row.body, row.word),
                          amount(per_second(r, True)) if r.fire.rate and spot else "–",
                          amount(per_second(r)) if r.fire.rate else "–"))
        fill(self.table, texts)
        for i, row in enumerate(self.rows):
            self.table.item(i, 1).setToolTip(about(row.weak, row.word))
            self.table.item(i, 2).setToolTip(about(row.body, row.word))
        self.table.setCurrentCell(self.attack, 0)
        height = self.table.verticalHeader().defaultSectionSize() * max(1, len(self.rows))
        self.table.setFixedHeight(height + self.table.horizontalHeader().sizeHint().height() + 4)
        self.showing = False

    def _show_attack(self):
        row = self.rows[self.attack]
        setup, result, spot = row.setup, row.result, bool(row.result.weak_average)
        body = explain.worth(setup, self.foe, self.toughness)
        weak = explain.worth(setup, self.foe, self.toughness, True) if spot else []
        self._show_headline(row)
        remarks = explain.remarks(setup, self.foe, result, weak or body)
        fight = row.weak if spot and row.weak else row.body
        if fight and fight.sources:
            source, share = next(iter(fight.sources.items()))
            burning = sum(x for kind, x in fight.sources.items() if kind not in ("Hits", "Explosion"))
            if burning > 0.25:
                remarks.insert(0, f"{percent(burning)} of the damage comes from status effects"
                                  + (f", most of it from {source}." if source not in ("Hits", "Explosion") else "."))
        self.remarks.setText("\n".join(remarks[:MOST_REMARKS]))
        self.remarks.setVisible(bool(remarks))
        self._show_steps(row)
        others = dict(body)
        order = weak or body
        fill(self.worth, [(source, f"{-share:+.0%}".replace("-0%", "0%").replace("+0%", "0%") if spot else "–",
                           f"{-others[source]:+.0%}".replace("-0%", "0%").replace("+0%", "0%")) for source, share in order])
        best = explain.next_best(setup, self.foe, self.toughness, spot)
        self.next.setText("Another +100% would add: " + ", ".join(f"{name} {share:.0%}" for name, share in best)
                          + ". A low number means you already have a lot of it." if best else "")
        self._show_hits(result)
        self._show_stats(row)
        self._show_effects(row)
        self._show_notes(row, remarks[MOST_REMARKS:])

    def _show_headline(self, row):
        who = f"a level {self.level.value()} {self.foe.name}{' Eximus' if self.eximus.isChecked() else ''}"
        body, weak = row.body, row.weak

        def told(kill):
            if kill.failed:
                return "not before the charges run out" if kill.failed == "ammo" else "not within 2 minutes"
            return f"in {seconds(kill)}" if kill.timed and kill.seconds >= 0.1 else f"with {seconds(kill, row.word)}"

        if body is None:
            self.headline.setText(f"Fighting {who}…")
        elif body.failed == "time" and (weak is None or weak.failed == "time"):
            self.headline.setText(f"Does not kill {who} within 2 minutes.")
        elif weak is None:
            self.headline.setText(f"Kills {who} {told(body)}.")
        else:
            self.headline.setText(f"Kills {who} {told(weak)} on weak points, {told(body)} on the body.")

    def _show_steps(self, row):
        opened = {self.steps.topLevelItem(i).text(0) for i in range(self.steps.topLevelItemCount())
                  if self.steps.topLevelItem(i).isExpanded()}
        self.steps.clear()
        weak = bool(row.result.weak_average)

        def add(parent, texts, strong=False, muted=False):
            item = QTreeWidgetItem(parent, texts)
            for column in (1, 2):
                item.setTextAlignment(column, RIGHT)
            for column in range(3):
                if strong:
                    item.setFont(column, bold_font(self.steps))
                if muted:
                    item.setForeground(column, look.color("muted"))
            return item

        factors = explain.factors(row.setup, self.foe, row.result)
        for i, factor in enumerate(factors):
            shown = (lambda x: amount(x)) if not i else (lambda x: f"×{x:,.2f}")
            item = add(self.steps, [factor.name, shown(factor.weak) if weak else "–", shown(factor.body)])
            if factor.note:
                add(item, [factor.note, "", ""]).setFirstColumnSpanned(True)
            for source, text in factor.lines:
                add(item, [f"{source}: {text}", "", ""], muted=True).setFirstColumnSpanned(True)
            item.setExpanded(factor.name in opened)
        whole = [amount(explain.output(row.setup, self.foe, self.toughness, w)) if w is False or weak else "–"
                 for w in (True, False)]
        add(self.steps, ["Damage a second" if row.result.fire.rate else "Damage of one attack", *whole], strong=True)

    def _show_hits(self, result):
        rows, colors = [], {}
        for i, hit in enumerate(result.hits):
            rows.append((hit.name, *((amount(hit.weak_point), percent(hit.weak_chance)) if hit.weak_chance else ("–", "–")),
                         *((amount(hit.body), percent(hit.chance)) if hit.chance else ("–", "–"))))
            colors.update({(i, k): "note" for k, value in ((1, hit.weak_point), (3, hit.body)) if value > SCREEN_LIMIT})
        fill(self.hits, rows, colors)

    def _show_stats(self, row):
        d, result, melee = self.stats, row.result, row.mode.kind != "shot"
        d.clear()
        d.section("One attack" if melee else "One shot")
        if result.weak_average:
            d.line("Average damage to a weak point", amount(result.weak_average))
        d.line("Average damage to the body", amount(result.average), note="Before any status effect is on the enemy.")
        for sheet in result.sheets:
            d.section(sheet.part.name or "Critical hits and status")
            count = sheet.count * sheet.merged
            if count != 1:
                d.line("Projectiles, on average", f"{count:.2f}".rstrip("0").rstrip("."),
                       note="They hit as one beam." if sheet.part.beam else "")
            d.line("Critical chance", f"{sheet.crit_chance * 100:.1f}%")
            if sheet.spot and abs(sheet.weak_crit - sheet.crit_chance) > 1e-6:
                d.line("Critical chance on weak points", f"{sheet.weak_crit * 100:.1f}%")
            d.line("Critical damage", f"×{sheet.crit_damage:.2f}")
            d.line("Status chance" + (", each projectile" if sheet.count != 1 else ""), f"{sheet.status * 100:.1f}%")
            kinds = sorted(sheet.types.items(), key=lambda t: -t[1])
            d.line("Damage types", ", ".join(f"{kind} {percent(value / sum(sheet.types.values()))}" for kind, value in kinds))
        fire = result.fire
        if fire.rate:
            d.section("Speed")
            d.line("Attacks a second" if melee else "Shots a second", f"{fire.rate:.2f}")
            if fire.charge:
                d.line("Wind-up" if melee else "Charge time", f"{fire.charge:.2f} s")
            if fire.shots:
                d.line("Shots with one charge" if fire.timing.once else "Shots in a magazine", f"{fire.shots:,.0f}")
            if fire.reload:
                d.line("Reload time", f"{fire.reload:.2f} s", note=f"{percent(1 - fire.share)} of the time goes to reloading.")
                d.line("Damage a second without reloading, body", amount(per_second(result, reloading=False)))
        d.finish()

    def _show_effects(self, row):
        d, result = self.effects, row.result
        d.clear()
        for kill, where in ((row.weak, "weak points"), (row.body, "the body")):
            if kill and kill.sources:
                d.section(f"Where the damage comes from, on {where}")
                d.line(", ".join(f"{source} {percent(share)}" for source, share in kill.sources.items() if share >= 0.005))
        weak = {e.kind: e for e in result.weak_effects} if result.weak_average else {}
        if result.effects:
            d.section("Damage over time")
        for e in result.effects:
            each = f"{e.per_shot:.2f} for each {row.word} on average, "
            each += f"{e.ticks} ticks of {amount(e.tick)}" if e.ticks > 1 else f"{amount(e.tick)} at once"
            d.line(e.kind, amount(e.total) + (f" ({amount(weak[e.kind].total)})" if e.kind in weak else ""), note=each)
        if weak:
            d.finish("In brackets: from hits on a weak point, whose bonus carries over.", stretch=False)
        if any(e.kind == "Heat" for e in result.effects):
            d.finish("Every new Heat effect renews the ones before, so Heat grows for as long as you keep adding it. "
                     "Kill times count that, the damage a second does not.", stretch=False)
        state = worn_down(result)
        built = []
        if state.viral > 1.01:
            built.append(("Viral", f"health takes ×{state.viral:.2f}"))
        if state.magnetic > 1.01:
            built.append(("Magnetic", f"shields and Overguard take ×{state.magnetic:.2f}"))
        if result.toughness.armor and state.through > result.through + 0.005:
            built.append(("Worn armor", f"lets {percent(state.through)} through, not {percent(result.through)}"))
        if state.crit_chance > 0.005:
            built.append(("Puncture", f"+{state.crit_chance * 100:.0f} points of critical chance"))
        if state.crit_damage > 0.005:
            built.append(("Cold", f"+{state.crit_damage:.2f} critical damage"))
        if built and result.fire.rate:
            d.section("Once they have built up")
            for kind, text in built:
                d.line(kind, text)
        d.finish("" if result.effects or built else "This attack causes no status effects that change its damage.")

    def _show_notes(self, row, remarks):
        d, result = self.details, row.result
        d.clear()
        if result.off_screen:
            d.line("The highlighted hits show up as a negative number in the game.", color="note",
                   note=f"It cannot display more than {SCREEN_LIMIT:,}. The enemy still takes the full damage.")
        for text in [*remarks, *row.mode.notes]:
            d.line(text)
        chosen = [(mod.currentText(), self.arsenal.card(mod.currentData())) for mod, _ in self.mods
                  if mod.currentData() not in (None, RIVEN)]
        perks = [perks[box.currentIndex() - 1] for perks, box in zip(self._tiers(), self.perks) if box.currentIndex() > 0]
        full = [(card["n"], card["when"]) for _, card in [*chosen, *((0, perk) for perk in perks)] if card and card.get("when")]
        if full and self.stacked.isChecked():
            d.section("Only count some of the time")
            for name, when in full:
                d.line(f"{name}: {when}")
        ignored = [f"{name}: {line}" for name, card in chosen for line in (card["no"] if card else ("not known to Ducat",))]
        ignored += [f"{perk['n']}: {perk['no']}" for perk in perks if perk.get("no")]
        if ignored:
            d.section("Not counted")
            for line in ignored:
                d.line(line)
        if self._tiers() and not any(box.currentIndex() > 0 for box in self.perks[1:]):
            d.line("Choose the evolutions of this weapon to have them counted. Ducat fills them in by itself after the "
                   "game's next inventory download.")
        idle = [name for name, card in chosen if card and not card["fx"] and not card["no"] and card.get("set") not in SETS]
        idle += [perk["n"] for perk in perks if not perk["fx"] and not perk.get("no")]
        if idle:
            d.section("No effect on damage")
            d.line(", ".join(idle))
        d.section("How this is worked out")
        d.finish("The game does not log the damage you deal, so Ducat calculates it. Kill times come from playing the fight "
                 "out many times with random crits and status effects. They start with the first shot and assume that every "
                 "shot hits. Damage reduction of bosses, and Warframe abilities you do not enter, are not included.")
