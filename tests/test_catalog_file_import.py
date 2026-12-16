import tempfile
import unittest
from pathlib import Path

from catalog_file_import import (
    CatalogFileImportError,
    import_catalog_file,
    parse_catalog_file,
)
from database import Database
from providers.sqlite_catalog import SQLiteCatalogProvider
import asyncio


class CatalogFileImportTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.address = "Москва, Строгинский бульвар, 1"
        self.database = Database(str(Path(self.temp_dir.name) / "cenatica.db"))
        self.database.initialize()

    def tearDown(self):
        self.temp_dir.cleanup()

    def payload(self, **overrides):
        payload = {
            "provider": "perekrestok",
            "source_name": "Разрешённая выгрузка X5",
            "usage_permission_confirmed": True,
            "address": self.address,
            "observed_at": "2026-12-16T10:00:00+03:00",
            "currency": "RUB",
            "price_unit": "rubles",
            "complete_catalog": True,
            "products": [
                {
                    "id": "milk-1",
                    "name": "Молоко 3,2%",
                    "brand": "Домик в деревне",
                    "price": "89.90",
                    "old_price": "109.90",
                    "quantity": "900 г",
                    "availability": "available",
                    "discount_kind": "sale",
                    "category_id": "dairy",
                    "category_name": "Молочные продукты",
                }
            ],
        }
        payload.update(overrides)
        return payload

    def test_import_saves_address_specific_offers(self):
        result = import_catalog_file(
            self.payload(), expected_address=self.address, database=self.database
        )
        self.assertTrue(result.complete)
        self.assertEqual(result.unique_products, 1)
        products = asyncio.run(
            SQLiteCatalogProvider(self.database).search("", self.address)
        )
        self.assertEqual(len(products), 1)
        self.assertEqual(products[0].name, "Молоко 3,2%")
        self.assertEqual(str(products[0].price), "89.90")
        self.assertEqual(products[0].brand, "Домик в деревне")

    def test_multi_buy_conditions_survive_catalog_import(self):
        payload = self.payload()
        payload["products"][0]["discount_kind"] = "multi-buy"
        payload["products"][0]["discount_eligibility"] = "от 2 штук"
        import_catalog_file(
            payload, expected_address=self.address, database=self.database
        )
        products = asyncio.run(
            SQLiteCatalogProvider(self.database).search("", self.address)
        )
        self.assertEqual(products[0].discount_eligibility, "от 2 штук")

    def test_partial_snapshot_is_marked_incomplete(self):
        result = import_catalog_file(
            self.payload(complete_catalog=False),
            expected_address=self.address,
            database=self.database,
        )
        self.assertFalse(result.complete)
        latest = self.database.get_latest_catalog_sync("perekrestok", self.address)
        self.assertFalse(bool(latest["complete"]))
        self.assertEqual(latest["stopped_reason"], "partial_snapshot")
        self.assertEqual(latest["source_name"], "Разрешённая выгрузка X5")

    def test_wrong_address_is_rejected(self):
        with self.assertRaises(CatalogFileImportError):
            parse_catalog_file(
                self.payload(address="Москва, Тверская, 1"),
                expected_address=self.address,
            )

    def test_missing_permission_confirmation_is_rejected(self):
        with self.assertRaises(CatalogFileImportError):
            parse_catalog_file(
                self.payload(usage_permission_confirmed=False),
                expected_address=self.address,
            )

    def test_missing_availability_remains_unknown(self):
        payload = self.payload()
        del payload["products"][0]["availability"]
        products, _, _, _ = parse_catalog_file(
            payload, expected_address=self.address
        )
        self.assertEqual(products[0].availability.value, "unknown")

    def test_duplicate_skus_are_deduplicated(self):
        payload = self.payload()
        payload["products"].append(dict(payload["products"][0], price="88.90"))
        products, _, _, _ = parse_catalog_file(
            payload, expected_address=self.address
        )
        self.assertEqual(len(products), 1)
        self.assertEqual(str(products[0].price), "88.90")

    def test_naive_observation_time_is_rejected(self):
        with self.assertRaises(CatalogFileImportError):
            parse_catalog_file(
                self.payload(observed_at="2026-12-16T10:00:00"),
                expected_address=self.address,
            )


if __name__ == "__main__":
    unittest.main()
