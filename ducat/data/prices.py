"""What items really sold for on warframe.market.

relics.run publishes the market's statistics once a day. Only completed sales
count: open listings include many from players who are offline or dreaming.
"""

import datetime
import json
import time

from ..paths import CACHE_DIR, write_file
from .fetch import Offline, download

SOURCE = "https://relics.run/history/price_history_{}.json"
LOOK_BACK = 7
RETRY = 3600


class Prices:
    """{name: {variant: [price, sales that day, usual price, date]}}

    A variant is a mod rank ("0", "10"), a relic refinement or "".
    """

    def __init__(self, data=None):
        self.table = (data or {}).get("table", {})
        self.day = (data or {}).get("day", "")

    def sale(self, name, variant=""):
        """[price, sales, usual, date] or None"""
        return self.table.get(name, {}).get(variant)

    def price(self, name, variant=""):
        found = self.sale(name, variant)
        return found[0] if found else None

    def merge(self, day, raw):
        for name, rows in raw.items():
            for row in rows:
                if row.get("order_type") != "closed" or "amber_stars" in row:
                    continue
                variant = str(row.get("mod_rank", row.get("subtype", "")))
                known = self.table.setdefault(name, {}).get(variant)
                if known and known[3] > day:
                    continue
                self.table[name][variant] = [
                    row["median"], row["volume"], row.get("moving_avg") or row["median"], day]
        self.day = max(self.day, day)


def load():
    path = CACHE_DIR / "prices.json"
    try:
        prices = Prices(json.loads(path.read_bytes()))
        checked = path.stat().st_mtime
    except (OSError, ValueError):
        prices, checked = Prices(), 0
    today = datetime.datetime.now(datetime.timezone.utc).date()
    days = [(today - datetime.timedelta(n)).isoformat() for n in range(1, LOOK_BACK + 1)]
    wanted = [day for day in reversed(days) if day > prices.day]
    if not wanted or time.time() - checked < RETRY:
        return prices
    try:
        for day in wanted:
            status, body, _ = download(SOURCE.format(day))
            if status == 200:
                prices.merge(day, json.loads(body))
    except (Offline, ValueError):
        if not prices.table:
            raise Offline("prices") from None
    write_file(path, json.dumps({"day": prices.day, "table": prices.table},
                                   separators=(",", ":"), ensure_ascii=False).encode())
    return prices
