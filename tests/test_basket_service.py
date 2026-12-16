import tempfile
import unittest
from pathlib import Path
from decimal import Decimal

from basket_service import compare_saved_basket
from catalog import Catalog
from database import Database
from providers.base import Availability, Product


class FakeProvider:
    def __init__(self, name, products):
        self.name = name
        self.products = products

    async def search(self, query, address):
        return self.products


class BasketServiceTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database = Database(str(Path(self.temp_dir.name) / "cenatica.db"))
        self.database.initialize()
        self.database.add_basket_item(7, "milk-1l", "2")
        self.database.add_basket_item(7, "bread-400g", "1")
        self.database.register_product_identity("Shop A", "milk-sku", "milk-1l")
        self.database.register_product_identity("Shop A", "bread-sku", "bread-400g")
        self.database.register_product_identity("Shop B", "milk-2", "milk-1l")

    def tearDown(self):
        self.temp_dir.cleanup()

    async def test_only_exactly_mapped_offers_are_used(self):
        shop_a = FakeProvider("Shop A", [
            Product("Shop A", "milk-sku", "Milk", Decimal("80"),
                    availability=Availability.IN_STOCK, address="Moscow"),
            Product("Shop A", "bread-sku", "Bread", Decimal("40"),
                    availability=Availability.IN_STOCK, address="Moscow"),
            Product("Shop A", "unknown", "Unmapped", Decimal("1"),
                    availability=Availability.IN_STOCK, address="Moscow"),
        ])
        shop_b = FakeProvider("Shop B", [
            Product("Shop B", "milk-2", "Milk", Decimal("75"),
                    availability=Availability.IN_STOCK, address="Moscow"),
        ])
        results = await compare_saved_basket(
            self.database, Catalog([shop_a, shop_b]), 7, "Moscow"
        )
        by_provider = {result.provider: result for result in results}
        self.assertEqual(by_provider["Shop A"].total, Decimal("200"))
        self.assertEqual(by_provider["Shop B"].total, None)
        self.assertEqual(by_provider["Shop B"].missing_product_keys, ("bread-400g",))

    async def test_free_text_basket_name_is_not_fuzzy_matched(self):
        self.database.clear_basket(7)
        self.database.add_basket_item(7, "milk", "1")
        provider = FakeProvider("Shop A", [
            Product("Shop A", "milk-sku", "Milk", Decimal("80"),
                    availability=Availability.IN_STOCK, address="Moscow"),
        ])
        results = await compare_saved_basket(
            self.database, Catalog([provider]), 7, "Moscow"
        )
        self.assertEqual(results[0].total, None)
        self.assertEqual(results[0].missing_product_keys, ("milk",))

    async def test_empty_basket_returns_no_comparisons(self):
        self.database.clear_basket(7)
        self.assertEqual(
            await compare_saved_basket(self.database, Catalog([]), 7, "Moscow"),
            [],
        )


if __name__ == "__main__":
    unittest.main()
