import unittest
from datetime import datetime, timezone
from decimal import Decimal

from product_display import format_offer, unit_price_text
from providers.base import Availability, DiscountKind, Product


class ProductDisplayTests(unittest.TestCase):
    def make_product(self, **overrides):
        values = {
            "provider": "perekrestok",
            "external_id": "milk-900",
            "name": "Молоко 3,2%",
            "price": Decimal("90"),
            "old_price": Decimal("120"),
            "currency": "RUB",
            "quantity": "900 г",
            "availability": Availability.IN_STOCK,
            "address": "Москва, Строгинский бульвар, 1",
            "observed_at": datetime(2026, 12, 16, tzinfo=timezone.utc),
            "discount_kind": DiscountKind.SALE,
            "brand": "Домик в деревне",
        }
        values.update(overrides)
        return Product(**values)

    def test_formats_price_brand_package_and_unit_price(self):
        product = self.make_product()
        message = format_offer(product, 1, show_discount=True)
        self.assertIn("Бренд: Домик в деревне", message)
        self.assertIn("Фасовка: 900 г", message)
        self.assertIn("Цена: 90.00 ₽", message)
        self.assertIn("Цена за единицу: 100.00 ₽/кг", message)
        self.assertIn("экономия 30.00 ₽", message)

    def test_public_discount_is_not_shown_without_sale_classification(self):
        product = self.make_product(discount_kind=DiscountKind.PERSONAL)
        message = format_offer(product, 1, show_discount=True)
        self.assertNotIn("Публичная скидка", message)
        self.assertNotIn("экономия", message)

    def test_multi_buy_offer_shows_condition_and_per_unit_savings(self):
        product = self.make_product(
            discount_kind=DiscountKind.MULTIBUY,
            discount_eligibility="от 2 штук",
        )
        message = format_offer(product, 1, show_discount=True)
        self.assertIn("Условие предложения: от 2 штук", message)
        self.assertIn("Многотоварная скидка", message)
        self.assertIn("экономия 30.00 ₽ за единицу", message)

    def test_unknown_package_size_has_no_unit_price(self):
        product = self.make_product(quantity="набор")
        self.assertIsNone(unit_price_text(product))


if __name__ == "__main__":
    unittest.main()
