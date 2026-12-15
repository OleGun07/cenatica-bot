import tempfile
import unittest
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

from database import Database
from providers.base import Availability, DiscountKind, Product


class PriceAlertDeliveryTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database = Database(str(Path(self.temp_dir.name) / "cenatica.db"))
        self.database.initialize()
        self.tracking_id = self.database.add_verified_price_tracking(
            123, "Молоко 1 л", "perekrestok", "sku-1",
            "Москва, Тверская, 10с1", Decimal("90.00")
        )
        self.database.record_price_observation(self.make_product())
        history = self.database.get_price_history(
            "perekrestok", "sku-1", "Москва, Тверская, 10с1"
        )
        self.observation_id = history[0]["id"]

    def tearDown(self):
        self.temp_dir.cleanup()

    def make_product(self, *, address="Москва, Тверская, 10с1", external_id="sku-1"):
        return Product(
            provider="perekrestok",
            external_id=external_id,
            name="Молоко 1 л",
            price=Decimal("89.90"),
            old_price=Decimal("99.90"),
            availability=Availability.IN_STOCK,
            address=address,
            observed_at=datetime(2026, 12, 16, 10, 0, tzinfo=timezone.utc),
            discount_kind=DiscountKind.SALE,
        )

    def test_exact_matching_rule_can_be_queued(self):
        delivery_id = self.database.queue_price_alert(
            123, self.tracking_id, self.observation_id
        )
        self.assertIsInstance(delivery_id, int)
        pending = self.database.get_pending_price_alerts(123)
        self.assertEqual(len(pending), 1)
        self.assertEqual(pending[0]["price"], Decimal("89.90"))
        self.assertEqual(pending[0]["target_price"], Decimal("90.00"))

    def test_queue_rejects_price_above_exact_target(self):
        # A target that rounds to the same binary float must still compare exactly.
        self.database.deactivate_price_tracking(123, self.tracking_id)
        tracking_id = self.database.add_verified_price_tracking(
            123, "Молоко 1 л", "perekrestok", "sku-1",
            "Москва, Тверская, 10с1", Decimal("89.899999999")
        )
        self.assertIsNone(
            self.database.queue_price_alert(123, tracking_id, self.observation_id)
        )

    def test_same_observation_is_not_queued_twice(self):
        first = self.database.queue_price_alert(123, self.tracking_id, self.observation_id)
        second = self.database.queue_price_alert(123, self.tracking_id, self.observation_id)
        self.assertIsInstance(first, int)
        self.assertIsNone(second)
        self.assertEqual(len(self.database.get_pending_price_alerts(123)), 1)

    def test_another_user_cannot_queue_or_read_delivery(self):
        self.assertIsNone(
            self.database.queue_price_alert(456, self.tracking_id, self.observation_id)
        )
        self.database.queue_price_alert(123, self.tracking_id, self.observation_id)
        self.assertEqual(self.database.get_pending_price_alerts(456), [])

    def test_other_address_observation_does_not_match_rule(self):
        self.database.record_price_observation(
            self.make_product(address="Москва, Арбат, 5")
        )
        other = self.database.get_price_history(
            "perekrestok", "sku-1", "Москва, Арбат, 5"
        )[0]["id"]
        self.assertIsNone(self.database.queue_price_alert(123, self.tracking_id, other))

    def test_other_sku_observation_does_not_match_rule(self):
        self.database.record_price_observation(
            self.make_product(external_id="sku-2")
        )
        other = self.database.get_price_history(
            "perekrestok", "sku-2", "Москва, Тверская, 10с1"
        )[0]["id"]
        self.assertIsNone(self.database.queue_price_alert(123, self.tracking_id, other))

    def test_deactivated_rule_cannot_queue_new_alert(self):
        self.assertTrue(self.database.deactivate_price_tracking(123, self.tracking_id))
        self.assertIsNone(
            self.database.queue_price_alert(123, self.tracking_id, self.observation_id)
        )

    def test_delivery_is_pending_until_marked_sent(self):
        delivery_id = self.database.queue_price_alert(
            123, self.tracking_id, self.observation_id
        )
        self.assertTrue(self.database.mark_price_alert_sent(123, delivery_id))
        self.assertEqual(self.database.get_pending_price_alerts(123), [])
        self.assertFalse(self.database.mark_price_alert_sent(123, delivery_id))

    def test_another_user_cannot_mark_delivery_sent(self):
        delivery_id = self.database.queue_price_alert(
            123, self.tracking_id, self.observation_id
        )
        self.assertFalse(self.database.mark_price_alert_sent(456, delivery_id))
        self.assertEqual(len(self.database.get_pending_price_alerts(123)), 1)


if __name__ == "__main__":
    unittest.main()
