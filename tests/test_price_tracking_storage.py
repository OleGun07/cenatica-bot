import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

from database import Database


class PriceTrackingStorageTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database = Database(str(Path(self.temp_dir.name) / "cenatica.db"))
        self.database.initialize()

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_rule_is_saved_and_listed(self):
        tracking_id = self.database.add_price_tracking(123, "Молоко 1 л", Decimal("90.50"))
        rules = self.database.get_price_tracking(123)
        self.assertEqual(len(rules), 1)
        self.assertEqual(rules[0]["id"], tracking_id)
        self.assertEqual(rules[0]["target_price"], Decimal("90.5"))
        self.assertTrue(rules[0]["is_active"])

    def test_decimal_target_price_keeps_full_precision(self):
        target = Decimal("90.123456789")
        self.database.add_price_tracking(123, "Молоко", target)
        rule = self.database.get_price_tracking(123)[0]
        self.assertEqual(rule["target_price"], target)

    def test_rules_are_isolated_by_user(self):
        self.database.add_price_tracking(123, "Молоко", Decimal("90"))
        self.assertEqual(self.database.get_price_tracking(456), [])

    def test_only_owner_can_deactivate_rule(self):
        tracking_id = self.database.add_price_tracking(123, "Молоко", Decimal("90"))
        self.assertFalse(self.database.deactivate_price_tracking(456, tracking_id))
        self.assertTrue(self.database.deactivate_price_tracking(123, tracking_id))
        self.assertEqual(self.database.get_price_tracking(123), [])
        self.assertEqual(len(self.database.get_price_tracking(123, active_only=False)), 1)

    def test_invalid_target_is_rejected(self):
        with self.assertRaises(ValueError):
            self.database.add_price_tracking(123, "Молоко", Decimal("0"))

    def test_blank_query_is_rejected(self):
        with self.assertRaises(ValueError):
            self.database.add_price_tracking(123, " ", None)


    def test_verified_offer_rules_preserve_decimal_target_precision(self):
        target = Decimal("90.123456789")
        self.database.add_verified_price_tracking(
            123, "Молоко", "perekrestok", "sku-1",
            "Москва, Строгинский бульвар, 1", target
        )
        rules = self.database.get_verified_price_tracking_for_offer(
            "perekrestok", "sku-1", "Москва, Строгинский бульвар, 1"
        )
        self.assertEqual(len(rules), 1)
        self.assertEqual(rules[0]["target_price"], target)


if __name__ == "__main__":
    unittest.main()
