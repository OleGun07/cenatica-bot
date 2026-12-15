import unittest
from decimal import Decimal

from price_alerts import target_price_reached


class PriceAlertTests(unittest.TestCase):
    def setUp(self):
        self.rule = {
            "provider": "perekrestok",
            "external_id": "sku-123",
            "address": "Москва, Тверская, 10с1",
            "target_price": Decimal("90"),
        }
        self.observation = {
            "provider": "perekrestok",
            "external_id": "sku-123",
            "address": "Москва, Тверская, 10с1",
            "availability": "in_stock",
            "price": Decimal("89.90"),
        }

    def test_target_reached_for_exact_available_offer(self):
        self.assertTrue(target_price_reached(self.rule, self.observation))

    def test_target_not_reached_when_price_is_higher(self):
        self.observation["price"] = Decimal("90.01")
        self.assertFalse(target_price_reached(self.rule, self.observation))

    def test_out_of_stock_offer_does_not_trigger(self):
        self.observation["availability"] = "out_of_stock"
        self.assertFalse(target_price_reached(self.rule, self.observation))

    def test_other_address_does_not_trigger(self):
        self.observation["address"] = "Москва, Тверская, 12"
        self.assertFalse(target_price_reached(self.rule, self.observation))

    def test_other_sku_does_not_trigger(self):
        self.observation["external_id"] = "sku-999"
        self.assertFalse(target_price_reached(self.rule, self.observation))

    def test_unbound_rule_does_not_trigger(self):
        self.assertFalse(target_price_reached({"target_price": Decimal("90")}, self.observation))


if __name__ == "__main__":
    unittest.main()
