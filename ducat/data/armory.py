"""What the game's own exports leave out about weapons, for the damage calculator.

Charge times, beams, stances, how bonuses for status types work on a weapon, and
Incarnon forms with their evolutions. It comes from the Warframe wiki; a small
file with it is kept up to date in the data branch of the repository.
"""

import json
import re

from .. import REPOSITORY
from .catalog import DAY
from .fetch import cached

SOURCE = f"https://raw.githubusercontent.com/{REPOSITORY}/data/armory.json"
FORMAT = 1


def key(name):
    """Names from different sources differ in capitals and punctuation."""
    return re.sub(r"\W+", "", name.casefold())


class Armory:
    """guns: {key: what is different from the export}. per_status: {key: [[attack, own multiplier, share], ...]}.
    stances: {key: {combo: [multiplier of all hits, hits, seconds, {status effect: how often a hit causes it}]}}.
    incarnon: {key: {"form": ..., "normal": ..., "tiers": [[perk, ...], ...]}}.
    frames: {Warframe: [health, shields, armor, energy] gained until rank 30}, where that is not the usual.
    new: {key: {"holster": ..., "tags": [...], "note": ...}} for weapons only Warframe's own export has."""

    def __init__(self, data=None):
        data = data or {}
        self.guns, self.per_status = data.get("guns", {}), data.get("per_status", {})
        self.stances, self.incarnons = data.get("stances", {}), data.get("incarnon", {})
        self.frames, self.new = data.get("frames", {}), data.get("new", {})

    def gun(self, name):
        return self.guns.get(key(name), {})

    def incarnon(self, name):
        return self.incarnons.get(key(name))

    def rules(self, name):
        return self.per_status.get(key(name), ())

    def stance(self, name):
        return self.stances.get(key(name), {})


def load(max_age=DAY):
    path, _ = cached(SOURCE, "armory.json", max_age)
    data = json.loads(path.read_bytes())
    if data.get("format") != FORMAT:
        raise ValueError("unknown format")
    return Armory(data)
