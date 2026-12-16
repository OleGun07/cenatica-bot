import unittest
from datetime import datetime, timezone
from decimal import Decimal

from product_comparison import normalize_quantity, unit_price, compare_unit_prices
from providers.base import Availability, Product


class ProductComparisonTests(unittest.TestCase):
    def make_product(self, sku, price, quantity):
        return Product(
            provider="perekrestok",
            external_id=sku,
            name=sku,
            price=Decimal(price),
            quantity=quantity,
            availability=Availability.IN_STOCK,
            address="Москва, Строгинский бульвар, 1",
            observed_at=datetime(2026, 12, 16, tzinfo=timezone.utc),
        )

    def test_normalizes_mass_and_volume(self):
        self.assertEqual(normalize_quantity("1 кг").amount, Decimal("1000"))
        self.assertEqual(normalize_quantity("900 г").unit, "g")
        self.assertEqual(normalize_quantity("1,5 л").amount, Decimal("1500"))
        self.assertEqual(normalize_quantity("500 мл").unit, "ml")

    def test_rejects_ambiguous_package_size(self):
        self.assertIsNone(normalize_quantity("упаковка"))
        self.assertIsNone(normalize_quantity("0 г"))
        self.assertIsNone(normalize_quantity(None))

    def test_unit_price_uses_normalized_quantity(self):
        product = self.make_product("milk", "90", "900 г")
        self.assertEqual(unit_price(product), Decimal("100"))

    def test_sorts_products_by_unit_price_with_unknown_last(self):
        expensive = self.make_product("A", "120", "1 кг")
        cheap = self.make_product("B", "90", "1 кг")
        unknown = self.make_product("C", "20", "пакет")
        ordered = compare_unit_prices([expensive, unknown, cheap])
        self.assertEqual([p.external_id for p in ordered], ["B", "A", "C"])


if __name__ == "__main__":
    unittest.main()
