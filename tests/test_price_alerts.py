import unittest
from unittest.mock import AsyncMock

from price_alerts import (
    deliver_pending_price_alerts,
    queue_if_target_price_reached,
    target_price_reached,
)


class PriceAlertTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.rule = {
            "id": 7, "provider": "perekrestok", "external_id": "sku-1",
            "address": "Москва, Тверская, 10с1", "target_price": "90.00",
        }
        self.observation = {
            "id": 11, "provider": "perekrestok", "external_id": "sku-1",
            "address": "Москва, Тверская, 10с1", "availability": "in_stock",
            "price": "89.90",
        }

    def test_target_price_reached_for_exact_in_stock_offer(self):
        self.assertTrue(target_price_reached(self.rule, self.observation))

    def test_price_above_target_does_not_trigger(self):
        self.observation["price"] = "90.01"
        self.assertFalse(target_price_reached(self.rule, self.observation))

    def test_out_of_stock_does_not_trigger(self):
        self.observation["availability"] = "out_of_stock"
        self.assertFalse(target_price_reached(self.rule, self.observation))

    def test_other_address_or_sku_does_not_trigger(self):
        self.observation["address"] = "Москва, Арбат, 5"
        self.assertFalse(target_price_reached(self.rule, self.observation))
        self.observation["address"] = self.rule["address"]
        self.observation["external_id"] = "sku-2"
        self.assertFalse(target_price_reached(self.rule, self.observation))

    def test_invalid_price_does_not_trigger(self):
        self.observation["price"] = "unknown"
        self.assertFalse(target_price_reached(self.rule, self.observation))

    def test_queue_requires_trigger_and_database_identity(self):
        class FakeDatabase:
            def queue_price_alert(self, user_id, tracking_id, observation_id):
                return 42
        self.assertEqual(
            queue_if_target_price_reached(FakeDatabase(), 123, self.rule, self.observation),
            42,
        )
        self.observation["price"] = "100"
        self.assertIsNone(
            queue_if_target_price_reached(FakeDatabase(), 123, self.rule, self.observation)
        )

    async def test_delivery_marks_sent_after_success(self):
        class FakeDatabase:
            def get_pending_price_alerts(self, user_id):
                return [{
                    "delivery_id": 5, "product_query": "Молоко 1 л",
                    "provider": "perekrestok", "address": "Москва",
                    "price": 89, "currency": "RUB", "target_price": 90,
                }]
            def mark_price_alert_sent(self, user_id, delivery_id):
                return True
        bot = type("Bot", (), {"send_message": AsyncMock()})()
        self.assertEqual(await deliver_pending_price_alerts(FakeDatabase(), bot, 123), 1)
        bot.send_message.assert_awaited_once()

    async def test_failed_delivery_remains_pending(self):
        class FakeDatabase:
            marked = False
            def get_pending_price_alerts(self, user_id):
                return [{
                    "delivery_id": 5, "product_query": "Молоко 1 л",
                    "provider": "perekrestok", "address": "Москва",
                    "price": 89, "currency": "RUB", "target_price": 90,
                }]
            def mark_price_alert_sent(self, user_id, delivery_id):
                self.marked = True
                return True
        database = FakeDatabase()
        bot = type("Bot", (), {"send_message": AsyncMock(side_effect=RuntimeError("network"))})()
        self.assertEqual(await deliver_pending_price_alerts(database, bot, 123), 0)
        self.assertFalse(database.marked)


if __name__ == "__main__":
    unittest.main()
