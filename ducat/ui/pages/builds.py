"""The builds on Warframes, companions and weapons, and what a Warframe's build adds up to."""

import time
from dataclasses import dataclass, field

from PyQt6.QtWidgets import QHBoxLayout

from ...core import frames as sums
from ...core.frames import number
from ...data import frames
from ...text import counted, listed
from ..widgets import Column, Details, SearchBox, Table, beside, choice, label
from .base import Page

FRAME = "Warframe"
KINDS = {"Suits": FRAME, "Sentinels": "Companion", "KubrowPets": "Companion", "MoaPets": "Companion",
         "SentinelWeapons": "Companion weapon", "SpecialItems": "Exalted weapon", "SpaceSuits": "Archwing",
         "SpaceGuns": "Archwing weapon", "SpaceMelee": "Archwing weapon", "MechSuits": "Necramech", "OperatorAmps": "Amp"}
SHOWN = (("Warframes", FRAME), ("Companions", "Companion"), ("Companion weapons", "Companion weapon"),
         ("Exalted weapons", "Exalted weapon"), ("Primary weapons", "Primary"), ("Secondary weapons", "Secondary"),
         ("Melee weapons", "Melee"), ("Archwings", "Archwing"), ("Archwing weapons", "Archwing weapon"),
         ("Necramechs", "Necramech"), ("Amps", "Amp"), ("Everything", ""))
NAMING = (" Hound", " Moa", " Prism")  # the part a modular item is known by
MAX_RANK = 30
STRONGER = "Enhance mods in this set."  # needs at least two
WAIT = ("Ducat reads these builds the next time Warframe downloads your inventory. Log in, or go to a relay and back.")
POOLS = (("Health", "health"), ("Shields", "shield"), ("Armor", "armor"), ("Energy", "energy"))
EXTRA = (("Ability strength, 4th ability", "strength 4"), ("Casting speed", "casting"), ("Parkour velocity", "parkour"),
         ("Shield recharge", "recharge"), ("Shield recharge delay", "delay"), ("Energy on spawn", "start"))
REGEN = (("Health a second", "health regen"), ("Energy a second", "energy regen"))


@dataclass
class Build:
    key: tuple
    path: str
    name: str
    kind: str
    label: str
    mods: list
    words: str
    more: dict = field(default_factory=dict)  # shards, Helminth and so on, as read from the inventory
    totals: dict = field(default_factory=dict)
    sometimes: list = field(default_factory=list)

    def stat(self, name):
        return self.totals[name].value if self.totals else -1


def share(value):
    return f"{number(value * 100)}%"


class BuildsPage(Page):
    key, title = "builds", "Builds"
    needs_inventory = True

    def build(self):
        self.data, self.loading = None, False
        bar = QHBoxLayout()
        self.search = SearchBox("Search builds and the mods in them")
        self.kind = choice(SHOWN)
        self.count = label(muted=True)
        bar.addWidget(self.search, 1)
        bar.addWidget(self.kind)
        bar.addWidget(self.count)
        self.box.addLayout(bar)
        self.message = label(muted=True, wrap=True)
        self.message.hide()
        self.box.addWidget(self.message)
        ability = [Column(title, lambda r, stat=stat: r.stat(stat), lambda r, stat=stat: self._share(r, stat), width=80,
                          number=True, tip=f"Ability {stat}, without what depends on the mission")
                   for title, stat in (("Strength", "strength"), ("Duration", "duration"), ("Range", "range"),
                                       ("Efficiency", "efficiency"))]
        self.table = Table([Column("Item", lambda r: (r.name.casefold(), r.label), lambda r: r.name),
                            Column("Build", lambda r: r.label, width=90), Column("Type", lambda r: r.kind, width=140),
                            *ability], lambda r: r.words, key=lambda r: r.key, descending=False)
        self.details = Details("Select a build to see its mods and what they add up to.")
        self.body = beside(self.table, self.details, (4, 3))
        self.box.addWidget(self.body, 1)
        self.table.picked.connect(self._show)
        self.search.textChanged.connect(lambda text: (self.table.search(text), self._count()))
        self.kind.currentIndexChanged.connect(self._filter)
        self._filter()

    @staticmethod
    def _share(row, stat):
        return share(row.stat(stat)) if row.totals else "–"

    def opened(self):
        if self.data or self.loading:
            return
        self.loading = True
        self._say("Loading mods and Warframes…")
        self.controller.jobs.run(frames.load, self._loaded)

    def _loaded(self, result, error):
        self.loading = False
        if error:
            self._say("The mod data could not be downloaded. Open this page again to retry.")
            return
        self.data = result
        self.update_page()

    def _say(self, text):
        self.message.setText(text)
        self.message.setVisible(bool(text))

    def refresh(self):
        if not self.data:
            return
        snapshot = self.controller.snapshot
        self._say("" if "outfits" in snapshot else WAIT)
        rows = [self._row(i, build) for i, build in enumerate(snapshot.get("outfits") or ())]
        for i, (path, name, mods) in enumerate(snapshot.get("builds") or ()):
            kind = self.controller.catalog.items.get(path, {}).get("k", "Primary")
            rows.append(self._row(i, {"in": kind, "item": path, "name": name, "mods": mods}))
        self.table.set_rows(rows)
        self._filter()

    def _filter(self):
        kind = self.kind.currentData()
        for column in (3, 4, 5, 6):
            self.table.setColumnHidden(column, kind != FRAME)
        self.table.setColumnHidden(2, bool(kind))
        self.table.show_only(lambda r: r.kind == kind if kind else True)
        self._count()

    def _count(self):
        self.count.setText(counted(self.table.shown(), "build"))

    # One build

    def _row(self, i, build):
        path, data = build["item"], self.data
        kind = KINDS.get(build["in"], build["in"])
        if "PetWeapon" in path:
            kind = "Companion weapon"
        frame = data.frames.get(path) if kind == FRAME else None
        name = frame["n"] if frame else self._item_name(path, build.get("parts") or ())
        title = f"Build {build['name']}" if len(build["name"]) == 1 else build["name"]
        mods = [self._mod_name(mod) for mod, *_ in build["mods"]]
        row = Build((build["in"], path, build["name"], i), path, name, kind, title, build["mods"],
                    " ".join([name, kind, title, *mods, self._ability(build)]), build)
        if frame:
            cards = [sums.Card(card["n"], data.lines(mod, rank), card.get("set", ""), "for" in card)
                     for mod, rank, *_ in build["mods"] if (card := data.cards.get(mod))]
            row.totals, row.sometimes = sums.calculate(data.at_30(path), frame["sprint"], cards,
                                                       [sums.shard(s) for s in build.get("shards") or ()])
        return row

    def _item_name(self, path, parts):
        names = [self.controller.catalog.name(part) for part in parts]
        return next((name for name in names if name.endswith(NAMING)), self.controller.catalog.name(path))

    def _mod_name(self, path):
        card = self.data.cards.get(path)
        return card["n"] if card else self.controller.catalog.name(path)

    def _ability(self, build):
        path = (build.get("ability") or [""])[0]
        return (self.data.abilities.get(path) or [self.controller.catalog.name(path)])[0] if path else ""

    def _show(self, row):
        if row is None:
            self.details.empty()
            return
        about = [f"{row.kind}, {row.label[0].lower() + row.label[1:]}" if row.label.startswith("Build ") else
                 f"{row.kind}, “{row.label}”"]
        if row.more.get("forma"):
            about.append(f"{row.more['forma']} Forma")
        self.details.start(row.name, ". ".join(about) + ".")
        if row.totals:
            self._show_stats(row)
            self._show_abilities(row)
        elif row.kind == FRAME:
            self.details.finish("Ducat has no data about this Warframe yet, so it shows only the mods.", stretch=False)
        self._show_shards(row)
        self._show_mods(row)
        self._show_sets(row)
        self.details.finish()

    def _show_stats(self, row):
        line, totals = self.details.line, row.totals
        rank = int((row.more.get("xp", 0) / 1000) ** 0.5)
        self.details.section("Stats" if rank >= MAX_RANK else f"Stats at rank {MAX_RANK}")

        def show(name, stat, text):
            line(name, text, note=", ".join(totals[stat].sources()))

        for name, stat in POOLS:
            show(name, stat, f"{totals[stat].value:,.0f}")
        line("Effective health", f"{sums.effective_health(totals):,.0f}",
             note="With armor on your health, and shields that halve damage")
        for stat, name in sums.ABILITY.items():
            value = totals[stat].value
            capped = stat == "efficiency" and value > sums.EFFICIENCY_CAP
            show(name.capitalize(), stat, share(value) + (f", {share(sums.EFFICIENCY_CAP)} counts" if capped else ""))
        show("Sprint speed", "sprint", number(totals["sprint"].value, 2))
        for name, stat in EXTRA:
            if totals[stat].value:
                value = totals[stat].value * 100
                show(name, stat, f"{number(value) if stat == 'strength 4' else sums.signed(value)}%")
        for name, stat in REGEN:
            if totals[stat].value:
                show(name, stat, sums.signed(totals[stat].value))
        if row.sometimes:
            self.details.finish(f"Not counted, because it depends on the mission: {listed(row.sometimes)}.", stretch=False)
        if row.more.get("until", 0) > time.time():
            self.details.finish("Not counted: the Helminth Invigoration that is active on this Warframe.", stretch=False)

    def _show_abilities(self, row):
        data, energy = self.data, row.totals["energy"].value
        paths = list(data.frames[row.path]["abilities"])
        other, slot = row.more.get("ability") or ("", -1)
        self.details.section("Abilities")
        for i, path in enumerate(paths):
            note = ""
            if i == slot:
                note, path = f"From the Helminth, in place of {data.abilities[path][0]}", other
            name, cost = data.abilities.get(path) or (self.controller.catalog.name(path), None)
            right = f"{number(sums.cost(cost, row.stat('efficiency')))} energy" if cost and energy else ""
            self.details.line(name, right, note=note)

    def _show_shards(self, row):
        shards = [sums.shard(path) for path in row.more.get("shards") or ()]
        if shards:
            self.details.section("Archon Shards")
            texts = [(shard.name, shard.text) for shard in shards]
            for name, text in dict.fromkeys(texts):
                times = texts.count((name, text))
                self.details.line(f"{times} × {name}" if times > 1 else name, note=text + (" each" if times > 1 else ""))

    def _show_mods(self, row):
        groups = {"Aura": [], "Stance": [], "Mods": [], "Arcanes": []}
        for path, rank, *_ in row.mods:
            card = self.data.cards.get(path) or {}
            group = {"AURA": "Aura", "STANCE": "Stance", "ARCANE": "Arcanes"}.get(card.get("k"), "Mods")
            groups[group].append((path, rank, card))
        for title, mods in groups.items():
            if mods:
                self.details.section(title)
            for path, rank, card in mods:
                below = rank < card.get("top", 0)
                self.details.line(self._mod_name(path), f"rank {rank} of {card['top']}" if below else "",
                                  note="\n".join(line.replace("\n", " ") for line in self.data.lines(path, rank)))

    def _show_sets(self, row):
        sets, lines = {}, []
        for path, *_ in row.mods:
            card = self.data.cards.get(path) or {}
            if "set" in card:
                sets.setdefault(card["set"], []).append(card["n"].split()[0].removesuffix("'s"))
        for path, names in sets.items():
            size, texts = self.data.sets.get(path, (0, ()))
            text = texts[min(len(names), len(texts)) - 1] if texts else ""
            if text and (len(names) > 1 or text != STRONGER):
                lines.append((names[0], f"{len(names)} of {size}", text))
        if lines:
            self.details.section("Mod sets")
            for name, count, text in lines:
                self.details.line(name, count, note=text)
            self.details.finish("Only the pieces in this build. Most sets also count the ones on your other gear.",
                                stretch=False)
