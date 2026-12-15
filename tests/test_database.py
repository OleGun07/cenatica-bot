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
        self.assertEqual(
            self.database.get_address(123),
            "Москва, Тверская, 10с1",
        )

    def test_address_update_replaces_previous_value(self):
        self.database.save_address(123, "Москва, Тверская, 10с1")
        self.database.save_address(123, "Москва, Арбат, 5")
        self.assertEqual(self.database.get_address(123), "Москва, Арбат, 5")

    def test_schema_initialization_is_repeatable(self):
        self.database.initialize()
        self.database.initialize()
        self.database.save_address(456, "Москва, Петровка, 1")
        self.assertEqual(self.database.get_address(456), "Москва, Петровка, 1")


if __name__ == "__main__":
    unittest.main()
