import unittest
from datetime import datetime
from decimal import Decimal

from catalog import best_discounts, best_prices, savings_amount
from providers.base import Availability, DiscountKind, Product


class ProductTests(unittest.TestCase):
    def make_product(self, **overrides):
        values = {
            "provider": "Тестовый магазин",
            "external_id": "123",
            "name": "Молоко",
            "price": Decimal("80.00"),
            "old_price": Decimal("100.00"),
        }
        values.update(overrides)
        return Product(**values)

    def test_discount_percent_is_calculated(self):
        self.assertEqual(self.make_product().discount_percent, 20)

    def test_no_discount_when_old_price_is_missing(self):
        self.assertIsNone(self.make_product(old_price=None).discount_percent)

    def test_no_discount_when_old_price_is_not_higher(self):
        self.assertIsNone(self.make_product(old_price=Decimal("80.00")).discount_percent)

    def test_zero_price_is_allowed_but_old_price_must_be_positive(self):
        self.assertEqual(self.make_product(price=Decimal("0.00")).discount_percent, 100)
        with self.assertRaises(ValueError):
            self.make_product(old_price=Decimal("0"))

    def test_float_prices_are_rejected(self):
        with self.assertRaises(TypeError):
            self.make_product(price=80.0)

    def test_negative_price_is_rejected(self):
        with self.assertRaises(ValueError):
            self.make_product(price=Decimal("-0.01"))

    def test_non_finite_price_is_rejected(self):
        with self.assertRaises(ValueError):
            self.make_product(price=Decimal("NaN"))

    def test_currency_must_be_three_letter_uppercase_code(self):
        with self.assertRaises(ValueError):
            self.make_product(currency="руб.")

    def test_observation_time_must_have_timezone(self):
        with self.assertRaises(ValueError):
            self.make_product(observed_at=datetime(2026, 12, 15, 12, 0))

    def test_offer_context_fields_are_available(self):
        product = self.make_product(
            availability=Availability.IN_STOCK,
            address="Москва, Тверская, 10с1",
            discount_kind=DiscountKind.PERSONAL,
            discount_eligibility="Только для выбранного аккаунта",
        )
        self.assertEqual(product.availability, Availability.IN_STOCK)
        self.assertEqual(product.discount_kind, DiscountKind.PERSONAL)
        self.assertEqual(product.address, "Москва, Тверская, 10с1")

    def test_savings_amount(self):
        self.assertEqual(savings_amount(self.make_product()), Decimal("20.00"))
        self.assertIsNone(savings_amount(self.make_product(old_price=None)))

    def test_best_prices_excludes_unknown_and_out_of_stock(self):
        available = self.make_product(
            external_id="a", price=Decimal("90"), availability=Availability.IN_STOCK
        )
        unknown = self.make_product(
            external_id="b", price=Decimal("1"), availability=Availability.UNKNOWN
        )
        out = self.make_product(
            external_id="c", price=Decimal("2"), availability=Availability.OUT_OF_STOCK
        )
        self.assertEqual(best_prices([unknown, out, available], "Москва"), [available])

    def test_best_prices_excludes_other_address(self):
        right = self.make_product(
            address="Москва, Тверская, 10с1", availability=Availability.IN_STOCK
        )
        wrong = self.make_product(
            external_id="other", address="Москва, Арбат, 1",
            availability=Availability.IN_STOCK
        )
        self.assertEqual(
            best_prices([wrong, right], "Москва, Тверская, 10с1"), [right]
        )

    def test_public_best_discounts_excludes_restricted_offers(self):
        public = self.make_product(
            external_id="public", availability=Availability.IN_STOCK,
            discount_kind=DiscountKind.SALE, old_price=Decimal("120")
        )
        personal = self.make_product(
            external_id="personal", availability=Availability.IN_STOCK,
            discount_kind=DiscountKind.PERSONAL, old_price=Decimal("200")
        )
        self.assertEqual(best_discounts([personal, public], "Москва"), [public])


if __name__ == "__main__":
    unittest.main()
