"""What items are really worth on warframe.market.

relics.run publishes the market's statistics once a day. Completed sales alone
are not enough: something that sells twice a week is priced by whoever clicked
last, and some of those trades are favours or mistakes. So a price is the middle
of the latest sales, looking back until there are enough of them, and never more
than what the same thing is generally offered for.
"""

import datetime
import json
import time
from dataclasses import dataclass

from ..paths import CACHE_DIR, write_file
from .fetch import Offline, download

SOURCE = "https://relics.run/history/price_history_{}.json"
FORMAT = 2
DAYS = 7  # of sales to keep
ENOUGH = 20  # sales to base a price on, if there are that many
BULK = 5  # one day counts for no more sales than this, however many copies went in one trade
LIVELY = 5  # sales a day from which a change in price means something
RETRY = 3600


@dataclass(frozen=True)
class Quote:
    price: float
    usual: float  # over all the days
    per_day: float  # copies sold a day, by everyone
    offered: int  # copies for sale

    @property
    def trend(self):
        """0.25: a quarter above the usual price."""
        return self.price / self.usual - 1 if self.usual and self.per_day >= LIVELY else 0.0


def middle(pairs):
    """The median of (value, weight) pairs."""
    pairs = sorted(pairs)
    half, reached = sum(weight for _, weight in pairs) / 2, 0
    for value, weight in pairs:
        reached += weight
        if reached >= half:
            return value
    return 0


class Prices:
    """{name: {variant: [[[day, price, sales], ...], asked price, copies for sale]}}, with the oldest day first.

    A variant is a mod rank ("0", "10"), a relic refinement or "".
    """

    def __init__(self, data=None):
        self.table = (data or {}).get("table", {})
        self.days = (data or {}).get("days", [])
        self._quotes = {}

    def quote(self, name, variant=""):
        """A Quote, or None for what has not been sold lately."""
        key = name, variant
        if key not in self._quotes:
            self._quotes[key] = self._work_out(*self.table.get(name, {}).get(variant, ([], 0, 0)))
        return self._quotes[key]

    def _work_out(self, sales, asked, offered):
        if not sales:
            return None
        recent, count = [], 0
        for _, price, sold in reversed(sales):
            recent.append((price, min(sold, BULK)))
            count += sold
            if count >= ENOUGH:
                break
        price, usual = middle(recent), middle([(price, min(sold, BULK)) for _, price, sold in sales])
        if asked:
            price, usual = min(price, asked), min(usual, asked)
        return Quote(price, usual, sum(sold for *_, sold in sales) / max(1, len(self.days)), offered)

    def price(self, name, variant=""):
        found = self.quote(name, variant) if name else None
        return found.price if found else 0

    def merge(self, day, raw):
        """Add a day, which has to be later than the ones before."""
        self.days = [*self.days, day][-DAYS:]
        for name, rows in raw.items():
            variants = self.table.setdefault(name, {})
            for row in rows:
                if "amber_stars" in row:
                    continue
                entry = variants.setdefault(str(row.get("mod_rank", row.get("subtype", ""))), [[], 0, 0])
                if row.get("order_type") == "closed":
                    entry[0].append([day, row["median"], row["volume"]])
                elif row.get("order_type") == "sell":
                    entry[1:] = row["median"], row["volume"]
        for variants in self.table.values():
            for entry in variants.values():
                entry[0] = [sale for sale in entry[0] if sale[0] >= self.days[0]]
        self._quotes = {}


def load():
    path = CACHE_DIR / "prices.json"
    prices, checked = Prices(), 0
    try:
        stored = json.loads(path.read_bytes())
        if stored.get("format") == FORMAT:
            prices, checked = Prices(stored), path.stat().st_mtime
    except (OSError, ValueError, AttributeError):
        pass
    today = datetime.datetime.now(datetime.timezone.utc).date()
    days = [(today - datetime.timedelta(n)).isoformat() for n in range(DAYS, 0, -1)]
    wanted = [day for day in days if day > max(prices.days, default="")]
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
    # What nobody bought all week has no price, so it need not be stored.
    table = {name: sold for name, variants in prices.table.items()
             if (sold := {variant: entry for variant, entry in variants.items() if entry[0]})}
    write_file(path, json.dumps({"format": FORMAT, "days": prices.days, "table": table},
                                separators=(",", ":"), ensure_ascii=False).encode())
    return prices
