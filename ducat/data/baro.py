"""What Baro Ki'Teer brought on earlier visits. Loaded only when his page is opened."""

import json
import re

from .. import REPOSITORY
from .catalog import DAY
from .fetch import cached

SOURCE = f"https://raw.githubusercontent.com/{REPOSITORY}/data/baro.json"
FORMAT = 1
STORE = "/Lotus/StoreItems/"  # paths in shops have this in front


def key(name):
    """Names from different sources differ in capitals and punctuation."""
    return re.sub(r"\W+", "", name.casefold())


class History:
    """days: dates of his visits, oldest first. items: {key: {"n": name, "k": type, "d": ducats, "c": credits,
    "v": numbers of the visits he brought it, "a": 1 when he always does}}."""

    def __init__(self, data=None):
        self.days = (data or {}).get("days", [])
        self.items = (data or {}).get("items", {})

    def item(self, name):
        return self.items.get(key(name))

    def dates(self, name, before="9999"):
        """The days he brought it, oldest first."""
        entry = self.item(name)
        return [day for day in (self.days[i] for i in entry["v"]) if day < before] if entry else []


def load():
    path, _ = cached(SOURCE, "baro.json", DAY / 4)
    data = json.loads(path.read_bytes())
    if data.get("format") != FORMAT:
        raise ValueError("unknown format")
    return History(data)
