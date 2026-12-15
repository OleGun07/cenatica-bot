import unittest
from datetime import date, timedelta

from city_prices import filter_fresh_city_prices, is_city_price_fresh
from providers.shopoclick import parse_export
from tests.test_shopoclick import sample_export


class CityPriceFreshnessTests(unittest.TestCase):
    def setUp(self):
        self.items = parse_export(sample_export()).prices
        self.today = date(2026, 11, 25)

    def test_price_on_today_is_fresh(self):
        self.assertTrue(is_city_price_fresh(
            self.items[0], today=self.today
        ))

    def test_price_at_eight_day_limit_is_fresh(self):
        item = self.items[0]
        from dataclasses import replace
        item = replace(item, observed_on=self.today - timedelta(days=8))
        self.assertTrue(is_city_price_fresh(item, today=self.today))

    def test_price_older_than_limit_is_stale(self):
        from dataclasses import replace
        item = replace(
            self.items[0], observed_on=self.today - timedelta(days=9)
        )
        self.assertFalse(is_city_price_fresh(item, today=self.today))

    def test_future_observation_is_not_fresh(self):
        from dataclasses import replace
        item = replace(
            self.items[0], observed_on=self.today + timedelta(days=1)
        )
        self.assertFalse(is_city_price_fresh(item, today=self.today))

    def test_filter_keeps_only_fresh_observations(self):
        from dataclasses import replace
        old = replace(
            self.items[0], observed_on=self.today - timedelta(days=9)
        )
        result = filter_fresh_city_prices(
            [old, self.items[1]], today=self.today
        )
        self.assertEqual(result, [self.items[1]])

    def test_negative_max_age_is_rejected(self):
        with self.assertRaises(ValueError):
            is_city_price_fresh(
                self.items[0], today=self.today, max_age=timedelta(days=-1)
            )


if __name__ == "__main__":
    unittest.main()
