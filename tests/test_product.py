import unittest

from providers.base import Product


class ProductTests(unittest.TestCase):
    def test_discount_percent_is_calculated(self):
        product = Product(
            provider="Тестовый магазин",
            external_id="123",
            name="Молоко",
            price=80,
            old_price=100,
        )
        self.assertEqual(product.discount_percent, 20)

    def test_no_discount_when_old_price_is_missing(self):
        product = Product(
            provider="Тестовый магазин",
            external_id="123",
            name="Молоко",
            price=80,
        )
        self.assertIsNone(product.discount_percent)

    def test_no_discount_when_old_price_is_not_higher(self):
        product = Product(
            provider="Тестовый магазин",
            external_id="123",
            name="Молоко",
            price=80,
            old_price=80,
        )
        self.assertIsNone(product.discount_percent)

    def test_invalid_old_price_does_not_create_discount(self):
        product = Product(
            provider="Тестовый магазин",
            external_id="123",
            name="Молоко",
            price=80,
            old_price=0,
        )
        self.assertIsNone(product.discount_percent)


if __name__ == "__main__":
    unittest.main()
