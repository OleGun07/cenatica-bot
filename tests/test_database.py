import tempfile
import unittest
from pathlib import Path

from database import Database


class DatabaseTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database = Database(str(Path(self.temp_dir.name) / "cenatica.db"))
        self.database.initialize()

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_address_is_missing_for_new_user(self):
        self.assertIsNone(self.database.get_address(123))

    def test_address_can_be_saved_and_read(self):
        self.database.save_address(123, "Москва, Тверская, 10с1")
        self.assertEqual(self.database.get_address(123), "Москва, Тверская, 10с1")

    def test_address_update_replaces_previous_value(self):
        self.database.save_address(123, "Москва, Тверская, 10с1")
        self.database.save_address(123, "Москва, Арбат, 5")
        self.assertEqual(self.database.get_address(123), "Москва, Арбат, 5")

    def test_schema_initialization_is_repeatable(self):
        self.database.initialize()
        self.database.initialize()
        self.database.save_address(456, "Москва, Петровка, 1")
        self.assertEqual(self.database.get_address(456), "Москва, Петровка, 1")

    def test_basket_item_can_be_added_and_read(self):
        self.database.add_basket_item(123, "milk_1l", "2")
        self.assertEqual(
            self.database.get_basket(123),
            [{"product_key": "milk_1l", "quantity": "2"}],
        )

    def test_adding_same_item_updates_quantity(self):
        self.database.add_basket_item(123, "milk_1l", "1")
        self.database.add_basket_item(123, "milk_1l", "3")
        self.assertEqual(self.database.get_basket(123)[0]["quantity"], "3")

    def test_quantity_can_be_updated_for_existing_item(self):
        self.database.add_basket_item(123, "milk_1l", "1")
        self.assertTrue(self.database.update_basket_quantity(123, "milk_1l", "2.5"))
        self.assertEqual(self.database.get_basket(123)[0]["quantity"], "2.5")

    def test_quantity_update_returns_false_for_missing_item(self):
        self.assertFalse(self.database.update_basket_quantity(123, "missing", "2"))

    def test_basket_items_are_isolated_by_user(self):
        self.database.add_basket_item(123, "milk_1l")
        self.assertEqual(self.database.get_basket(456), [])

    def test_basket_item_can_be_removed(self):
        self.database.add_basket_item(123, "milk_1l")
        self.assertTrue(self.database.remove_basket_item(123, "milk_1l"))
        self.assertFalse(self.database.remove_basket_item(123, "milk_1l"))
        self.assertEqual(self.database.get_basket(123), [])

    def test_basket_can_be_cleared(self):
        self.database.add_basket_item(123, "milk_1l")
        self.database.add_basket_item(123, "bread")
        self.database.clear_basket(123)
        self.assertEqual(self.database.get_basket(123), [])


if __name__ == "__main__":
    unittest.main()
