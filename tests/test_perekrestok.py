import unittest
from datetime import datetime, timezone
from decimal import Decimal

from providers.base import Availability, DiscountKind
from providers.perekrestok import (
    PerekrestokPayloadError,
    parse_catalog,
    parse_product,
)


class PerekrestokParserTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 16, 10, 0, tzinfo=timezone.utc)

    def test_parse_product_with_ruble_prices(self):
        product = parse_product(
            {
                "id": "sku-1",
                "name": "Молоко 3,2%",
                "price": "89.99",
                "old_price": "109.99",
                "quantity": "900 мл",
                "availability": "available",
            },
            address="Москва, Тверская, 10с1",
            observed_at=self.now,
        )
        self.assertEqual(product.price, Decimal("89.99"))
        self.assertEqual(product.old_price, Decimal("109.99"))
        self.assertEqual(product.availability, Availability.IN_STOCK)
        self.assertEqual(product.discount_kind, DiscountKind.NONE)
        self.assertEqual(product.address, "Москва, Тверская, 10с1")

    def test_parse_kopecks_only_when_explicitly_configured(self):
        product = parse_product(
            {"id": "sku-2", "name": "Хлеб", "price": 9799},
            address="Москва",
            price_unit="kopecks",
        )
        self.assertEqual(product.price, Decimal("97.99"))

    def test_custom_field_mapping(self):
        product = parse_product(
            {"plu": 123, "title": "Йогурт", "cost": 10499, "size": "190 г"},
            address="Москва",
            field_map={
                "id": "plu", "name": "title", "price": "cost",
                "quantity": "size",
            },
            price_unit="kopecks",
        )
        self.assertEqual(product.external_id, "123")
        self.assertEqual(product.quantity, "190 г")
        self.assertEqual(product.price, Decimal("104.99"))

    def test_unknown_availability_stays_unknown(self):
        product = parse_product(
            {"id": "1", "name": "Вода", "price": 50, "availability": "maybe"},
            address="Москва",
        )
        self.assertEqual(product.availability, Availability.UNKNOWN)

    def test_personal_or_unknown_discount_is_not_promoted_to_public_sale(self):
        product = parse_product(
            {
                "id": "1", "name": "Сыр", "price": 100, "old_price": 120,
                "discount_kind": "personal",
            },
            address="Москва",
        )
        self.assertEqual(product.discount_kind, DiscountKind.PERSONAL)

    def test_multi_buy_discount_is_parsed_with_its_condition(self):
        product = parse_product(
            {
                "id": "sku-multi",
                "name": "Йогурт",
                "price": "80",
                "old_price": "100",
                "discount_kind": "multi-buy",
                "discount_eligibility": "от 2 шт.",
            },
            address="Москва",
        )
        self.assertEqual(product.discount_kind, DiscountKind.MULTIBUY)
        self.assertEqual(product.discount_eligibility, "от 2 шт.")

    def test_old_price_without_discount_classification_is_not_assumed_to_be_sale(self):
        product = parse_product(
            {"id": "1", "name": "Сыр", "price": 100, "old_price": 120},
            address="Москва",
        )
        self.assertEqual(product.discount_kind, DiscountKind.NONE)

    def test_empty_address_is_rejected(self):
        with self.assertRaises(PerekrestokPayloadError):
            parse_product(
                {"id": "1", "name": "Товар", "price": 10},
                address=" ",
            )

    def test_unknown_discount_kind_is_not_assumed_to_be_public_sale(self):
        product = parse_product(
            {
                "id": "1", "name": "Сыр", "price": 100, "old_price": 120,
                "discount_kind": "special_unknown",
            },
            address="Москва",
        )
        self.assertEqual(product.discount_kind, DiscountKind.NONE)

    def test_missing_required_fields_are_rejected(self):
        with self.assertRaises(PerekrestokPayloadError):
            parse_product({"id": "1", "price": 10}, address="Москва")

    def test_negative_price_is_rejected(self):
        with self.assertRaises(PerekrestokPayloadError):
            parse_product(
                {"id": "1", "name": "Товар", "price": -1},
                address="Москва",
            )

    def test_naive_observation_time_is_rejected(self):
        with self.assertRaises(PerekrestokPayloadError):
            parse_product(
                {"id": "1", "name": "Товар", "price": 10},
                address="Москва",
                observed_at=datetime(2026, 12, 16),
            )

    def test_catalog_rejects_malformed_item_instead_of_silently_skipping(self):
        with self.assertRaisesRegex(PerekrestokPayloadError, "index 1"):
            parse_catalog(
                {"products": [
                    {"id": "1", "name": "Хлеб", "price": 55},
                    "unexpected-value",
                ]},
                address="Москва",
                items_key="products",
            )

    def test_catalog_rejects_non_list_items(self):
        with self.assertRaises(PerekrestokPayloadError):
            parse_catalog(
                {"products": {"id": "1"}},
                address="Москва",
                items_key="products",
            )

    def test_parse_catalog_from_response_object(self):
        products = parse_catalog(
            {"products": [
                {"id": "1", "name": "Хлеб", "price": 55},
                {"id": "2", "name": "Молоко", "price": 90},
            ]},
            address="Москва",
            items_key="products",
            observed_at=self.now,
        )
        self.assertEqual([p.external_id for p in products], ["1", "2"])


if __name__ == "__main__":
    unittest.main()
