import tempfile
import unittest
from pathlib import Path
from datetime import datetime, timezone
from decimal import Decimal

from database import Database
from providers.perekrestok_public_index import PublicIndexProduct


class PublicCatalogStorageTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database = Database(str(Path(self.temp_dir.name) / "catalog.db"))
        self.database.initialize()

    def tearDown(self):
        self.temp_dir.cleanup()

    def product(self, *, address_scoped=False, price="69.99", observed_at=None):
        return PublicIndexProduct(
            provider="perekrestok",
            external_id="sku-1",
            name="Творог 5% 180 г",
            price=Decimal(price),
            old_price=Decimal("81.99"),
            quantity="180 г",
            availability="В наличии много",
            discount_text="-14%",
            source_url="https://www.perekrestok.ru/cat/promo/29",
            observed_at=observed_at or datetime(2026, 12, 16, 10, tzinfo=timezone.utc),
            address_scoped=address_scoped,
        )

    def test_saves_and_searches_unscoped_public_snapshot(self):
        self.assertEqual(self.database.save_public_catalog_products([self.product()]), 1)
        rows = self.database.search_public_catalog("творог")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["price"], Decimal("69.99"))
        self.assertEqual(rows[0]["address_scope"], "unscoped")

    def test_does_not_duplicate_same_snapshot(self):
        self.database.save_public_catalog_products([self.product()])
        self.assertEqual(self.database.save_public_catalog_products([self.product()]), 0)
        self.assertEqual(len(self.database.search_public_catalog()), 1)

    def test_latest_observation_wins(self):
        self.database.save_public_catalog_products([self.product()])
        later = datetime(2026, 12, 17, 10, tzinfo=timezone.utc)
        self.database.save_public_catalog_products([self.product(price="59.99", observed_at=later)])
        rows = self.database.search_public_catalog()
        self.assertEqual(rows[0]["price"], Decimal("59.99"))

    def test_lists_only_latest_public_discount_observations(self):
        self.database.save_public_catalog_products([self.product()])
        later = datetime(2026, 12, 17, 10, tzinfo=timezone.utc)
        self.database.save_public_catalog_products([
            self.product(price="89.99", observed_at=later)
        ])
        rows = self.database.list_public_discounts(provider="perekrestok")
        self.assertEqual(rows, [])

    def test_public_discounts_rank_by_absolute_savings(self):
        first = self.product()
        second = PublicIndexProduct(
            provider="perekrestok",
            external_id="sku-2",
            name="Сыр 200 г",
            price=Decimal("100"),
            old_price=Decimal("180"),
            quantity="200 г",
            availability="В наличии",
            discount_text="-44%",
            source_url="https://www.perekrestok.ru/promotions",
            observed_at=datetime(2026, 12, 16, 11, tzinfo=timezone.utc),
        )
        self.database.save_public_catalog_products([first, second])
        rows = self.database.list_public_discounts(provider="perekrestok")
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["external_id"], "sku-2")
        self.assertEqual(rows[0]["old_price"] - rows[0]["price"], Decimal("80"))

    def test_rejects_address_scoped_records(self):
        with self.assertRaises(ValueError):
            self.database.save_public_catalog_products([self.product(address_scoped=True)])


if __name__ == "__main__":
    unittest.main()
