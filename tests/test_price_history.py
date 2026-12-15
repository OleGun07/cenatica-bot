import unittest
from decimal import Decimal

from price_history import compare_latest_prices


class PriceHistoryTests(unittest.TestCase):
    def observation(self, price, timestamp, currency="RUB"):
        return {"price": Decimal(price), "currency": currency, "observed_at": timestamp}

    def test_detects_price_decrease(self):
        result = compare_latest_prices([
            self.observation("89.90", "2026-12-16T12:00:00+00:00"),
            self.observation("99.90", "2026-12-15T12:00:00+00:00"),
        ])
        self.assertEqual(result["direction"], "down")
        self.assertEqual(result["difference"], Decimal("-10.00"))
        self.assertEqual(result["change_percent"], Decimal("-10.01"))

    def test_detects_price_increase(self):
        result = compare_latest_prices([
            self.observation("110", "new"),
            self.observation("100", "old"),
        ])
        self.assertEqual(result["direction"], "up")
        self.assertEqual(result["change_percent"], Decimal("10.00"))

    def test_detects_unchanged_price(self):
        result = compare_latest_prices([
            self.observation("100", "new"),
            self.observation("100", "old"),
        ])
        self.assertEqual(result["direction"], "unchanged")
        self.assertEqual(result["difference"], Decimal("0"))

    def test_requires_two_observations(self):
        self.assertIsNone(compare_latest_prices([self.observation("100", "only")]))

    def test_rejects_mixed_currencies(self):
        with self.assertRaises(ValueError):
            compare_latest_prices([
                self.observation("100", "new", "RUB"),
                self.observation("10", "old", "EUR"),
            ])


if __name__ == "__main__":
    unittest.main()
