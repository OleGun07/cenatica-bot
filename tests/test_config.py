import os
import unittest
from unittest.mock import patch

from config import Settings


class SettingsTests(unittest.TestCase):
    def base_env(self):
        return {
            "BOT_TOKEN": "test-token",
            "WEBHOOK_SECRET": "test-secret",
        }

    def test_import_admin_ids_default_to_empty(self):
        with patch.dict(os.environ, self.base_env(), clear=True):
            settings = Settings.from_env()
        self.assertEqual(settings.catalog_import_admin_ids, frozenset())

    def test_import_admin_ids_parse_comma_separated_values(self):
        values = self.base_env()
        values["CATALOG_IMPORT_ADMIN_IDS"] = "123456, 789012"
        with patch.dict(os.environ, values, clear=True):
            settings = Settings.from_env()
        self.assertEqual(
            settings.catalog_import_admin_ids,
            frozenset({123456, 789012}),
        )

    def test_invalid_import_admin_id_fails_configuration(self):
        values = self.base_env()
        values["CATALOG_IMPORT_ADMIN_IDS"] = "123,not-an-id"
        with patch.dict(os.environ, values, clear=True):
            with self.assertRaises(RuntimeError):
                Settings.from_env()


if __name__ == "__main__":
    unittest.main()
