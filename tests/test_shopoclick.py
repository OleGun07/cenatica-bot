import unittest
from datetime import date
from decimal import Decimal

from providers.shopoclick import (
    ShopoclickDataError,
    parse_export,
    search_city_prices,
)


def sample_export():
    return {
        "city": "Новосибирск",
        "generated_at": "2026-11-25T08:39:38Z",
        "attribution": "Цены предоставлены сервисом сравнения цен Шопоклик",
        "attribution_url": "https://nsk.shopoclick.ru/?utm_source=primer",
        "currency": "RUB",
        "stores": [
            {"id": 1, "chain": "Пятерочка"},
            {"id": 2, "chain": "Ашан"},
        ],
        "categories": [
            {"id": 22, "parent_id": None, "name": "produkty"},
            {"id": 99, "parent_id": 22, "name": "moloko"},
        ],
        "products": [
            {
                "id": 100, "name": "Молоко Белый замок 900 мл",
                "brand": "Белый замок", "category_id": 99,
                "pack_value": 900.0, "pack_unit": "ml",
                "image": None, "url": "https://example.test/milk",
            },
            {
                "id": 101, "name": "Кофе растворимый 95 г",
                "brand": "Марка", "category_id": 22,
                "pack_value": 95.0, "pack_unit": "g",
                "image": None, "url": None,
            },
        ],
        "prices": [
            {"product_id": 100, "store_id": 1, "price": 99.99,
             "unit_price": 99.99, "date": "2026-11-23"},
            {"product_id": 100, "store_id": 1, "price": 94.99,
             "unit_price": 94.99, "date": "2026-11-25"},
            {"product_id": 100, "store_id": 2, "price": 97.50,
             "unit_price": 97.50, "date": "2026-11-25"},
            {"product_id": 101, "store_id": 1, "price": 300,
             "unit_price": 315.79, "date": "2026-11-25"},
        ],
    }


class ShopoclickParserTests(unittest.TestCase):
    def test_joins_products_stores_and_categories(self):
        export = parse_export(sample_export())
        self.assertEqual(export.city, "Новосибирск")
        self.assertEqual(len(export.prices), 3)
        milk = export.prices[0]
        self.assertEqual(milk.product_name, "Молоко Белый замок 900 мл")
        self.assertEqual(milk.chain, "Пятерочка")
        self.assertEqual(milk.category_name, "moloko")
        self.assertEqual(milk.pack_value, Decimal("900.0"))
        self.assertEqual(milk.observed_on, date(2026, 11, 25))

    def test_keeps_latest_price_per_product_and_store(self):
        export = parse_export(sample_export())
        milk = next(x for x in export.prices if x.product_id == "100"
                    and x.store_id == "1")
        self.assertEqual(milk.price, Decimal("94.99"))
        self.assertEqual(milk.observed_on, date(2026, 11, 25))

    def test_later_row_wins_when_observation_dates_tie(self):
        data = sample_export()
        data["prices"].append(dict(data["prices"][1], price=91.25))
        export = parse_export(data)
        milk = next(x for x in export.prices
                    if x.product_id == "100" and x.store_id == "1")
        self.assertEqual(milk.price, Decimal("91.25"))

    def test_search_sorts_by_price_and_filters_chain_and_category(self):
        export = parse_export(sample_export())
        result = search_city_prices(
            export, "молоко", chain="Ашан", category_id=99
        )
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0].price, Decimal("97.50"))

    def test_search_matches_brand(self):
        export = parse_export(sample_export())
        result = search_city_prices(export, "белый замок")
        self.assertEqual(len(result), 2)

    def test_missing_product_reference_is_rejected(self):
        data = sample_export()
        data["prices"][0]["product_id"] = 999
        with self.assertRaises(ShopoclickDataError):
            parse_export(data)

    def test_invalid_negative_price_is_rejected(self):
        data = sample_export()
        data["prices"][0]["price"] = -1
        with self.assertRaises(ShopoclickDataError):
            parse_export(data)

    def test_invalid_category_id_is_rejected_cleanly(self):
        data = sample_export()
        data["products"][0]["category_id"] = "not-an-integer"
        with self.assertRaises(ShopoclickDataError):
            parse_export(data)

    def test_non_text_brand_is_rejected_cleanly(self):
        data = sample_export()
        data["products"][0]["brand"] = 123
        with self.assertRaises(ShopoclickDataError):
            parse_export(data)

    def test_optional_null_fields_are_supported(self):
        data = sample_export()
        data["products"][0].update(
            brand=None, category_id=None, pack_value=None,
            pack_unit=None, url=None,
        )
        item = parse_export(data).prices[0]
        self.assertIsNone(item.brand)
        self.assertIsNone(item.category_id)
        self.assertIsNone(item.pack_value)
        self.assertIsNone(item.product_url)

    def test_invalid_product_url_is_rejected(self):
        data = sample_export()
        data["products"][0]["url"] = "javascript:alert(1)"
        with self.assertRaises(ShopoclickDataError):
            parse_export(data)

    def test_invalid_attribution_url_is_rejected(self):
        data = sample_export()
        data["attribution_url"] = "relative/path"
        with self.assertRaises(ShopoclickDataError):
            parse_export(data)

    def test_invalid_search_limit_is_rejected(self):
        export = parse_export(sample_export())
        with self.assertRaises(ValueError):
            search_city_prices(export, limit=0)
        with self.assertRaises(ValueError):
            search_city_prices(export, limit=True)

    def test_duplicate_price_rows_use_latest_date(self):
        data = sample_export()
        data["prices"].append(dict(data["prices"][-1], price=250, date="2026-11-24"))
        export = parse_export(data)
        coffee = next(x for x in export.prices if x.product_id == "101")
        self.assertEqual(coffee.price, Decimal("300"))


if __name__ == "__main__":
    unittest.main()
