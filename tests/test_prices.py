import datetime
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ducat.data import prices as module
from ducat.data.prices import Prices


def day(n):
    return f"2026-01-{n:02d}"


def rows(price=0, count=0, asked=0, **more):
    found = [{"order_type": "buy", "median": 1, "volume": 9999, **more}]
    if count:
        found.append({"order_type": "closed", "median": price, "volume": count, "moving_avg": 999, **more})
    if asked:
        found.append({"order_type": "sell", "median": asked, "volume": 4638, **more})
    return found


def made(*days):
    """Prices of one item from (price, sales, asked) for each day."""
    prices = Prices()
    for n, entry in enumerate(days, 1):
        prices.merge(day(n), {"X": rows(*entry)})
    return prices


class PricesTest(unittest.TestCase):
    def test_a_mod_nobody_buys(self):
        # Warm Coat in December 2026: a handful of absurd trades, and thousands on offer for next to nothing.
        quote = made((0, 0, 4), (25, 1, 4), (0, 0, 4), (0, 0, 4), (0, 0, 4), (0, 0, 4), (220, 3, 4)).quote("X")
        self.assertEqual((quote.price, quote.usual, quote.offered), (4, 4, 4638))
        self.assertAlmostEqual(quote.per_day, 4 / 7)
        self.assertEqual(quote.trend, 0)

    def test_popular_things_follow_the_last_day(self):
        quote = made((30, 50, 40), (30, 60, 40), (39, 40, 45)).quote("X")
        self.assertEqual((quote.price, quote.usual, quote.per_day), (39, 30, 50))
        self.assertAlmostEqual(quote.trend, 0.3)

    def test_few_sales_look_further_back(self):
        self.assertEqual(made((10, 8, 0), (11, 8, 0), (90, 2, 0)).quote("X").price, 11)

    def test_one_large_trade_does_not_decide(self):
        self.assertEqual(made((5, 7, 0), (5, 6, 0), (50, 16, 0), (5, 1, 0)).quote("X").price, 5)

    def test_old_days_are_dropped(self):
        prices = made(*[(10, 1, 20)] * 3, *[(0, 0, 20)] * 6)
        self.assertEqual(prices.days, [day(n) for n in range(3, 10)])
        self.assertAlmostEqual(prices.quote("X").per_day, 1 / 7)
        prices.merge(day(10), {})
        self.assertIsNone(prices.quote("X"))
        self.assertEqual((prices.price("X"), prices.price("unknown"), prices.price(None)), (0, 0, 0))

    def test_variants_are_kept_apart(self):
        prices = Prices()
        prices.merge(day(1), {"X": rows(5, 9, 6, mod_rank=0) + rows(50, 9, 60, mod_rank=10) + rows(7, 9, amber_stars=1)})
        self.assertEqual((prices.price("X", "0"), prices.price("X", "10"), prices.price("X")), (5, 50, 0))

    def test_loading_and_adding_days(self):
        fetched = []

        def download(address):
            fetched.append(address[-15:-5])
            return 200, json.dumps({"X": rows(10, 5, 12), "Y": rows(asked=3)}).encode(), {}

        with tempfile.TemporaryDirectory() as folder, mock.patch.object(module, "CACHE_DIR", Path(folder)), \
                mock.patch.object(module, "download", download):
            stored = Path(folder) / "prices.json"
            stored.write_text('{"day": "2026-01-01", "table": {"X": {"": [70, 1, 70, "2026-01-01"]}}}')  # version 0.3.1
            first = module.load()
            self.assertEqual((len(fetched), first.price("X")), (7, 10))
            self.assertNotIn("Y", json.loads(stored.read_text())["table"])
            self.assertEqual((module.load().quote("X"), len(fetched)), (first.quote("X"), 7))
            data = json.loads(stored.read_text())
            yesterday = (datetime.datetime.now(datetime.timezone.utc).date() - datetime.timedelta(1)).isoformat()
            data["days"].remove(yesterday)
            stored.write_text(json.dumps(data))
            with mock.patch.object(module, "RETRY", 0):
                self.assertEqual(len(module.load().days), 7)
            self.assertEqual(fetched[7:], [yesterday])


if __name__ == "__main__":
    unittest.main()
