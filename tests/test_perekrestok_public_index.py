import unittest
from decimal import Decimal

from providers.perekrestok_public_index import (
    PublicIndexParseError,
    parse_public_index_snapshot,
)


class PerekrestokPublicIndexTests(unittest.TestCase):
    def setUp(self):
        self.payload = {
            "source_url": "https://www.perekrestok.ru/cat/promo/29",
            "observed_at": "2026-12-16T12:00:00+03:00",
            "products": [
                {
                    "id": "sku-1",
                    "name": "Творог 5% Молочный знак, 180г",
                    "price": "69,99 ₽",
                    "old_price": "81,99",
                    "quantity": "180 г",
                    "availability": "В наличии много",
                    "discount_text": "-14%",
                    "brand": "Молочный знак",
                    "category_id": "dairy",
                    "category_name": "Молочные продукты",
                },
                {
                    "id": "sku-1",
                    "name": "Дубликат",
                    "price": "1",
                },
            ],
        }

    def test_parses_public_price_but_never_claims_address_scope(self):
        products = parse_public_index_snapshot(self.payload)
        self.assertEqual(len(products), 1)
        self.assertEqual(products[0].price, Decimal("69.99"))
        self.assertEqual(products[0].old_price, Decimal("81.99"))
        self.assertFalse(products[0].address_scoped)
        self.assertEqual(products[0].quantity, "180 г")
        self.assertEqual(products[0].brand, "Молочный знак")
        self.assertEqual(products[0].category_id, "dairy")
        self.assertEqual(products[0].category_name, "Молочные продукты")

    def test_rejects_non_official_source(self):
        payload = dict(self.payload, source_url="https://example.com/products")
        with self.assertRaises(PublicIndexParseError):
            parse_public_index_snapshot(payload)

    def test_rejects_timestamp_without_timezone(self):
        payload = dict(self.payload, observed_at="2026-12-16T12:00:00")
        with self.assertRaises(PublicIndexParseError):
            parse_public_index_snapshot(payload)

    def test_requires_real_price_and_identity(self):
        payload = dict(self.payload, products=[{"id": "sku", "name": "Milk"}])
        with self.assertRaises(PublicIndexParseError):
            parse_public_index_snapshot(payload)


if __name__ == "__main__":
    unittest.main()
