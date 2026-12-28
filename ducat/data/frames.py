"""Warframes and the text of every mod and arcane, for the Builds page.

Both come from Warframe's own export, and what abilities cost from the same one as
the rest of the item data. How much a Warframe gains until rank 30 is in neither;
armory.json lists the ones that differ from the usual. Loaded only when the page
is opened.
"""

import json
import lzma
import re

from ..paths import CACHE_DIR, write_file
from . import armory
from .arsenal import part, published
from .catalog import DAY, EXPORT, tidy
from .fetch import Offline, cached

PARTS = ("ExportUpgrades", "ExportRelicArcane", "ExportWarframes")
FORMAT = 1
GAINS = (100, 100, 0, 50)  # health, shields, armor and energy from rank 0 to 30
STATS = ("health", "shield", "armor", "power")


def tidy_line(line):
    """A line of a card without its icons and colours. Line breaks stay: they set off what a bonus needs."""
    parts = (" ".join(p.split()) for p in re.sub(r"<\w+>", " ", line).replace("\r", "").split("\n"))
    return re.sub(r" ([.,%])", r"\1", "\n".join(p for p in parts if p and p != "+1 Arcane Revive"))


def read_levels(entry):
    """The lines of a card at every rank, or once if they stay the same."""
    levels = [level["stats"] for level in entry.get("levelStats") or ()] or [entry.get("description") or ()]
    levels = [[tidy_line(line) for line in ([lines] if isinstance(lines, str) else lines)] for lines in levels]
    levels = [[line for i, line in enumerate(lines) if line and line not in lines[:i]] for lines in levels]
    return levels if any(lines != levels[0] for lines in levels) else levels[:1]


def read_cards(upgrades, arcanes):
    cards = {}
    for r in upgrades:
        kind = r.get("type") or ""
        card = cards[r["uniqueName"]] = {"n": tidy(r["name"]), "k": kind, "top": r.get("fusionLimit", 0),
                                         "at": [] if kind == "STANCE" else read_levels(r)}
        if r.get("modSet"):
            card["set"] = r["modSet"]
        if r.get("compatName", "").upper() not in ("WARFRAME", "AURA", "ANY", ""):
            card["for"] = r["compatName"]
    for r in arcanes:
        if r.get("levelStats"):
            cards[r["uniqueName"]] = {"n": tidy(r["name"]), "k": "ARCANE", "top": len(r["levelStats"]) - 1,
                                      "at": read_levels(r)}
    return cards


def read_sets(sets):
    """{set: [how many mods it has, what it does with 1, 2, ... of them]}"""
    return {r["uniqueName"]: [r.get("numUpgradesInSet", 0), [tidy_line(line) for line in r.get("stats") or ()]]
            for r in sets}


def read_frames(own, helminth, raw, more):
    """({Warframe: name, base stats, abilities}, {ability: [name, energy, or None if not known]})"""
    costs = {path: ability.get("energyRequiredToActivate") for path, ability in more.items()}
    costs.update((ability["uniqueName"], ability.get("energyRequiredToActivate"))
                 for r in raw.values() for ability in r.get("abilities") or ())
    frames, abilities = {}, {}
    for ability in [*helminth, *(ability for r in own for ability in r.get("abilities") or ())]:
        path = ability.get("abilityUniqueName") or ability["uniqueName"]
        abilities[path] = [tidy(ability.get("abilityName") or ability["name"]), costs.get(path)]
    for r in own:
        if r.get("productCategory") == "Suits":
            frames[r["uniqueName"]] = {
                "n": tidy(r["name"]), "base": [r.get(stat, 0) for stat in STATS], "sprint": round(r.get("sprintSpeed", 1), 3),
                "abilities": [a["abilityUniqueName"] for a in r.get("abilities") or ()]}
    return frames, abilities


class Frames:
    def __init__(self, data, gains=None):
        self.cards, self.sets = data["cards"], data["sets"]
        self.frames, self.abilities = data["frames"], data["abilities"]
        self.gains = gains or {}

    def at_30(self, path):
        """Health, shields, armor and energy of a Warframe at rank 30, without mods. What it has none of stays 0."""
        base, gains = self.frames[path]["base"], self.gains.get(path, GAINS)
        return [value + gain if value else 0 for value, gain in zip(base, gains)]

    def lines(self, path, rank):
        """What a mod or arcane says at this rank."""
        levels = self.cards[path]["at"] if path in self.cards else []
        return levels[min(rank, len(levels) - 1)] if levels else []


def load():
    try:
        gains = armory.load().frames or armory.load(0).frames  # a copy from before 0.7 has none
    except (Offline, ValueError, OSError):
        gains = {}
    return Frames(load_export(), gains)


def load_export():
    condensed, old = CACHE_DIR / "frames.json", None
    try:
        old = json.loads(condensed.read_bytes())
        if old.get("format") != FORMAT:
            old = None
    except (OSError, ValueError):
        pass
    try:
        files = {name: cached(EXPORT + name + ".json", f"export/{name}.json", DAY)[0]
                 for name in ("ExportWarframes", "ExportAbilities")}
        names = published(PARTS)
        version = f"{names} {[path.stat().st_mtime_ns for path in files.values()]}"
        if old and old["version"] == version:
            return old
        upgrades = part(names[0])
        arcanes, warframes = part(names[1], PARTS[1]), part(names[2])
    except (Offline, StopIteration, lzma.LZMAError, ValueError, KeyError) as error:
        if old:
            return old
        raise Offline(str(error)) from None
    raw = {name: json.loads(path.read_bytes()) for name, path in files.items()}
    frames, abilities = read_frames(warframes[PARTS[2]], warframes.get("ExportAbilities") or (),
                                    raw["ExportWarframes"], raw["ExportAbilities"])
    data = {"format": FORMAT, "version": version, "cards": read_cards(upgrades[PARTS[0]], arcanes),
            "sets": read_sets(upgrades.get("ExportModSet") or ()), "frames": frames, "abilities": abilities}
    write_file(condensed, json.dumps(data, separators=(",", ":"), ensure_ascii=False).encode())
    return data
